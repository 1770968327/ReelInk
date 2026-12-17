"""OpenAI-compatible providers and Windows user-scoped credential protection."""

from __future__ import annotations

import base64
import ctypes
import json
import math
import os
import re
import secrets
import tempfile
import wave
from pathlib import Path

from . import ai_cli
from .ai_http import normalize_base, request
from .media_policy import MediaError

_KEY_PREFIX = "dpapi:v1:"
_MIB = 1024 * 1024
_JPEG = "data:image/jpeg;base64,"
_AUDIO = {
    ".mp3": "audio/mpeg",
    ".mpga": "audio/mpeg",
    ".mpeg": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".wav": "audio/wav",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".webm": "audio/webm",
}
_SECRET_ERROR = "无法读取受保护的密钥，请在当前 Windows 账户下重新填写。"


def _dpapi(raw: bytes, *, decrypt=False) -> bytes:
    if os.name != "nt":
        raise MediaError("需要 Windows 数据保护服务才能安全保存密钥。")
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = (("size", wintypes.DWORD), ("data", ctypes.c_void_p))

    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    func = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    ptr = ctypes.POINTER(Blob)
    func.argtypes = [ptr, ctypes.c_void_p, ptr, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ptr]
    func.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel.LocalFree.restype = ctypes.c_void_p
    src = ctypes.create_string_buffer(raw)
    label = ctypes.create_string_buffer(b"VideoDw/credentials/v1")
    incoming = Blob(len(raw), ctypes.addressof(src))
    entropy = Blob(len(label) - 1, ctypes.addressof(label))
    result = Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN and current account scope, never LOCAL_MACHINE.
        if not func(ctypes.byref(incoming), None, ctypes.byref(entropy), None, None, 1, ctypes.byref(result)):
            raise MediaError(_SECRET_ERROR if decrypt else "无法使用 Windows 保护密钥，未保存明文。")
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(src, 0, len(src))
        if result.data:
            ctypes.memset(result.data, 0, result.size)
            kernel.LocalFree(result.data)


def protect(secret: str) -> str:
    # The sealed value can include endpoint binding metadata in addition to the key.
    if not isinstance(secret, str) or len(secret.encode("utf-8", "replace")) > 32768:
        raise MediaError("密钥格式无效。")
    if not secret:
        return ""
    try:
        return _KEY_PREFIX + base64.b64encode(_dpapi(secret.encode())).decode("ascii")
    except (OSError, UnicodeError):
        raise MediaError("无法使用 Windows 保护密钥，未保存明文。") from None


def unprotect(ciphertext: str) -> str:
    if ciphertext == "":
        return ""
    if not isinstance(ciphertext, str) or len(ciphertext) > 65536 or not ciphertext.startswith(_KEY_PREFIX):
        raise MediaError(_SECRET_ERROR)
    try:
        blob = base64.b64decode(ciphertext[len(_KEY_PREFIX) :], validate=True)
        if not blob:
            raise ValueError
        return _dpapi(blob, decrypt=True).decode()
    except (OSError, ValueError):
        raise MediaError(_SECRET_ERROR) from None


def _field(raw: dict, name: str, limit: int, default="") -> str:
    value = raw.get(name, default)
    if not isinstance(value, str) or len(value) > limit or re.search(r"[\x00-\x1F\x7f\ud800-\udfff]", value):
        raise MediaError("请检查模型配置中的字段格式。")
    return value.strip()


