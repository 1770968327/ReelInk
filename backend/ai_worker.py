"""Run one paid operation in an interruptible process with no access to UI state."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .media_policy import MediaError


def run(job, send):
    from .ai_notes import answer, synthesize

    settings = job.get("settings", {})
    profile = job["profile"]
    if job["op"] == "answer":
        return answer(job["notes"], job["question"], profile=profile, history=job.get("history", []))
    from .ai_media import prepare

    folder = Path(job["folder"])

    def report(update):
        send(
            {
                "event": "progress",
                "stage": str(update.get("stage", "分析中"))[:100],
                "progress": update.get("progress", 0),
            }
        )

    media = prepare(
        Path(job["path"]),
        subtitle=Path(job["subtitle"]) if job.get("subtitle") else None,
        speech=job.get("speech"),
        vision=bool(job.get("vision")),
        mode=settings["mode"],
        folder=folder,
        emit=report,
    )
    report({"stage": "整理关键内容", "progress": 50})
    note = synthesize(
        media,
        profile=profile,
        vision=job.get("vision"),
        style=settings["style"],
        language=settings["language"],
        folder=folder,
        emit=report,
    )
    if not note.get("summary"):
        raise MediaError("模型没有返回可用的摘要。")
    warnings = dict.fromkeys(str(v).strip() for v in (media.get("warning"), note.get("warning")) if v)
    return {
        **{
            k: note[k]
            for k in ("title", "summary", "points", "chapters", "tags", "actions", "mindmap", "frames")
            if k in note
        },
        "segments": media.get("segments", []),
        "duration": media.get("duration", 0),
        "source": media["source"],
        "timing": media.get("timing", "exact"),
        "warning": " ".join(warnings),
    }


def serve_one(send):
    try:
        job = json.loads(sys.stdin.readline())
        result = run(job, send)
        send({"event": "result", "data": result})
    except MediaError as error:
        send({"event": "error", "message": str(error)[:400]})
    except FileNotFoundError:
        send({"event": "error", "message": "找不到文件或所需的处理组件，请检查文件位置。"})
    except OSError as error:
        send(
            {
                "event": "error",
                "message": "磁盘空间不足。"
                if error.errno == 28
                else "文件处理失败，请检查磁盘权限和文件是否可用。",
            }
        )
    except Exception:
        send({"event": "error", "message": "未能完成分析，请检查输入文件和模型配置。"})
