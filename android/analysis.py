"""OpenAI-compatible phone media analysis. No CLI, shell, profiles or paths from the renderer."""

from __future__ import annotations

from pathlib import Path

from backend import ai_providers as net
from backend import ai_worker, local_speech
from backend.media_policy import MediaError


def connection(raw: dict, purpose: str = "text"):
    if raw.get("kind") not in ("chat", "responses"):
        raise MediaError("请选择 Chat 或 Responses 接口。")
    if not raw.get("baseUrl", "").strip():
        raise MediaError("请填写 AI 基础地址。")
    if raw.get("speech", "off") not in ("api", "local", "off"):
        raise MediaError("转写选项无效。")
    model = raw.get({"text": "model", "speech": "speechModel", "vision": "visionModel"}[purpose], "")
    if purpose == "vision" and not model:
        model = raw.get("model", "")
    return net.validate_profile(
        {
            "kind": raw["kind"],
            "baseUrl": raw["baseUrl"],
            "model": model,
            "purpose": purpose,
            "apiKey": raw.get("apiKey", ""),
            "name": "手机 API",
        }
    )


def ensure_text(path):
    if path and Path(path).suffix.lower() in (".txt", ".vtt", ".srt", ".ass", ".ssa"):
        file = Path(path)
        if file.stat().st_size > 16 * 1024 * 1024:
            raise MediaError("字幕或文本不能超过 16 MB。")
        with file.open("rb") as f:
            head = f.read(256).removeprefix(b"\xef\xbb\xbf").strip()
        if head.startswith((b"# Netscape HTTP Cookie File", b"# HTTP Cookie File", b"-----BEGIN ")):
            raise MediaError("不能把 Cookie 或密钥文件作为总结素材。")


def perform(action, data, emit):
    raw = data["profile"]
    profile = connection(raw)
    if action == "ai.models":
        return net.list_models(profile)[:600]
    if not profile["model"]:
        raise MediaError("请先填写文字模型。")
    if action == "ai.validate":
        if raw.get("speech") == "api" and not connection(raw, "speech")["model"]:
            raise MediaError("在线转写需要填写语音模型。")
        connection(raw, "vision")
        return {"baseUrl": profile["baseUrl"]}
    if action == "ai.test":
        return net.test_connection(profile)
    if action == "ai.ask":
        note = data["note"]
        evidence = {
            k: note.get(k)
            for k in ("id", "title", "summary", "points", "chapters", "frames", "segments", "duration")
        }
        return ai_worker.run(
            {
                "op": "answer",
                "notes": [evidence],
                "profile": profile,
                "question": data["question"],
                "history": note.get("chat", [])[-12:],
            },
            lambda _: None,
        )
    if action != "ai.run":
        raise ValueError("不支持的分析操作。")
    ensure_text(data["path"])
    ensure_text(data.get("subtitle"))
    opts = data["options"]
    mode = opts.get("mode", "auto")
    if mode not in ("auto", "subtitle", "speech", "visual"):
        raise ValueError("不支持的分析方式。")
    if opts.get("style") not in ("notes", "brief", "study", "meeting"):
        raise ValueError("不支持的笔记类型。")
    if opts.get("language") not in ("zh-Hans", "zh-Hant", "en", "ja", "original"):
        raise ValueError("不支持的语言。")
    vision = (mode == "visual" or opts.get("vision") is True) and connection(raw, "vision")
    speech = None
    if mode in ("auto", "speech"):
        if raw.get("speech") == "local":
            speech = {"kind": local_speech.PROFILE}
        elif raw.get("speech") == "api":
            speech = connection(raw, "speech")
    note = ai_worker.run(
        {
            "op": "summarize",
            "path": data["path"],
            "subtitle": data.get("subtitle"),
            "settings": opts,
            "profile": profile,
            "speech": speech,
            "vision": vision or None,
            "folder": str(Path.cwd()),
        },
        lambda event: emit("progress", event),
    )
    return {**note, "memo": "", "chat": [], "model": profile["model"], "provider": "手机 API"}