def validate_profile(profile: dict) -> dict:
    """Return private, normalized settings only. The caller redacts the key for the UI."""
    if not isinstance(profile, dict):
        raise MediaError("请选择有效的 AI 服务配置。")
    kind = _field(profile, "kind", 16, "chat")
    purpose = _field(profile, "purpose", 16, "text")
    if kind not in ("chat", "responses", "codex") or purpose not in ("text", "speech", "vision"):
        raise MediaError("请选择正确的接口类型和用途。")
    key = _field(profile, "apiKey", 8192)
    if key and not re.fullmatch(r"[\x21-\x7e]+", key):
        raise MediaError("API 密钥中包含无效字符。")
    base = _field(profile, "baseUrl", 2048)
    cli = _field(profile, "cliPath", 2048) if kind == "codex" else ""
    model = _field(profile, "model", 256)
    if kind == "codex":
        if purpose == "speech":
            raise MediaError("语音转写需要兼容音频转写接口的服务。")
        ai_cli.validate_path(cli)
        if model.startswith("-"):
            raise MediaError("Codex 模型名称无效。")
    if base or kind != "codex":
        base, _ = normalize_base(base or "https://api.openai.com/v1")
    normalized = {
        "kind": kind,
        "purpose": purpose,
        "name": _field(profile, "name", 128),
        "id": _field(profile, "id", 128),
        "model": model,
        "baseUrl": base,
        "apiKey": key,
        "cliPath": cli,
    }
    if len(key) >= 8 and any(key in normalized[k] for k in ("name", "id", "baseUrl", "model", "cliPath")):
        raise MediaError("请仅在密钥栏填写 API 密钥。")
    return normalized


def _clean(text: str, profile: dict) -> str:
    if re.search(r"[\x00\ud800-\udfff]", text):
        raise MediaError("服务返回的文本无效，请重试。")
    key = profile["apiKey"]
    if key and (text == key or len(key) >= 4 and key in text):
        raise MediaError("服务返回内容包含敏感信息，已阻止保存。")
    return text.strip()


def list_models(profile: dict) -> list[str]:
    cfg = validate_profile(profile)
    if cfg["kind"] == "codex" and not cfg["baseUrl"]:
        # No network model catalogue can safely be inferred from CLI credentials.
        return [cfg["model"]] if cfg["model"] else []
    payload = request(cfg, "/models", timeout=20)[0]
    models = payload.get("data", payload.get("models"))
    if not isinstance(models, list):
        raise MediaError("服务未提供模型列表，请手动填写模型名称。")
    names = set()
    for entry in models:
        name = entry.get("id", entry.get("name")) if isinstance(entry, dict) else entry
        if (
            isinstance(name, str)
            and name.strip()
            and len(name) <= 256
            and not re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", name)
        ):
            names.add(_clean(name, cfg))
    return sorted(names, key=str.casefold)


def _frame_probe() -> str:
    # A synthetic 32×32 grey JPEG. Never attach user files to a connection test.
    frame = bytes.fromhex("ffd8 ffdb004300") + b"\x10" * 64
    frame += bytes.fromhex("ffc0000b080020002001011100")
    for table in (0, 16):
        frame += bytes.fromhex("ffc40014") + bytes((table, 1)) + b"\0" * 16
    frame += bytes.fromhex("ffda0008010100003f00 00000000 ffd9")
    return _JPEG + base64.b64encode(frame).decode("ascii")


def test_connection(profile: dict) -> str:
    cfg = validate_profile(profile)
    if cfg["kind"] == "codex":
        return ai_cli.version(cfg)
    if cfg["purpose"] == "speech":
        models = list_models(cfg)
        if cfg["model"] and cfg["model"] not in models:
            raise MediaError("模型列表中没有这个转写模型，请核对服务，或在“模型分配”选择本机转写。")
        return "已连接模型列表，未上传音频或执行转写。"
    images = [_frame_probe()] if cfg["purpose"] == "vision" else None
    complete(cfg, "Only respond with OK.", "OK", images=images, timeout=35)
    return "视觉模型已返回回复。" if images else "模型已返回回复。"


