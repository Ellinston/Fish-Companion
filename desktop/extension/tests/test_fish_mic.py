"""Offline tests for mic routing and a bounded, local-only level meter."""
from unittest.mock import Mock

import pytest
from PySide6 import QtMultimedia
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from pet import tts_secrets
from pet.chat import fish_dictation
from pet.config import Config
from pet.fish_mic import MicUnavailable, device_key, select_input


def make_input(name, default=False):
    device = Mock()
    device.id.return_value = name.encode()
    device.description.return_value = name
    device.isDefault.return_value = default
    device.isNull.return_value = False
    return device


TO = make_input("麦克风 (ToDesk Virtual Audio)", True)
STEAM = make_input("Steam Streaming Microphone")
ARRAY = make_input("麦克风阵列 (Realtek(R) Audio)")
BT = make_input("耳机 (Bluetooth Headset)")


@pytest.fixture
def devices(monkeypatch):
    app = QApplication.instance() or QApplication([])

    class Devices(QObject):
        audioInputsChanged = Signal()
        inputs = [TO, STEAM, ARRAY]

        @staticmethod
        def audioInputs():
            return Devices.inputs

        @staticmethod
        def defaultAudioInput():
            return TO

    monkeypatch.setattr(QtMultimedia, "QMediaDevices", Devices)
    source = Mock()
    source.start.return_value.readAll.return_value = b"\x00\x40" * 8000
    monkeypatch.setattr(QtMultimedia, "QAudioSource", Mock(return_value=source))
    monkeypatch.setattr(tts_secrets, "get", lambda key: "example")
    monkeypatch.setattr(tts_secrets, "persisted", lambda key: True)
    monkeypatch.setattr(fish_dictation, "transcribe", Mock())
    yield Devices
    app.processEvents()


def test_reselect_on_connect_and_disconnect(devices):
    assert select_input() is ARRAY
    devices.inputs.append(BT)
    assert select_input() is BT
    assert select_input("system") is TO
    assert select_input(device_key(STEAM)) is STEAM
    devices.inputs.remove(BT)
    assert select_input() is ARRAY
    with pytest.raises(MicUnavailable):
        select_input(device_key(BT))
    devices.inputs.remove(ARRAY)
    with pytest.raises(MicUnavailable):
        select_input()
    devices.inputs.clear()
    with pytest.raises(MicUnavailable):
        select_input()


def test_no_upload_on_disconnect_and_f4_uses_saved_choice(devices, tmp_path):
    from pet.chat.widgets import ChatComposer

    cfg = Config(base=tmp_path)
    composer = ChatComposer(config=cfg)
    mic = composer.dictation
    devices.inputs.append(BT)
    mic.toggle()
    assert QtMultimedia.QAudioSource.call_args.args[0] is BT
    mic._drain()
    assert mic.data
    devices.inputs.remove(BT)
    mic.inputs.audioInputsChanged.emit()
    assert not mic.data and mic.source is None
    mic.toggle()
    assert QtMultimedia.QAudioSource.call_args.args[0] is ARRAY
    mic.cancel()
    cfg.set("voice_input_device", device_key(STEAM))
    mic.toggle()
    assert QtMultimedia.QAudioSource.call_args.args[0] is STEAM
    mic.cancel()
    fish_dictation.transcribe.assert_not_called()


def test_settings_meter_and_persistence(devices, tmp_path):
    from pet.voice_chime_settings import VoiceChimeSettingsPage

    cfg = Config(base=tmp_path)
    cfg.set("voice_chime_tts_backend", "qwen")
    page = VoiceChimeSettingsPage(cfg)
    ui = page.mic
    assert ui.select.currentData() == "auto"
    assert "Realtek" in ui.status.text()
    assert "已保存" in page.mic_row.hint_label.text()
    devices.inputs.append(BT)
    ui.devices.audioInputsChanged.emit()
    assert "Bluetooth" in ui.status.text()
    QtMultimedia.QAudioSource.assert_not_called()
    ui.test.click()
    ui._level()
    assert ui.meter.value() > 0 and ui.limit.interval() == 10000
    ui.limit.timeout.emit()
    assert ui.source is None and ui.meter.value() == 0
    ui.select.setCurrentData(device_key(BT))
    ui.test.click()
    devices.inputs.remove(BT)
    ui.devices.audioInputsChanged.emit()
    assert ui.source is None and not ui.test.isEnabled()
    assert ui.select.currentData() == device_key(BT)
    page.apply_to_config()
    assert cfg.save()
    loaded = Config(base=tmp_path)
    assert loaded.get("voice_input_device") == device_key(BT)
    assert loaded.get("voice_chime_tts_backend") == "qwen"
    ui.select.setCurrentData("auto")
    assert "Realtek" in ui.status.text() and ui.test.isEnabled()
    fish_dictation.transcribe.assert_not_called()
