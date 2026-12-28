"""Windowless voice chat with fake microphone, transcription and chat providers."""
import ctypes
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6 import QtMultimedia
from PySide6.QtWidgets import QApplication

from pet import hotkeys
from pet.app import AppShell
from pet.chat import fish_dictation
from pet.config import Config
from pet.fish_speech import ReplyReader


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    cfg = Config(base=tmp_path)
    assert cfg.get("hotkey_voice_chat") == ""
    cfg.set("hotkey_voice_chat", "Ctrl+Alt+Q")
    cfg.set("chat_reply_voice_enabled", True)
    monkeypatch.setattr(cfg, "resolve_api_key", lambda provider: "fake")
    monkeypatch.setattr(fish_dictation.tts_secrets, "get", lambda ref: "fake")
    monkeypatch.setattr(fish_dictation, "transcribe", Mock(return_value="你好"))
    device = Mock()
    device.readAll.return_value = b"\x10\x00" * 8000
    source = Mock()
    source.start.return_value = device
    monkeypatch.setattr(QtMultimedia, "QAudioSource", Mock(return_value=source))
    mic = Mock()
    mic.description.return_value = "Microphone Array"
    mic.id.return_value = b"array"
    devices = Mock()
    devices.audioInputs.return_value = [mic]
    devices.return_value.audioInputs.return_value = [mic]
    monkeypatch.setattr(QtMultimedia, "QMediaDevices", devices)
    shell = AppShell.__new__(AppShell)
    shell.enable_chat = True
    shell.app = app
    shell.config = cfg
    shell.instance = SimpleNamespace(config=cfg, win=Mock(), chat_window=None)
    identity = {"character": "shenshen"}
    shell._identity_config = lambda: identity
    shell._ensure_chime_service = Mock()
    shell._hotkeys = hotkeys.GlobalHotkeyService(
        app=app, user32=Mock(), install_native_filter=False, supported=True)
    shell._hotkeys.install()
    shell._apply_global_hotkeys()
    assert shell._hotkeys.active_bindings() == {"voice_chat": "Ctrl+Alt+Q"}
    reader = ReplyReader(shell)
    reader.start()
    try:
        yield shell
    finally:
        reader.stop()
        shell._hotkeys.uninstall()
        if hasattr(shell, "_voice_chat"):
            shell._voice_chat.cancel()
            shell._voice_chat.service.shutdown()
            shell._voice_chat.store.flush()


def press(shell):
    msg = hotkeys._MSG()
    msg.message = hotkeys.WM_HOTKEY
    msg.wParam = next(iter(shell._hotkeys._id_to_action))
    handled, _ = shell._hotkeys.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg))
    assert handled
    shell.app.processEvents()


def wait_until(shell, condition):
    until = time.monotonic() + 4
    while not condition() and time.monotonic() < until:
        shell.app.processEvents()
        time.sleep(.005)
    assert condition()


@pytest.mark.parametrize("style", ["modern", "classic"])
def test_two_turns_without_opening_chat(desktop, style):
    shell = desktop
    shell.config.set("chat_ui_style", style)
    press(shell)
    mic = shell._voice_chat
    assert mic.source and mic.timer.isActive()
    fish_dictation.transcribe.assert_not_called()
    stream = Mock(side_effect=lambda *args: iter(["你", "好呀"]))
    mic.service.provider = SimpleNamespace(stream=stream)
    speak = shell._ensure_chime_service.return_value.speak
    for i in range(2):
        if i:
            press(shell)
        press(shell)
        assert mic.source is None and not mic.data
        wait_until(shell, lambda: speak.call_count == i + 1)
        assert speak.call_args.args[0] == "你好呀"
        assert stream.call_args.args[0][-1] == {"role": "user", "content": "你好"}
        assert shell.instance.chat_window is None
        assert shell.instance.win.show_bubble.call_args.args[0] == "你好呀"
    assert stream.call_args.args[0][-2]["content"] == "你好呀"
    assert fish_dictation.transcribe.call_count == 2
    assert fish_dictation.transcribe.call_args.args[0].startswith(b"RIFF")
    sessions = mic.store.list("shenshen")
    assert len(sessions) == 1
    assert [m.content for m in sessions[0].messages] == ["你好", "你好呀"] * 2


def test_cancel_timeout_and_identity_change_never_upload(desktop):
    shell = desktop
    press(shell)
    mic = shell._voice_chat
    shell._cancel_voice_chat()
    assert not mic.timer.isActive() and mic.source is None
    press(shell)
    mic.timer.timeout.emit()
    assert mic.source is None
    press(shell)
    mic.deadline = time.monotonic() - 1
    press(shell)
    assert mic.source is None
    press(shell)
    shell._identity_config()["character"] = "another"
    press(shell)
    assert mic.source is None and not mic.data
    fish_dictation.transcribe.assert_not_called()


def test_missing_key_and_cancelled_recognition(desktop, monkeypatch):
    with monkeypatch.context() as mp:
        mp.setattr(fish_dictation.tts_secrets, "get", lambda ref: "")
        press(desktop)
        QtMultimedia.QAudioSource.assert_not_called()
    press(desktop)
    mic = desktop._voice_chat
    mic.service.send = Mock()
    mic.toggle()
    assert mic.waiting
    old = mic.generation
    desktop._cancel_voice_chat()
    mic._finish(old, "late", "")
    desktop.app.processEvents()
    mic.service.send.assert_not_called()


def test_no_duplicate_send_or_redirect_when_busy(desktop):
    press(desktop)
    mic = desktop._voice_chat
    mic.service.send = Mock(return_value="first")
    press(desktop)
    wait_until(desktop, lambda: mic.request is not None)
    press(desktop)
    assert mic.source is None
    mic.service.send.assert_called_once()
    mic.store.delete(mic.session)
    mic._reply("first", "late answer")
    assert not mic.store.list("shenshen")
    assert mic.request is None


def test_hotkey_switches_from_headset_to_builtin_on_next_turn(desktop):
    devices = QtMultimedia.QMediaDevices
    array = devices.audioInputs.return_value[0]
    headset = Mock()
    headset.description.return_value = "耳机 (Bluetooth Headset)"
    headset.id.return_value = b"headset"
    devices.audioInputs.return_value = [array, headset]
    press(desktop)
    mic = desktop._voice_chat
    assert QtMultimedia.QAudioSource.call_args.args[0] is headset
    assert "Bluetooth" in desktop.instance.win.show_bubble.call_args.args[0]
    mic.discard()
    devices.audioInputs.return_value = [array]
    press(desktop)
    assert QtMultimedia.QAudioSource.call_args.args[0] is array
    mic.discard()
    fish_dictation.transcribe.assert_not_called()


def test_voice_chat_tone_preserves_history(desktop):
    shell = desktop
    shell.config.set("voice_chime_tts_backend", "qwen")
    fish_dictation.transcribe.return_value = "今天好累"
    original = "没关系，你已经很努力了，先休息一下吧。"
    press(shell)
    mic = shell._voice_chat
    stream = Mock(side_effect=lambda *args: iter([original]))
    mic.service.provider = SimpleNamespace(stream=stream)
    speak = shell._ensure_chime_service.return_value.speak
    for turn in range(2):
        if turn:
            press(shell)
        press(shell)
        wait_until(shell, lambda: speak.call_count == turn + 1)
        assert speak.call_args.args[0] == original
        tone = speak.call_args.kwargs["tone"]
        assert tone.rate == .94 and tone.text == "没关系……你已经很努力了。先休息一下吧。"
        assert shell.instance.win.show_bubble.call_args.args[0] == original
    assert stream.call_args.args[0][-2]["content"] == original