def test_speech(profile: dict) -> str:
    """Only on explicit request, exercise the real endpoint with generated silence."""
    cfg = validate_profile({**profile, "purpose": "speech"})
    with tempfile.TemporaryDirectory(prefix="VideoDw-voice-check-") as tmp:
        audio = Path(tmp) / "sample.wav"
        with wave.open(str(audio), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            file.writeframes(bytes(32000 * 2))
        transcribe(cfg, audio, timeout=40)
    return "转写接口已接受测试音频。未发送你的文件，实际识别效果取决于素材。"


def _images(images) -> list[bytes]:
    if images is None:
        return []
    if not isinstance(images, list) or len(images) > 20:
        raise MediaError("每次最多发送 20 张图片。")
    out = []
    limit = 20 * _MIB
    for image in images:
        if not isinstance(image, str) or not image.startswith(_JPEG):
            raise MediaError("仅支持 JPEG 数据图片。")
        if len(image) > len(_JPEG) + 4 * ((limit + 2) // 3):
            raise MediaError("单次请求的图片总大小不能超过 20 MiB。")
        try:
            raw = base64.b64decode(image[len(_JPEG) :], validate=True)
        except ValueError:
            raise MediaError("JPEG 图片数据无效。") from None
        if not raw.startswith(b"\xff\xd8\xff"):
            raise MediaError("不是有效的 JPEG 图片。")
        limit -= len(raw)
        if limit < 0:
            raise MediaError("单次请求的图片总大小不能超过 20 MiB。")
        out.append(raw)
    return out


def _content(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(
            part["text"]
            for part in value
            if isinstance(part, dict)
            and part.get("type", "text") in ("text", "output_text")
            and isinstance(part.get("text"), str)
        )
    return ""


def _completion(events: list[dict]) -> str:
    deltas = []
    finals = []
    done = []
    for event in events:
        kind = event.get("type")
        if kind == "response.output_text.delta":
            deltas.append(_content(event.get("delta")))
        elif kind == "response.output_text.done":
            done.append(_content(event.get("text")))
        elif kind == "response.output_item.done":
            item = event.get("item")
            if isinstance(item, dict) and item.get("type") == "message":
                finals.append(_content(item.get("content")))
        elif kind in ("response.refusal.delta", "response.refusal.done"):
            raise MediaError("模型未能按要求生成内容。")
        choices = event.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            part = choices[0]
            if part.get("finish_reason") == "length":
                raise MediaError("模型输出达到长度限制，请缩短输入。")
            msg = part.get("delta") or part.get("message")
            if isinstance(msg, dict):
                if msg.get("refusal") or part.get("finish_reason") == "content_filter":
                    raise MediaError("模型未能按要求生成内容。")
                deltas.append(_content(msg.get("content")))
        response = event.get("response") if kind == "response.completed" else event
        if isinstance(response, dict):
            whole = _content(response.get("output_text"))
            if not whole and isinstance(response.get("output"), list):
                whole = "\n".join(
                    _content(row.get("content"))
                    for row in response["output"]
                    if isinstance(row, dict) and row.get("type", "message") == "message"
                )
            if whole.strip():
                return whole
    return "".join(finals) or "".join(done) or "".join(deltas)


def complete(profile: dict, system: str, prompt: str, *, images: list[str] | None = None, timeout=110) -> str:
    cfg = validate_profile(profile)
    if cfg["purpose"] == "speech":
        raise MediaError("请选择文本或视觉模型。")
    if not isinstance(system, str) or not isinstance(prompt, str) or not (prompt.strip() or images):
        raise MediaError("请提供有效的模型输入。")
    if len(system.encode("utf-8", "replace")) + len(prompt.encode("utf-8", "replace")) > _MIB:
        raise MediaError("请求内容过大，请缩短文本或减少图片。")
    frames = _images(images)
    if cfg["kind"] == "codex":
        return _clean(ai_cli.complete(cfg, system, prompt, frames, timeout), cfg)
    if not cfg["model"]:
        raise MediaError("请先选择模型。")
    payload = {"model": cfg["model"], "stream": True}
    if cfg["kind"] == "responses":
        endpoint = "/responses"
        content = [{"type": "input_text", "text": prompt}]
        content.extend({"type": "input_image", "image_url": image} for image in images or [])
        payload.update(instructions=system, input=[{"role": "user", "content": content}], store=False)
    else:
        endpoint = "/chat/completions"
        content = prompt
        if images:
            content = [{"type": "text", "text": prompt}]
            content.extend({"type": "image_url", "image_url": {"url": image}} for image in images)
        payload["messages"] = [{"role": "system", "content": system}, {"role": "user", "content": content}]
    events = request(
        {**cfg, "purpose": "vision"} if frames else cfg,
        endpoint,
        body=json.dumps(payload, ensure_ascii=False).encode("utf-8", "replace"),
        timeout=timeout,
    )
    answer = _clean(_completion(events), cfg)
    if not answer:
        raise MediaError("模型没有返回可用文本，请检查接口类型和模型。")
    return answer


def _multipart(model: str, audio: Path):
    suffix = audio.suffix.lower()
    if suffix not in _AUDIO:
        raise MediaError("转写文件格式无效，请使用 MP3 或 WAV 音频。")
    try:
        if audio.is_symlink() or not audio.is_file():
            raise MediaError("无法读取转写音频。")
        with audio.open("rb") as stream:
            data = stream.read(24 * _MIB + 1)
        if not data or len(data) > 24 * _MIB:
            raise MediaError("转写音频为空或超过 24 MiB，请分段重试。")
    except (OSError, ValueError):
        raise MediaError("无法读取转写音频。") from None
    fields = {"model": model, "response_format": "json"}
    if "whisper" in model.lower():
        fields.update({"response_format": "verbose_json", "timestamp_granularities[]": "segment"})
    elif "diarize" in model.lower():
        fields.update(response_format="diarized_json", chunking_strategy="auto")
    boundary = "VideoDw" + secrets.token_hex(18)
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{value}\r\n'.encode()
        for k, value in fields.items()
    ]
    # Never expose a local filename to the remote server.
    parts.extend(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="audio{suffix}"\r\n'
            f"Content-Type: {_AUDIO[suffix]}\r\n\r\n".encode(),
            data,
            f"\r\n--{boundary}--\r\n".encode(),
        )
    )
    return b"".join(parts), "multipart/form-data; boundary=" + boundary


def _seconds(value) -> float:
    try:
        n = float(value)
        if math.isfinite(n) and n > 0:
            return n
    except (ValueError, TypeError, OverflowError):
        pass
    return 0.0


def transcribe(profile: dict, audio: Path, *, timeout=120) -> list[dict]:
    cfg = validate_profile(profile)
    if cfg["kind"] == "codex" or not cfg["model"]:
        raise MediaError("请先配置语音转写接口与模型。")
    if not isinstance(audio, (str, Path)):
        raise MediaError("无法读取转写音频。")
    body, content_type = _multipart(cfg["model"], Path(audio))
    events = request(cfg, "/audio/transcriptions", body=body, content_type=content_type, timeout=timeout)
    segments = []
    text = None
    deltas = []
    recognized = False
    for event in events:
        kind = event.get("type")
        if kind == "transcript.text.delta":
            deltas.append(_content(event.get("delta")))
            recognized = True
            continue
        if isinstance(event.get("text"), str):
            text = event["text"]
            recognized = True
        source = event.get("segments") or event.get("words") or []
        if isinstance(event.get("segments"), list) or isinstance(event.get("words"), list):
            recognized = True
        if kind == "transcript.text.segment":
            source = [event]
        if not isinstance(source, list):
            raise MediaError("转写结果格式不正确。")
        for row in source:
            if not isinstance(row, dict):
                continue
            line = _clean(_content(row.get("text") or row.get("word")), cfg)
            if not line:
                continue
            start, end = _seconds(row.get("start")), _seconds(row.get("end"))
            if end <= start:
                start = end = 0.0
            segments.append({"start": start, "end": end, "text": line})
    if segments:
        return segments
    if not recognized:
        raise MediaError("转写服务未返回可识别的结果。")
    text = _clean(text or "".join(deltas), cfg)
    return [{"start": 0.0, "end": 0.0, "text": text}] if text else []
