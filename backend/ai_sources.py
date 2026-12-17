"""Resolve only files chosen by the user or committed by the download queue."""

from __future__ import annotations

import os
from pathlib import Path

from .local import SUBTITLES, SUPPORTED
from .service import exported_file, path_string

TEXT = SUBTITLES | {"txt"}


def _source(raw, *, subtitle=False):
    supplied = Path(path_string(raw))
    if supplied.is_symlink() or ":" in str(supplied)[len(supplied.drive) :]:
        raise ValueError("请选择本机的实际文件。")
    path = supplied.resolve()
    if str(path).startswith(("\\\\", "//")) or not path.is_file() or not path.stat().st_size:
        raise ValueError("文件已移动、为空或不在本机，请重新选择。")
    ext = path.suffix[1:].lower()
    if ext not in (TEXT if subtitle else SUPPORTED | TEXT):
        raise ValueError("请选择音视频、字幕或 TXT 文件。")
    if ext in TEXT:
        if path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("字幕或文本文件请控制在 16 MB 以内。")
        with path.open("rb") as stream:
            prefix = stream.read(180).removeprefix(b"\xef\xbb\xbf").strip()
        if prefix.startswith((b"# Netscape HTTP Cookie File", b"# HTTP Cookie File", b"-----BEGIN ")):
            raise ValueError("不能将凭据文件作为总结内容。")
    return path


def _stamp(path):
    if not path:
        return None
    stat = path.stat()
    return [os.path.normcase(str(path)), stat.st_size, stat.st_mtime_ns, stat.st_ino]


def _attach(meta, raw, caption):
    path = _source(raw)
    sub = _source(caption, subtitle=True) if caption else None
    text = path.suffix[1:].lower() in TEXT
    if text and sub:
        raise ValueError("已选择文本，不需要再附加字幕。")
    if text:
        if meta["options"]["mode"] in ("speech", "visual"):
            raise ValueError("字幕或文本文件请用字幕优先或仅使用字幕模式。")
        # A mixed batch can include media with frames plus standalone text.
        # Do not pass unneeded speech or vision connections to a text worker.
        plan = meta["options"]
        meta["options"] = {
            **plan,
            "vision": False,
            "mode": "subtitle",
            "speechProfile": "",
            "visionProfile": "",
            "revisions": {"profile": plan["revisions"]["profile"]},
        }
    meta.update(
        path=str(path),
        subtitle=str(sub or ""),
        playable=not text,
        status="queued",
        stage="等待分析",
        stamps=[_stamp(path), _stamp(sub)],
    )


def attach_task(meta, task):
    path = exported_file(task)
    sub = ""
    if meta["options"]["mode"] in ("auto", "subtitle") and task["format"] != "srt":
        for name in task.get("extras", []):
            candidate = Path(name)
            if (
                candidate.suffix.lower() == ".srt"
                and not candidate.is_symlink()
                and candidate.is_file()
                and candidate.resolve().parent == path.resolve().parent
            ):
                sub = str(candidate)
                break
    _attach(meta, str(path), meta.get("subtitle") or sub)


def select(spec, tasks, options):
    if not isinstance(spec, dict):
        raise ValueError("请检查要分析的素材。")
    task_id = spec.get("taskId", "")
    meta = dict(
        taskId=task_id,
        platform="local",
        path="",
        subtitle="",
        sourceUrl="",
        playable=False,
        duration=0,
        options=options,
    )
    if task_id:
        task = tasks.get(task_id)
        if not task or task["format"] == "cover":
            raise ValueError("找不到可分析的音视频或字幕任务。")
        web = task["platform"] == "web"
        title = task["title"]
        if web and title.startswith(("https://", "http://")):
            title = title.split("?", 1)[0].split("#", 1)[0]
        meta.update(
            sourceTitle=title[:500],
            platform=task["platform"],
            sourceUrl="" if web or task["platform"] == "local" else task["url"],
            duration=task.get("duration") or 0,
        )
        if spec.get("subtitle"):
            meta["subtitle"] = str(_source(spec["subtitle"], subtitle=True))
        if task["status"] == "completed":
            attach_task(meta, task)
        elif task["status"] in ("running", "queued", "paused"):
            if meta["subtitle"]:
                raise ValueError("下载完成后可手动附加字幕。")
            meta.update(status="waiting", stage="等待下载完成")
        else:
            raise ValueError("请先完成对应的下载或转换任务。")
    else:
        _attach(meta, spec.get("path"), spec.get("subtitle"))
        meta["sourceTitle"] = Path(meta["path"]).stem
    return meta


def verify(meta, *, playback=False):
    source = _source(meta["path"])
    if _stamp(source) != meta["stamps"][0]:
        raise ValueError("源文件已更改，请重新选择素材。")
    if playback:
        if not meta["playable"] or source.suffix[1:].lower() in TEXT:
            raise ValueError("此笔记没有音视频文件。")
    elif meta["subtitle"] and _stamp(_source(meta["subtitle"], subtitle=True)) != meta["stamps"][1]:
        raise ValueError("附加字幕已更改，请重新选择素材。")
    return str(source)


def same_source(a, b):
    if a["options"] != b["options"]:
        return False
    if a.get("stamps") and b.get("stamps"):
        return a["stamps"] == b["stamps"]
    return bool(a["taskId"] and a["taskId"] == b["taskId"] and a["subtitle"] == b["subtitle"])
