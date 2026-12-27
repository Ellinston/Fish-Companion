"""Device selection shared by desktop voice chat, composer dictation and the local level meter."""
from math import log10

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from .settings_widgets import ModernSelect

VIRTUAL = ("virtual", "虚拟", "todesk", "steam streaming", "nomachine", "stereo mix",
           "立体声混音", "loopback", "voicemeeter", "vb-audio", "cable output", "远程音频")
HEADSET = ("耳机", "耳麦", "头戴", "蓝牙", "headset", "headphone", "hands-free",
           "hands free", "bluetooth", "airpods", "earbuds")
BUILTIN = ("阵列", "array", "内置", "built-in", "internal", "realtek")


def device_key(device):
    return "id:" + bytes(device.id()).hex()


def rank(device):
    name = device.description().casefold()
    if any(word in name for word in VIRTUAL):
        return 0
    if any(word in name for word in HEADSET):
        return 3
    if any(word in name for word in BUILTIN):
        return 2
    return 1


class MicUnavailable(Exception):
    pass


def select_input(choice="auto"):
    from PySide6.QtMultimedia import QMediaDevices

    if choice == "system":
        device = QMediaDevices.defaultAudioInput()
        if not device.isNull():
            return device
        raise MicUnavailable("系统没有默认麦克风。")
    devices = QMediaDevices.audioInputs()
    if choice and choice != "auto":
        for device in devices:
            if device_key(device) == choice:
                return device
        raise MicUnavailable("指定的麦克风已断开，请重新连接或选择自动。")
    # An explicit selection may use a virtual endpoint. Automatic mode never
    # falls back to a remote stream just because Windows made it the default.
    candidates = [(rank(device), device) for device in devices]
    if not any(score for score, _ in candidates):
        raise MicUnavailable("没有可用的实体麦克风，请在设置 → 语音中指定设备。")
    return max(candidates, key=lambda item: (item[0], item[1].isDefault()))[1]


def audio_format(device):
    from PySide6.QtMultimedia import QAudioFormat

    fmt = QAudioFormat()
    fmt.setChannelCount(1)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    for rate in (16000, 48000, 44100):
        fmt.setSampleRate(rate)
        if device.isFormatSupported(fmt):
            return fmt
    raise MicUnavailable("麦克风不支持单声道录音，请换一个输入设备。")


class MicControls(QWidget):
    """The local meter opens the mic only on a click, for at most 10 seconds."""

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.source = self.stream = None
        self.select = ModernSelect(self, width=225)
        self.test = QPushButton("检测音量", self)
        self.test.setToolTip("仅在本机检测 10 秒，不保存或上传。")
        self.meter = QProgressBar(self)
        self.meter.setAccessibleName("麦克风输入音量")
        self.meter.setTextVisible(False)
        self.meter.setRange(0, 60)
        self.meter.setValue(0)
        self.meter.setMinimumWidth(28)
        self.meter.setFixedHeight(8)
        self.meter.setStyleSheet("QProgressBar {background: rgba(128,128,128,48); border: none;"
                                 "border-radius: 4px;} QProgressBar::chunk {background: #259D82;"
                                 "border-radius: 4px;}")
        self.status = QLabel(self)
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(self.select)
        row.addWidget(self.test)
        row.addWidget(self.meter, 1)
        layout.addLayout(row)
        layout.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._level)
        self.limit = QTimer(self, singleShot=True)
        self.limit.timeout.connect(self.stop)
        self.test.clicked.connect(self._toggle)
        self.select.currentIndexChanged.connect(self.stop)
        self.select.aboutToShowPopup.connect(self._refresh)
        try:
            from PySide6.QtMultimedia import QMediaDevices
            self.devices = QMediaDevices(self)
            self.devices.audioInputsChanged.connect(self._refresh)
        except (ImportError, RuntimeError):
            self.devices = None
        self._refresh(str(config.get("voice_input_device", "auto") or "auto"))

    def _refresh(self, selected=None):
        choice = selected or self.select.currentData() or "auto"
        self.select.blockSignals(True)
        self.select.clear()
        self.select.addItem("自动选择", "auto")
        self.select.addItem("跟随系统默认", "system")
        if self.devices is not None:
            for device in self.devices.audioInputs():
                self.select.addItem(device.description(), device_key(device))
        if self.select.findData(choice) < 0:
            self.select.addItem("指定设备未连接", choice)
        self.select.setCurrentData(choice)
        self.select.setFixedWidth(min(248, max(200, self.select.suggestedWidth())))
        self.select.blockSignals(False)
        self.stop()

    def stop(self):
        self.limit.stop()
        self.timer.stop()
        self.stream = None
        if self.source is not None:
            self.source.stop()
            self.source.deleteLater()
            self.source = None
        self.test.setText("检测音量")
        self.meter.setValue(0)
        try:
            device = select_input(self.select.currentData())
            self.status.setText("当前输入 · " + device.description())
            self.test.setEnabled(True)
        except (MicUnavailable, ImportError, RuntimeError) as exc:
            self.test.setEnabled(False)
            self.status.setText(str(exc) if isinstance(exc, MicUnavailable) else "麦克风暂不可用。")

    def _toggle(self):
        if self.source is not None:
            self.stop()
            return
        try:
            from PySide6.QtMultimedia import QAudioSource
            device = select_input(self.select.currentData())
            self.source = QAudioSource(device, audio_format(device), self)
            self.stream = self.source.start()
            if self.stream is None:
                raise RuntimeError
        except (MicUnavailable, RuntimeError, ImportError) as exc:
            self.stop()
            self.status.setText(str(exc) if isinstance(exc, MicUnavailable) else "无法录音，请检查麦克风权限。")
            return
        self.status.setText("本地检测 · " + device.description() + " · 10 秒后停止")
        self.test.setText("停止检测")
        self.timer.start(75)
        self.limit.start(10000)

    def _level(self):
        if self.stream is None:
            return
        raw = bytes(self.stream.readAll())
        samples = memoryview(raw)[:len(raw) // 2 * 2].cast("h")
        peak = max(map(abs, samples), default=0)
        self.meter.setValue(max(0, round(60 + 20 * log10(max(1, peak) / 32768))))

    def hideEvent(self, event):
        if self.source is not None:
            self.stop()
        super().hideEvent(event)
