"""Natural delivery is local, per reply, and scoped to Maia."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def cfg(app, tmp_path, monkeypatch):
    from pet import tts_secrets
    from pet.config import Config
    monkeypatch.setattr(tts_secrets, "get", lambda ref: "example" if ref == "tts/qwen" else "")
    config = Config(base=tmp_path)
    config.set("voice_chime_tts_backend", "qwen")
    config.set("voice_chime_tts_fallback", False)
    config.set("chat_reply_voice_enabled", True)
    config.set("screen_reply_voice_enabled", True)
    return config


@pytest.mark.parametrize("question,reply,spoken,rate", [
    ("今天实验终于成功了", "太好了，折腾了这么久，终于成功了。", "太好了！折腾了这么久……终于成功了！", 1.05),
    ("今天有点累", "没关系，你已经很努力了，先休息一下吧。", "没关系……你已经很努力了。先休息一下吧。", .94),
    ("我好难过", "加油，我陪你。", "加油……我陪你。", .94),
    ("", "真的吗，后来呢？", "真的吗？后来呢？", 1.03),
    ("", "首先，打开设置，然后，选择语音。", "首先，打开设置。然后，选择语音。", .98),
    ("", "明天见。", "明天见。", 1.0),
    ("", "太好了，STM32 的电压为 3.3 V，误差 ±0.1%。", "太好了，STM32 的电压为 3.3 V，误差 ±0.1%。", 1.05),
])
def test_delivery(question, reply, spoken, rate):
    from pet.fish_tone import delivery
    plan = delivery(reply, question)
    assert (plan.text, plan.rate) == (spoken, rate)


def test_controls_and_preview(cfg, monkeypatch):
    from pet.config import Config
    from pet.voice_chime_settings import VoiceChimeSettingsPage
    from pet.tts import fish_cloud
    network = Mock(side_effect=AssertionError)
    monkeypatch.setattr(fish_cloud, "_request", network)
    from PySide6.QtWidgets import QWidget
    dialog = QWidget()
    dialog._standalone_host = Mock()
    seen = []
    dialog._standalone_host.chime_service.return_value.preview_tone.side_effect = seen.append
    page = VoiceChimeSettingsPage(cfg, dialog)
    assert page.natural_voice.isChecked()
    assert not seen
    for button in page.tone_buttons:
        button.click()
    assert len(set(seen)) == 4
    page._field_widgets["voice_chime_qwen_voice"].setCurrentData("Cherry")
    assert not page.natural_voice.isEnabled()
    page.tone_buttons[0].click()
    assert len(seen) == 4
    page._field_widgets["voice_chime_qwen_voice"].setCurrentData("Maia")
    page.natural_voice.setChecked(False)
    page.apply_to_config()
    cfg.save()
    assert Config(base=cfg.dir.parent).get("chat_natural_voice_enabled") is False
    network.assert_not_called()
    page.deleteLater()


def test_chat_context_and_scope(cfg):
    from pet.chat.service import ChatService
    from pet.fish_speech import ReplyReader, notify_screen
    service = ChatService()
    voice = Mock()
    reader = ReplyReader(SimpleNamespace(config=cfg, _ensure_chime_service=lambda: voice))
    reader.start()
    try:
        service._request_id = "current"
        original = []
        service.finished.connect(lambda rid, text: original.append(text))
        service._finished("current", "明天再试，慢慢来。", "今天好累")
        assert original == ["明天再试，慢慢来。"]
        assert voice.speak.call_args.kwargs["tone"].rate == .94
        notify_screen("太好了，成功了。")
        voice.speak.assert_called_with("太好了，成功了。", log_tag="识屏朗读", respect_quiet=True)
        for key, value in (("voice_chime_qwen_voice", "Cherry"), ("voice_chime_tts_backend", "silicon"),
                           ("chat_natural_voice_enabled", False)):
            old = cfg.get(key)
            cfg.set(key, value)
            service._finished("current", "太好了，成功了。")
            voice.speak.assert_called_with("太好了，成功了。", log_tag="回复朗读", respect_quiet=False)
            cfg.set(key, old)
    finally:
        reader.stop()


def wait_for(app, predicate):
    from PySide6.QtCore import QDeadlineTimer, QEventLoop
    deadline = QDeadlineTimer(10000)
    while not predicate() and not deadline.hasExpired():
        app.processEvents(QEventLoop.AllEvents, 20)
    assert predicate()


@pytest.fixture
def service(cfg):
    from PySide6.QtMultimedia import QMediaPlayer
    from pet.voice_chime_service import VoiceChimeService
    channel = VoiceChimeService(SimpleNamespace(config=cfg))
    channel.apply_config()
    player = Mock()
    player.playbackState.return_value = QMediaPlayer.PlaybackState.StoppedState
    player.mediaStatus.return_value = QMediaPlayer.MediaStatus.LoadedMedia
    player.pitchCompensationAvailability.return_value = QMediaPlayer.PitchCompensationAvailability.Available
    channel._player = player
    channel._audio_out = Mock()
    channel._terminal_statuses = (QMediaPlayer.MediaStatus.EndOfMedia,)
    yield channel
    channel.stop()


def test_two_replies_cache_and_stop(app, service, monkeypatch):
    from pet import tts
    from pet.fish_tone import delivery, SAMPLES
    from pet.chat.fish_dictation import encode_wav
    from PySide6.QtMultimedia import QMediaPlayer
    audio = Mock(return_value=encode_wav(bytes(3200), 16000))
    monkeypatch.setattr(tts.get("qwen"), "audio", audio)
    service.preview_tone(SAMPLES["开心"])
    service.preview_tone(SAMPLES["安慰"])
    player = service._player
    wait_for(app, lambda: player.play.call_count == 1)
    player.setPlaybackRate.assert_called_with(1.05)
    player.setPitchCompensation.assert_called_with(True)
    service._on_media_status(QMediaPlayer.MediaStatus.EndOfMedia)
    wait_for(app, lambda: player.play.call_count == 2)
    assert [call.args[0] for call in player.setPlaybackRate.call_args_list] == [1.05, 1.0, .94]
    service._on_player_error(1, "device disconnected")
    player.setPlaybackRate.assert_called_with(1.0)
    service.preview_tone(SAMPLES["开心"])
    assert player.play.call_count == 3
    player.setPlaybackRate.assert_called_with(1.05)
    service.stop()
    player.setPlaybackRate.assert_called_with(1.0)
    assert [c.args[0] for c in audio.call_args_list] == [
        delivery(SAMPLES[mood]).text for mood in ("开心", "安慰")
    ]


def test_fallback_uses_original_text_and_rate(cfg, app, service, monkeypatch):
    from pet import tts
    from pet.fish_tone import SAMPLES, delivery
    cfg.set("voice_chime_tts_fallback", True)
    text = SAMPLES["开心"]
    failed = Mock(side_effect=ValueError("offline"))
    monkeypatch.setattr(tts.get("qwen"), "audio", failed)
    seen = []

    def fallback(line, plan, path):
        seen.append(line)
        path.write_bytes(b"simulated")

    monkeypatch.setattr(tts.get("edge"), "synth", fallback)
    service.preview_tone(text)
    wait_for(app, lambda: service._player.play.called)
    assert failed.call_count == 1 and failed.call_args.args[0] == delivery(text).text
    assert seen == [text]
    service._player.setPlaybackRate.assert_not_called()


def test_tone_failure_keeps_reading(cfg, monkeypatch):
    from pet import fish_tone
    from pet.fish_speech import ReplyReader
    voice = Mock()
    reader = ReplyReader(SimpleNamespace(config=cfg, _ensure_chime_service=lambda: voice))
    monkeypatch.setattr(fish_tone, "delivery", Mock(side_effect=ValueError))
    reader.speak("太好了，成功了。")
    voice.speak.assert_called_once_with("太好了，成功了。", log_tag="回复朗读", respect_quiet=False)


def test_rate_failure_still_plays(app, service, monkeypatch):
    from pet import tts
    from pet.fish_tone import SAMPLES
    from pet.chat.fish_dictation import encode_wav
    monkeypatch.setattr(tts.get("qwen"), "audio", Mock(return_value=encode_wav(bytes(3200), 16000)))
    service._player.setPlaybackRate.side_effect = [RuntimeError(), None]
    service.preview_tone(SAMPLES["安慰"])
    wait_for(app, lambda: service._player.play.called)
    service._player.setPlaybackRate.assert_called_with(1.0)
