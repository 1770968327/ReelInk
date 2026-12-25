"""Private, single-operation media worker. Only the Android service starts it."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

WIRE = sys.stdout


def emit(kind, data):
    msg = json.dumps({"type": kind, "data": data}, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    WIRE.write(msg + "\n")
    WIRE.flush()


def diagnostic():
    from yt_dlp.version import __version__

    from backend.engine import _client
    from backend.links import extract_links
    from backend.media_files import tool

    with _client("youtube"):
        pass
    version = {}
    for name in ("ffmpeg", "ffprobe", "qjs"):
        args = ["-e", "print(6*7)"] if name == "qjs" else ["-version"]
        output = (
            subprocess.run(
                [tool(name), *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=True
            )
            .stdout.decode("utf8", "replace")
            .splitlines()[0]
        )
        if name == "qjs" and output.strip() != "42":
            raise ValueError("脚本运行环境未能通过自检。")
        version[name] = "正常" if name == "qjs" else output.split(" version ")[-1].split()[0][:42]
    if len(extract_links("BV1xx411c7mD https://youtu.be/abcdefghijk")) != 2:
        raise ValueError("链接识别自检失败。")
    return {"engine": __version__, "python": sys.version.split()[0], **version}


def run(action, data):
    from backend import service
    from backend.links import extract_links

    if data.get("cookies"):
        data["cookies"] = io.StringIO(data["cookies"])
    if action == "diagnostic":
        return diagnostic()
    if action == "links":
        links = extract_links(data.get("text", ""))
        if not links:
            raise ValueError("没有识别到视频，请粘贴公开链接、分享文案或 BV 号。")
        if len(links) > 30:
            raise ValueError("手机一次最多解析 30 条链接，请分批添加。")
        return links
    if action == "inspect":
        from backend.engine import inspect_url

        results = inspect_url(data["url"], playlist=data.get("playlist") is True, cookies=data.get("cookies"))
        return [{k: v for k, v in item.items() if k != "thumbnail"} for item in results]
    if action == "convert":
        from backend.local import convert_file

        return convert_file(
            {
                "directory": str(Path.cwd()),
                "id": service.identifier(data["id"]),
                "url": data["path"],
                "format": data["format"],
            },
            lambda event: emit("progress", event),
        )
    if action.startswith("ai."):
        from analysis import perform

        return perform(action, data, emit)
    if action == "download":
        from backend.engine import download

        item = data["item"]
        values = service.new_item(
            {
                k: item[k]
                for k in (
                    "url",
                    "title",
                    "author",
                    "index",
                    "duration",
                    "videoId",
                    "watermark",
                    "quality",
                    "format",
                    "subtitles",
                    "cover",
                )
                if k in item and item[k] is not None
            }
        )
        task = service._new_item(
            {
                "directory": str(Path.cwd()),
                "format": "mp4",
                "quality": "best",
                "subtitles": False,
                "cover": False,
                "concurrency": 1,
                "clipboard": False,
            },
            values,
        )
        task["id"] = service.identifier(item["id"])
        if data.get("cookies") and task["platform"] != "web":
            task["cookies"] = data["cookies"]
        return download(task, lambda event: emit("progress", event))
    raise ValueError("当前版本不支持此操作。")


def main():
    try:
        if hasattr(os, "setsid"):
            with contextlib.suppress(OSError):
                os.setsid()
                emit("group", os.getpid())
        req = json.loads(sys.stdin.readline())
        with contextlib.redirect_stdout(sys.stderr):
            result = run(req["action"], req["data"])
        emit("result", result)
    except Exception as exc:
        from backend.service import public_error

        if os.environ.get("REELINK_TEST") == "1":
            import traceback

            if exc.__context__:
                traceback.print_exception(exc.__context__)
            traceback.print_exc()
        emit("error", public_error(exc))


if __name__ == "__main__":
    main()
