"""Validate a phone-authored document. Never accept paths, credentials or queue state."""

from __future__ import annotations

import math
import time
import uuid

from .ai_config import CHOICES, field


def _text(value, limit=16000):
    if not isinstance(value, str) or "\0" in value or len(value) > limit:
        raise ValueError("笔记包含无效文字或内容过长。")
    return value


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 10**8:
        raise ValueError("笔记时间无效。")
    return value


def _array(items, limit):
    if not isinstance(items, list) or len(items) > limit:
        raise ValueError("笔记条目过多或格式不正确。")
    return items


def _rows(doc, key, limit):
    for value in _array(doc.get(key, []), limit):
        if not isinstance(value, dict):
            raise ValueError("笔记条目格式不正确。")
        yield value


def normalize(doc):
    title = field(doc.get("title"), 180, False)
    summary = _text(doc.get("summary"), 60000)
    if not summary.strip():
        raise ValueError("笔记摘要为空。")
    ident = uuid.uuid4().hex
    content = {
        "title": title,
        "summary": summary,
        "memo": _text(doc.get("memo", ""), 50000),
        "points": [_text(t) for t in _array(doc.get("points", []), 200)],
        "actions": [_text(t) for t in _array(doc.get("actions", []), 200)],
        "tags": [field(t, 100) for t in _array(doc.get("tags", []), 60)],
        "chapters": [
            {
                "start": _number(r.get("start", 0)),
                "title": _text(r.get("title"), 500),
                "body": _text(r.get("body", "")),
            }
            for r in _rows(doc, "chapters", 500)
        ],
        "segments": [
            {
                "start": _number(r.get("start", 0)),
                "end": _number(r.get("end", 0)),
                "text": _text(r.get("text"), 120000),
            }
            for r in _rows(doc, "segments", 30000)
        ],
        "mindmap": [
            {
                "title": _text(r.get("title"), 500),
                "children": [_text(c) for c in _array(r.get("children", []), 200)],
            }
            for r in _rows(doc, "mindmap", 100)
        ],
        "frames": [
            {"start": _number(r.get("start", 0)), "caption": _text(r.get("caption")), "file": ""}
            for r in _rows(doc, "frames", 24)
        ],
        "chat": [
            {
                "role": "user" if r.get("role") == "user" else "assistant",
                "content": _text(r.get("content"), 60000),
                **(
                    {
                        "citations": [
                            {"id": ident, "start": _number(c.get("start", 0))}
                            for c in _rows(r, "citations", 100)
                        ]
                    }
                    if r.get("citations")
                    else {}
                ),
            }
            for r in _rows(doc, "chat", 100)
        ],
    }
    if any(r["end"] < r["start"] for r in content["segments"]):
        raise ValueError("原文时间范围无效。")
    timestamp = time.time()
    options = {
        "profile": "",
        "model": "手机笔记",
        "provider": "影墨 Android",
        "mode": "subtitle",
        "vision": False,
        "style": doc["style"] if doc.get("style") in CHOICES["style"] else "notes",
        "language": doc["language"] if doc.get("language") in CHOICES["language"] else "zh-Hans",
    }
    meta = {
        "id": ident,
        "options": options,
        "title": title,
        "sourceTitle": "来自影墨 Android",
        "taskId": "",
        "platform": "local",
        "path": "",
        "subtitle": "",
        "sourceUrl": "",
        "progress": 100,
        "status": "completed",
        "stage": "已从手机导入",
        "playable": False,
        "warning": "",
        "error": "",
        "duration": _number(doc.get("duration", 0)),
        "snippet": summary[:210],
        "favorite": doc.get("favorite") is True,
        "tags": content["tags"],
        "timing": doc["timing"] if doc.get("timing") in ("chunk", "exact") else "none",
        "source": doc["source"] if doc.get("source") in ("speech", "visual", "subtitle") else "text",
        "createdAt": timestamp,
        "updatedAt": timestamp,
    }
    return meta, content
