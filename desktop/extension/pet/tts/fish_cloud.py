"""Cloud speech for the existing voice page. The two credentials are never interchangeable."""
from __future__ import annotations

import json
import secrets
import urllib.error
import urllib.parse
import urllib.request

from .base import TtsField, TtsProvider, TtsUnavailable, register

QWEN = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
SILICON = "https://api.siliconflow.cn/v1/audio"
COSY = "FunAudioLLM/CosyVoice2-0.5B"
ASR = "FunAudioLLM/SenseVoiceSmall"
SILICON_REF = "tts/silicon"
MAX_AUDIO = 16 * 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _request(url, *, key="", body=None, content_type="application/json", limit=MAX_AUDIO):
    # Follow system proxy settings. No cross-host auth forwarding or chargeable retries.
    headers = {"Content-Type": content_type} if body is not None else {}
    if key:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=25) as response:
            data = response.read(limit + 1)
    except urllib.error.HTTPError as exc:
        exc.close()
        raise ValueError(f"语音服务返回 HTTP {exc.code}，请检查密钥和额度。") from None
    except (OSError, ValueError, UnicodeError):
        raise ValueError("无法连接语音服务，请检查网络。") from None
    if not data or len(data) > limit:
        raise ValueError("语音服务响应为空或过大。")
    return data


def _post(url, key, payload):
    return _request(url, key=key, body=json.dumps(payload, ensure_ascii=False).encode())


def _audio_url(response):
    try:
        parts = urllib.parse.urlsplit(json.loads(response)["output"]["audio"]["url"])
    except (KeyError, ValueError, TypeError, AttributeError):
        raise ValueError("百炼没有返回可用的音频地址。") from None
    # The Beijing API can return a signed HTTP OSS URL. Upgrade it before downloading,
    # and never send the DashScope Authorization header with that second request.
    if parts.scheme not in ("http", "https") or parts.netloc not in (
        "dashscope-result-bj.oss-cn-beijing.aliyuncs.com",
        "dashscope-result-bj.oss-accelerate.aliyuncs.com",
    ):
        raise ValueError("未识别的百炼音频地址。")
    return parts._replace(scheme="https").geturl()


def _fields(provider, voices, hint):
    return (
        TtsField("voice", f"voice_chime_{provider}_voice", "中文音色", "点「立即试听」会应用当前设置。",
                 kind="select", default=voices[0][0], options=voices, allow_custom=False),
        TtsField("api_key", f"voice_chime_{provider}_api_key", "API Key", hint,
                 kind="secret", secret_ref=f"tts/{provider}"),
    )


class _Cloud(TtsProvider):
    def plan(self, values):
        voice = str(values.get("voice") or "")
        if voice not in dict(self.fields[0].options):
            voice = self.fields[0].default
        return {"provider": self.id, "voice": voice,
                "ext": "wav" if self.id == "qwen" else "mp3",
                "api_key": str(values.get("api_key") or "").strip()}

    def flavor(self, values):
        return f"{self.id}|{self.model}|{self.plan(values)['voice']}"

    def availability(self, values):
        return "" if self.plan(values)["api_key"] else self.availability_code

    def synth(self, text, plan, out_path):
        if not plan["api_key"]:
            raise TtsUnavailable(self.availability_code)
        raw = self.audio(text, plan["voice"], plan["api_key"])
        wav = raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"
        mp3 = raw[:3] == b"ID3" or (len(raw) > 1 and raw[0] == 255 and raw[1] & 224 == 224)
        if len(raw) < 45 or not (wav if plan["ext"] == "wav" else mp3):
            raise ValueError("语音服务返回的音频格式不正确。")
        with open(out_path, "wb") as stream:
            stream.write(raw)


class Qwen(_Cloud):
    id = "qwen"
    label = "千问 Flash（阿里云百炼）"
    model = "qwen3-tts-flash"
    availability_code = "qwen-key-missing"
    unavailable_message = "请在语音设置里填写百炼北京地域的 API Key。"
    fields = _fields("qwen", (("Maia", "四月 · 知性温柔"), ("Serena", "苏瑶 · 温柔"),
                             ("Cherry", "芊悦 · 明快")),
                     "请使用百炼北京地域的凭据。")

    def audio(self, text, voice, key):
        response = _post(QWEN, key, {"model": self.model,
                                      "input": {"text": text, "voice": voice, "language_type": "Chinese"}})
        return _request(_audio_url(response))


class Silicon(_Cloud):
    id = "silicon"
    label = "CosyVoice 2（硅基流动）"
    model = COSY
    availability_code = "silicon-key-missing"
    unavailable_message = "请在语音设置里填写硅基流动的 API Key。"
    fields = _fields("silicon", (
        ("claire", "Claire · 温柔"), ("diana", "Diana · 轻快"), ("anna", "Anna · 沉稳"),
        ("bella", "Bella · 热情"), ("alex", "Alex · 男声"),
    ), "语音对话和聊天窗 F4 听写共用此凭据。")

    def audio(self, text, voice, key):
        return _post(SILICON + "/speech", key, {
            "model": COSY, "voice": f"{COSY}:{voice}", "input": text, "response_format": "mp3",
        })


def transcribe(wav: bytes, key: str) -> str:
    """One user-confirmed in-memory recording. No automatic send to the chat model."""
    if not key or not wav.startswith(b"RIFF") or len(wav) < 45 or len(wav) > 8 * 1024 * 1024:
        raise ValueError("录音无效或未配置听写密钥。")
    boundary = secrets.token_hex(24)
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n{ASR}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="voice.wav"\r\n'
            'Content-Type: audio/wav\r\n\r\n').encode() + wav + f"\r\n--{boundary}--\r\n".encode()
    data = _request(SILICON + "/transcriptions", key=key, body=body,
                    content_type="multipart/form-data; boundary=" + boundary, limit=65536)
    try:
        text = json.loads(data)["text"]
    except (KeyError, TypeError, ValueError):
        raise ValueError("听写服务没有返回文字。") from None
    if not isinstance(text, str) or not text.strip():
        raise ValueError("没有听清，请再试一次。")
    return text.strip()


register(Qwen())
register(Silicon())
