"""Synthesize only final, opt-in replies via the desktop pet's existing voice channel."""
import re
import weakref
import logging

_readers = weakref.WeakSet()


def spoken_text(text):
    # Skip code, URLs and Markdown formatting. Bound each request for cost and latency.
    text = re.sub(r"```[\s\S]*?(?:```|$)|`[^`\n]*`|https?://\S+", " ", str(text or ""))
    text = re.sub(r"[#*_~>|]", "", text)
    text = " ".join(text.split())
    if len(text) <= 240:
        return text
    parts = re.split(r"(?<=[。！？.!?])", text[:240])
    return "".join(parts[:-1]) or text[:239] + "…"


def notify_chat(text, question):
    for reader in tuple(_readers):
        reader.speak(text, question=question)


def notify_screen(text):
    for reader in tuple(_readers):
        reader.speak(text, screen=True)


class ReplyReader:
    def __init__(self, shell):
        self.shell = shell

    def start(self):
        _readers.add(self)

    def stop(self):
        _readers.discard(self)

    def _tone(self, line, question):
        cfg = self.shell.config
        if (cfg.get("chat_natural_voice_enabled", True) is True
                and cfg.get("voice_chime_tts_backend") == "qwen"
                and cfg.get("voice_chime_qwen_voice", "Maia") == "Maia"):
            try:
                from .fish_tone import delivery
                return delivery(line, question)
            except Exception as exc:
                logging.warning("语气处理失败，使用原文 (%s)", type(exc).__name__)

    def speak(self, text, screen=False, question=""):
        key = "screen_reply_voice_enabled" if screen else "chat_reply_voice_enabled"
        if self.shell.config.get(key, False) is not True:
            return
        line = spoken_text(text)
        if line:
            try:
                service = self.shell._ensure_chime_service()
                if screen:
                    service.speak(line, log_tag="识屏朗读", respect_quiet=True)
                else:
                    tone = self._tone(line, question)
                    options = {"tone": tone} if tone else {}
                    service.speak(line, log_tag="回复朗读", respect_quiet=False, **options)
            except Exception as exc:
                logging.warning("语音暂不可用 (%s)", type(exc).__name__)
