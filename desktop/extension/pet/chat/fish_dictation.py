"""Explicit start/stop dictation for chat windows and the global voice shortcut. No background listener."""
from __future__ import annotations

import io
import threading
import wave
import weakref
from time import monotonic

from PySide6.QtCore import QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QPushButton, QToolTip

from .. import tts_secrets
from ..fish_mic import MicUnavailable, audio_format, device_key, select_input
from ..tts.fish_cloud import SILICON_REF, transcribe

LIMIT_SECONDS = 30
TIP = "按 F4 开始，再按一次将录音发往硅基流动听写。Esc 取消，最长 30 秒。"


def encode_wav(pcm, rate):
    if len(pcm) < rate // 5:
        raise ValueError("录音过短，请检查麦克风。")
    data = io.BytesIO()
    with wave.open(data, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(pcm[:rate * 2 * LIMIT_SECONDS])
    return data.getvalue()


class SpeechInput(QObject):
    done = Signal(int, str, str)
    _recorders = weakref.WeakSet()

    def __init__(self, parent=None, *, config=None):
        super().__init__(parent)
        self.config = config
        self.inputs = None
        self._recorders.add(self)
        self.deadline = 0.0
        self.timer = QTimer(self, singleShot=True)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._timeout)
        self.done.connect(self._finish, Qt.ConnectionType.QueuedConnection)
        self.source = self.device = None
        self.waiting = False
        self.generation = 0
        self.data = bytearray()

    def _timeout(self):
        self.cancel()

    def toggle(self):
        if self.waiting:
            return
        if self.source is not None and self.deadline and monotonic() >= self.deadline:
            self._timeout()
            return
        if any(other is not self and other.source is not None for other in self._recorders):
            self._notice("另一个语音输入正在录音，请先结束。")
            return
        key = tts_secrets.get(SILICON_REF)
        if not key:
            self.cancel()
            self._notice("请在设置 → 语音填写硅基流动密钥，或用 Win+H 听写。")
            return
        if self.source is None:
            try:
                self._start()
            except MicUnavailable as exc:
                self.cancel()
                self._notice(str(exc))
            except Exception:
                self.cancel()
                self._notice("无法启动录音，请检查麦克风或系统权限。")
            return
        self._check_device()
        if self.source is None:
            return
        try:
            self._drain()
            wav = encode_wav(self.data, self.rate)
        except (ValueError, RuntimeError):
            self.cancel()
            self._notice("没有录到足够的声音，请再试一次。")
            return
        if self.deadline and monotonic() >= self.deadline:
            self._timeout()
            return
        self._release()
        generation = self.generation
        self.waiting = True
        self._recognizing()

        def recognize():
            try:
                result = transcribe(wav, key), ""
            except Exception:
                result = "", "听写失败，请检查网络、硅基流动密钥和额度。"
            try:
                self.done.emit(generation, *result)
            except RuntimeError:
                pass  # The window has already been destroyed.

        threading.Thread(target=recognize, daemon=True, name="fish-dictate").start()

    def _start(self):
        from PySide6.QtMultimedia import QAudioSource, QMediaDevices

        choice = self.config.get("voice_input_device", "auto") if self.config is not None else "auto"
        mic = select_input(choice)
        fmt = audio_format(mic)
        self.mic_name = mic.description()
        self.mic_key = device_key(mic)
        self.inputs = QMediaDevices(self)
        self.inputs.audioInputsChanged.connect(self._check_device)
        self.rate = fmt.sampleRate()
        self.source = QAudioSource(mic, fmt, self)
        self.device = self.source.start()
        if self.device is None:
            raise RuntimeError("Cannot open microphone")
        self.device.readyRead.connect(self._drain)
        self.deadline = monotonic() + LIMIT_SECONDS
        self._recording()
        self.timer.start(LIMIT_SECONDS * 1000)

    def _check_device(self):
        if self.inputs is not None and not any(
            device_key(item) == self.mic_key for item in self.inputs.audioInputs()
        ):
            self.cancel()
            self._notice("麦克风已断开，录音已丢弃。请重新开始。")

    def _drain(self):
        if self.device is not None:
            available = self.rate * LIMIT_SECONDS * 2 - len(self.data)
            self.data.extend(bytes(self.device.readAll())[:available])

    def _release(self):
        self.deadline = 0.0
        self.timer.stop()
        self.device = None
        if self.inputs is not None:
            self.inputs.deleteLater()
            self.inputs = None
        if self.source is not None:
            self.source.stop()
            self.source.deleteLater()
            self.source = None
        self.data.clear()

    def cancel(self):
        self.generation += 1
        self._release()
        self.waiting = False

    def _finish(self, generation, text, error):
        if generation != self.generation or not self.waiting:
            return
        self.cancel()
        if error:
            self._notice(error)
        else:
            self._accept(text)


class Dictation(SpeechInput):
    def __init__(self, composer, config=None):
        super().__init__(composer, config=config)
        self.editor = composer.input
        self.button = QPushButton("听写 F4", composer)
        self.button.setAutoDefault(False)
        self.button.setToolTip(TIP)
        self.button.setAccessibleName("语音听写 F4")
        self.button.setAccessibleDescription(TIP)
        self.button.clicked.connect(self.toggle)
        self.shortcut = QShortcut(QKeySequence("F4"), composer)
        self.shortcut.setAutoRepeat(False)
        self.shortcut.activated.connect(self.toggle)
        self.escape = QShortcut(QKeySequence("Escape"), composer)
        self.escape.activated.connect(self.cancel)
        self.escape.setEnabled(False)
        composer.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Hide:
            self.cancel()
        return False

    def _notice(self, text):
        self.button.setToolTip(text)
        if self.button.isVisible():
            QToolTip.showText(self.button.mapToGlobal(self.button.rect().topLeft()), text, self.button)

    def _recording(self):
        self.button.setText("录音中 · F4 转写")
        self.button.setToolTip("再按 F4 上传到硅基流动听写，Esc 或 30 秒超时丢弃。")
        self.escape.setEnabled(True)

    def _recognizing(self):
        self.button.setText("识别中…")
        self.button.setEnabled(False)
        self.button.setToolTip("Esc 放弃本次结果。")

    def cancel(self):
        super().cancel()
        self.escape.setEnabled(False)
        self.button.setEnabled(True)
        self.button.setText("听写 F4")
        self.button.setToolTip(TIP)

    def _accept(self, text):
        cursor = self.editor.textCursor()
        cursor.clearSelection()
        cursor.insertText(text)
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()
