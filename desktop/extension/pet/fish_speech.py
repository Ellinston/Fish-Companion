"""Synthesize only final, opt-in replies via the desktop pet's existing voice channel."""
import re
import weakref
import logging

_screen_readers = weakref.WeakSet()


def spoken_text(text):
    # Skip code, URLs and Markdown formatting. Bound each request for cost and latency.
    text = re.sub(r"```[\s\S]*?(?:```|$)|`[^`\n]*`|https?://\S+", " ", str(text or ""))
    text = re.sub(r"[#*_~>|]", "", text)
    text = " ".join(text.split())
    if len(text) <= 240:
        return text
    parts = re.split(r"(?<=[。！？.!?])", text[:240])
    return "".join(parts[:-1]) or text[:239] + "…"


def notify_screen(text):
    for reader in tuple(_screen_readers):
        reader.speak(text, screen=True)


class ReplyReader:
    def __init__(self, shell):
        self.shell = shell

    def start(self):
        from .chat.service import ChatService
        ChatService.register_global_finished(self.speak)
        _screen_readers.add(self)

    def stop(self):
        from .chat.service import ChatService
        ChatService.unregister_global_finished(self.speak)
        _screen_readers.discard(self)

    def speak(self, text, screen=False):
        key = "screen_reply_voice_enabled" if screen else "chat_reply_voice_enabled"
        if self.shell.config.get(key, False) is not True:
            return
        line = spoken_text(text)
        if line:
            try:
                self.shell._ensure_chime_service().speak(
                    line, log_tag="识屏朗读" if screen else "回复朗读", respect_quiet=screen
                )
            except Exception as exc:
                logging.warning("语音暂不可用 (%s)", type(exc).__name__)
