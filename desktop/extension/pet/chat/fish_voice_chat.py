"""Explicit two-press voice turns without a composer or a focus change."""
from pathlib import Path

from .. import catalog
from .fish_dictation import LIMIT_SECONDS, SpeechInput
from .models import ChatMessage
from .prompt import PromptBuilder
from .service import ChatService
from .session_store import SessionStore


class VoiceChat(SpeechInput):
    def __init__(self, shell):
        super().__init__(config=shell.config)
        self.shell = shell
        self.service = ChatService(parent=self)
        self.service.finished.connect(self._reply)
        self.service.error.connect(self._failed)
        self.service.stopped.connect(self._failed)
        self.request = None
        self.prompt = PromptBuilder(Path(__file__).resolve().parents[2] / "assets" / "characters")
        config = shell.instance.config
        self.store = SessionStore(config.dir, getattr(config, "instance_id", ""))

    def _notice(self, text, duration=5000):
        target = self.shell._hotkey_overlay() or self.shell.instance.win
        if target is None or not target.show_bubble(text, duration_ms=duration):
            self.shell.system_notify("语音对话", text, duration_ms=min(duration, 5000))

    def _character(self):
        return str(self.shell._identity_config().get("character", catalog.DEFAULT_CHARACTER))

    def _window_session(self):
        window = self.shell.instance.chat_window
        session = getattr(window, "session", None)
        if session is not None and session.character_id == self.character:
            return session.session_id
        return None

    def toggle(self):
        if self.request is not None:
            self._notice("正在回答，稍后再说吧。")
            return
        if self.waiting:
            self._notice("正在识别，托盘可取消。")
            return
        if self.source is None:
            self.character = self._character()
            self.window_session = self._window_session()
        elif self._changed():
            self.discard()
            return
        super().toggle()

    def _changed(self):
        return self.character != self._character() or self.window_session != self._window_session()

    def _recording(self):
        key = self.shell.config.get("hotkey_voice_chat")
        self._notice(f"录音中 · {self.mic_name}\n再按 {key} 识别并发送\n托盘可取消，{LIMIT_SECONDS} 秒超时丢弃",
                     LIMIT_SECONDS * 1000)

    def _recognizing(self):
        self._notice("正在识别语音…")

    def _timeout(self):
        self.cancel()
        self._notice("录音超时，已丢弃。")

    def discard(self):
        if self.source is not None or self.waiting:
            self.cancel()
            self._notice("已取消语音输入。")
        else:
            self._notice("当前没有待发送的语音。")

    def _accept(self, text):
        text = text.strip()
        if not text:
            self._notice("没听清，请再说一次。")
            return
        if self._changed():
            self._notice("角色或会话已切换，语音未发送。")
            return
        try:
            self._send(text)
        except Exception:
            self._notice("语音对话启动失败，请检查 AI 设置。")

    def _send(self, text):
        config = self.shell.instance.config
        settings = config.chat_settings()
        provider = settings.active_config
        provider.api_key = config.resolve_api_key(provider)
        if self.window_session:
            session = self.store.load(self.window_session, self.character)
            if session is None:
                self._notice("会话已删除，语音未发送。")
                return
        else:
            sessions = self.store.list(self.character)
            session = sessions[0] if sessions else None
        if session is None:
            session = self.store.create(self.character, settings.active_provider,
                                        self.prompt.effective_system_prompt(settings, self.character))
            self.store.save(session)
        messages = self.prompt.build_messages(settings, self.character, session.messages, text)
        self.session = session
        self.question = text
        self.request = self.service.send(messages, provider)
        self._notice("听到了，正在想…")

    def _reply(self, request, text):
        if self.request != request:
            return
        self.request = None
        # ChatService already delivers the final text to ReplyReader once.
        # Never redirect a delayed answer into a different or deleted conversation.
        window = self.shell.instance.chat_window
        current = self.store.load(self.session.session_id, self.character)
        if current and (not self.session.messages or current.messages):
            if self._window_session() == current.session_id and not window.service.busy:
                window.append_look_sync(self.question, text)
            else:
                self.store.append_messages(current, [ChatMessage("user", self.question),
                                                     ChatMessage("assistant", text)])
        if self.character == self._character():
            self._notice(text if len(text) <= 100 else text[:99] + "…", 10000)

    def _failed(self, request, error=""):
        if self.request == request:
            self.request = None
            self._notice("没有收到回答，请检查网络和 AI 对话设置。")
