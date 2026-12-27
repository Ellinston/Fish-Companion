"""Exercise the packaged chat entry points with disposable sessions and simulated audio."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_screen_before_chat_open(app, tmp_path):
    from pet.app import PetInstance
    from pet.config import Config
    from pet.chat.session_store import SessionStore

    cfg = Config(base=tmp_path)
    shell = SimpleNamespace(enable_chat=True, _identity_config=lambda: {"character": "example"})
    inst = PetInstance(shell, cfg)
    inst.sync_look_to_chat("window", "first answer")
    inst.sync_look_to_chat("again", "second answer")
    store = SessionStore(cfg.dir, cfg.instance_id)
    assert store.flush()
    sessions = store.list("example")
    assert len(sessions) == 1
    assert [m.content for m in sessions[0].messages] == ["window", "first answer", "again", "second answer"]


def test_voice_controls(app, tmp_path, monkeypatch):
    from pet.config import Config
    from pet import tts, tts_secrets
    from pet.voice_chime_settings import VoiceChimeSettingsPage

    monkeypatch.setattr(tts_secrets, "get", lambda ref: "")
    store = Mock(return_value=True)
    monkeypatch.setattr(tts_secrets, "set", store)
    cfg = Config(base=tmp_path)
    page = VoiceChimeSettingsPage(cfg)
    assert not page.chat_voice.isChecked() and not page.screen_voice.isChecked()
    page.chat_voice.setChecked(True)
    page.backend_select.setCurrentData("qwen")
    page._secret_edits["voice_chime_qwen_api_key"].setText("sample-key")
    page.apply_to_config()
    assert cfg.get("chat_reply_voice_enabled") is True
    assert cfg.get("voice_chime_tts_backend") == "qwen"
    store.assert_called_once_with("tts/qwen", "sample-key")
    assert "sample-key" not in str(cfg.data)
    assert "silicon" in tts.provider_ids()


def test_dictate_button(app, monkeypatch):
    from pet.chat.widgets import ChatComposer
    from pet import tts_secrets

    monkeypatch.setattr(tts_secrets, "get", lambda ref: "")
    composer = ChatComposer()
    composer.input.setPlainText("draft")
    composer.dictation.button.click()
    assert "密钥" in composer.dictation.button.toolTip()
    assert composer.input.toPlainText() == "draft"


def test_chat_and_screen_routing(app, tmp_path):
    from pet.app import AppShell, PetInstance
    from pet.chat.service import ChatService
    from pet.config import Config
    from pet.fish_speech import notify_screen

    cfg = Config(base=tmp_path)
    cfg.set("chat_reply_voice_enabled", True)
    host = AppShell.__new__(AppShell)
    host._enable_chat = True
    host.config = cfg
    host.voice_chime_service = Mock()
    voice = host.voice_chime_service.speak
    host._sync_chime_service()
    host._sync_chime_service()
    try:
        svc = ChatService()
        svc._request_id = "one"
        svc._finished("expired", "ignored")
        svc._finished("one", "**hello** https://example.org")
        notify_screen("screen off")
        voice.assert_called_once_with("hello", log_tag="回复朗读", respect_quiet=False)
        cfg.set("screen_reply_voice_enabled", True)
        inst = PetInstance(host, cfg)
        inst.chat_window = Mock()
        inst.sync_look_to_chat("image", "answer")
        voice.assert_called_with("answer", log_tag="识屏朗读", respect_quiet=True)
        inst.chat_window.append_look_sync.assert_called_once_with("image", "answer")
        cfg.set("chat_reply_voice_enabled", False)
        cfg.set("screen_reply_voice_enabled", False)
        host._sync_chime_service()
        svc._finished("one", "no more")
        assert voice.call_count == 2
    finally:
        host._stop_reply_voice()


def test_network_contracts(tmp_path, monkeypatch):
    import json
    from pet.tts import fish_cloud as cloud
    from pet.chat.fish_dictation import encode_wav

    wav = encode_wav(b"\0\0" * 8000, 16000)
    signed = "http://dashscope-result-bj.oss-cn-beijing.aliyuncs.com/demo.wav?sig=sample"
    mp3 = b"ID3" + b"\0" * 200
    responses = iter(
        [
            json.dumps({"output": {"audio": {"url": signed}}}).encode(),
            wav,
            mp3,
            json.dumps({"text": "transcript"}).encode(),
        ]
    )
    requests = []

    def record(url, **kwargs):
        requests.append((url, kwargs))
        return next(responses)

    monkeypatch.setattr(cloud, "_request", record)
    for provider, out in [(cloud.Qwen(), wav), (cloud.Silicon(), mp3)]:
        assert provider.availability({})
        plan = provider.plan({"api_key": "example-token"})
        assert "example-token" not in provider.flavor(plan)
        provider.synth("reply", plan, tmp_path / "sound")
        assert (tmp_path / "sound").read_bytes() == out
    assert cloud.transcribe(wav, "example-token") == "transcript"
    assert json.loads(requests[0][1]["body"])["input"] == {
        "text": "reply",
        "voice": "Serena",
        "language_type": "Chinese",
    }
    assert requests[1] == (signed.replace("http:", "https:"), {})
    assert json.loads(requests[2][1]["body"])["voice"] == cloud.COSY + ":claire"
    assert requests[3][0].endswith("/audio/transcriptions")
    assert wav in requests[3][1]["body"] and cloud.ASR.encode() in requests[3][1]["body"]


def test_reject_redirects_bad_audio_and_empty_asr(tmp_path, monkeypatch):
    from pet.tts import fish_cloud as cloud

    for bad in (b"{}", b'{"output":{"audio":{"url":"https://example.org/x"}}}'):
        with pytest.raises(ValueError):
            cloud._audio_url(bad)
    monkeypatch.setattr(cloud, "_request", lambda *a, **kw: b'{"text":""}')
    with pytest.raises(ValueError):
        cloud.Silicon().synth("demo", {"voice": "anna", "api_key": "none", "ext": "mp3"}, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()
    with pytest.raises(ValueError):
        cloud.transcribe(b"RIFF" + b"\0" * 50, "none")


def test_dictation_async_and_cancel(app, monkeypatch):
    from PySide6.QtCore import QEventLoop, QTimer
    from pet.chat import fish_dictation as fd
    from pet.chat.widgets import ChatComposer

    monkeypatch.setattr(fd.tts_secrets, "get", lambda ref: "example-token")
    monkeypatch.setattr(fd, "transcribe", lambda wav, key: "new words")
    composer = ChatComposer()
    editor = composer.input
    editor.insertPlainText("draft ")
    sent = Mock()
    composer.send_requested.connect(sent)
    mic = composer.dictation

    def start():
        mic.rate = 16000
        mic.source = Mock()
        mic.data.extend(b"\0\0" * 8000)

    monkeypatch.setattr(mic, "_start", start)
    loop = QEventLoop()
    timer = QTimer(singleShot=True)
    timer.timeout.connect(loop.quit)
    mic.done.connect(loop.quit)
    mic.button.click()
    mic.button.click()
    timer.start(4000)
    loop.exec()
    assert editor.toPlainText() == "draft new words"
    assert not mic.waiting and not mic.data
    mic.toggle()
    old = mic.generation
    mic.cancel()
    mic._finish(old, "stale", "")
    assert editor.toPlainText() == "draft new words"
    assert not mic.data
    sent.assert_not_called()


def test_bounded_speech_and_recording():
    from pet.fish_speech import spoken_text
    from pet.chat.fish_dictation import encode_wav

    assert len(spoken_text("长" * 1000)) == 240
    assert len(encode_wav(b"\0" * 1500000, 16000)) == 960044
    with pytest.raises(ValueError):
        encode_wav(b"\0", 16000)


def test_screen_during_typewriter_waits_for_same_session(app, tmp_path):
    from pet.chat.widgets import ChatWindow
    from pet.config import Config

    w = ChatWindow(Config(base=tmp_path), "shenshen")
    w._active_request_id = "current"
    w.append_look_sync("picture", "screen answer")
    assert not w.session.messages
    w._reset()
    assert [m.content for m in w.session.messages] == ["picture", "screen answer"]
    w._active_request_id = "another"
    w.append_look_sync("other", "private")
    w.session = w._new_session()
    w._reset()
    assert not w.session.messages
    w.hide()
    w.store.flush()


def test_clear_discards_pending_audio_and_screen(app, tmp_path):
    from pet.chat.widgets import ChatWindow
    from pet.config import Config

    w = ChatWindow(Config(base=tmp_path), "shenshen")
    w._active_request_id = "current"
    w.append_look_sync("picture", "pending")
    mic = w.composer.dictation
    mic.waiting = True
    w.clear_session()
    assert not w.session.messages and not mic.waiting
    mic.waiting = True
    w.new_session()
    assert not mic.waiting
    w.store.flush()


def test_synthesis_runs_on_the_existing_worker(tmp_path, monkeypatch):
    import json
    from pet import voice_chime as vc
    from pet.voice_chime_service import _TTSWorker
    from pet.tts import fish_cloud as cloud
    from pet.chat.fish_dictation import encode_wav
    from urllib.request import Request
    from io import BytesIO
    from threading import Event

    wav = encode_wav(b"\0\0" * 16000, 16000)
    mp3 = b"ID3" + b"\0" * 250
    requests = []

    class FakeHttp:
        def open(self, req, timeout):
            assert isinstance(req, Request)
            requests.append(req)
            if req.full_url == cloud.QWEN:
                url = "http://dashscope-result-bj.oss-cn-beijing.aliyuncs.com/sample.wav"
                return BytesIO(json.dumps({"output": {"audio": {"url": url}}}).encode())
            return BytesIO(wav if req.full_url.endswith(".wav") else mp3)

    monkeypatch.setattr(cloud.urllib.request, "build_opener", lambda *a: FakeHttp())
    for provider, expected in [("qwen", wav), ("silicon", mp3)]:
        cfg = vc.normalize_chime_config({"voice_chime_tts_backend": provider, "voice_chime_tts_fallback": False})
        attempts = vc.synth_attempts(cfg, {provider: {"api_key": "test-credential"}})
        assert len(attempts) == 1 and attempts[0].provider == provider
        path = tmp_path / ("result." + attempts[0].ext)
        result = []
        done = Event()

        def finish(*args):
            result.append(args)
            done.set()

        job = _TTSWorker("随对话变化的回答", attempts, [path], finish)
        job.start()
        assert done.wait(5)
        job.join(5)
        assert result == [(str(path), "随对话变化的回答", "")]
        assert path.read_bytes() == expected
    assert requests[0].get_header("Authorization") == "Bearer test-credential"
    assert not requests[1].get_header("Authorization")
    assert requests[2].get_header("Authorization") == "Bearer test-credential"
