"""Validate the media adapter inputs and build immutable task descriptions."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

from .links import normalize_url, platform_for
from .media_files import clear_partial

SETTINGS = {"format", "quality", "subtitles", "cover", "directory", "concurrency", "clipboard"}
FORMATS = {"mp4", "mp3", "cover", "srt"}
MEDIA = {".mp4", ".mp3", ".srt", ".png", ".jpg", ".jpeg", ".webp", ".avif", ".gif"}
ID = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")


def public_error(exc: Exception) -> str:
    if isinstance(exc, PermissionError):
        return "没有读写权限，请检查文件是否被占用，或更换保存目录。"
    if isinstance(exc, FileNotFoundError):
        return "文件已移动或组件缺失，请检查文件路径。"
    if isinstance(exc, OSError) and exc.errno == 28:
        return "磁盘空间不足，请更换保存位置。"
    if type(exc).__name__ == "MediaError" or type(exc) is ValueError:
        return str(exc)[:400]
    return "处理失败，请检查链接、网络或保存位置后重试。"


def path_string(path: object) -> str:
    # The Windows dialog and drag-and-drop API can return verbatim drive paths.
    # Strip only the extended drive prefix, never a UNC or device namespace.
    if isinstance(path, str) and re.match(r"^\\\\\?\\[A-Za-z]:\\", path):
        path = path[4:]
    if (
        not isinstance(path, str)
        or not path
        or len(path) > 2048
        or "\0" in path
        or not Path(path).is_absolute()
        or path.startswith(("\\\\", "//"))
    ):
        raise ValueError("请选择本机上的有效路径。")
    return os.path.normpath(path)


def cookie_path(path) -> str | None:
    if not path:
        return None
    path = Path(path_string(path))
    if not path.is_file() or path.suffix.lower() not in (".txt", ".cookies"):
        raise ValueError("请选择本机 Netscape 格式的 Cookie 文件。")
    with path.open("rb") as stream:
        header = stream.readline(96).removeprefix(b"\xef\xbb\xbf")
    if path.stat().st_size > 16 * 1024 * 1024 or not header.startswith(
        (b"# Netscape HTTP Cookie File", b"# HTTP Cookie File")
    ):
        raise ValueError("请选择不超过 16 MB 的 Netscape 格式 Cookie 文件。")
    return str(path)


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("任务编号无效，请刷新列表。")
    return value


def new_item(raw):
    if not isinstance(raw, dict):
        raise ValueError("任务数据无效，请重新解析。")
    fields = {k: raw[k] for k in ("index", "format", "quality", "cover", "subtitles") if k in raw}
    if raw.get("platform") == "local":
        from .local import local_source

        src = local_source(path_string(raw.get("url")))
        mode = fields.get("format")
        if mode not in FORMATS:
            raise ValueError("请选择导出格式。")
        fields.update(
            platform="local",
            url=str(src),
            title=src.stem,
            author=src.suffix[1:].upper(),
            cover=False,
            subtitles=False,
            quality="best",
        )
    else:
        url = normalize_url(raw.get("url"))
        site = platform_for(url)
        if site == "youtube" and "/playlist?" in url:
            raise ValueError("请先展开播放列表，选择要下载的视频。")
        fields.update(url=url, platform=site)
        for key, limit in (("title", 500), ("author", 200), ("videoId", 120), ("thumbnail", 8192)):
            if key == "thumbnail" and site == "web":
                continue
            value = raw.get(key)
            if isinstance(value, str) and (key != "thumbnail" or value.startswith(("https://", "http://"))):
                fields[key] = value[:limit]
        fields["watermark"] = "unmarked" if raw.get("watermark") == "unmarked" else "unknown"
    if fields.get("format") == "srt" and raw.get("translation") is not None:
        from .translator import options

        fields["translation"] = options(raw["translation"])
    if type(raw.get("duration")) in (int, float):
        fields["duration"] = max(0, raw["duration"])
    if "directory" in raw:
        fields["directory"] = path_string(raw["directory"])
    return fields


def visible(task: dict):
    return {k: v for k, v in task.items() if k != "cookies"}


def exported_file(item: dict | None) -> Path:
    if not item or item["status"] != "completed":
        raise ValueError("此任务尚未导出文件。")
    file = Path(item["path"])
    if not file.is_file():
        raise ValueError("找不到已下载的文件，可能已移动或删除。")
    if (
        file.is_symlink()
        or file.suffix.lower() not in MEDIA
        or file.resolve().parent != Path(item["directory"]).resolve()
    ):
        raise ValueError("文件位置已改变，请从保存目录打开。")
    return file


def open_task(folder: Path, item: dict | None, mode: str):
    if os.name != "nt":
        raise ValueError("请在 Windows 桌面端打开文件。")
    if mode == "directory":
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(str(folder))
        return
    file = exported_file(item)
    if mode == "reveal":
        subprocess.Popen(
            [str(Path(os.environ["SystemRoot"]) / "explorer.exe"), "/select,", str(file)],
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    elif mode == "file":
        try:
            os.startfile(str(file))
        except OSError:
            raise ValueError("没有关联的播放器，请从文件夹打开。") from None
    else:
        raise ValueError("文件操作无效。")


def _validated(values: dict) -> dict:
    directory = values.get("directory")
    if not isinstance(directory, str) or not Path(directory).is_absolute() or "\0" in directory:
        raise ValueError("请选择有效的保存目录。")
    directory = os.path.normpath(directory)
    if Path(directory).is_file():
        raise ValueError("请选择文件夹作为保存目录。")
    concurrency = values.get("concurrency", 2)
    if type(concurrency) is not int or not 1 <= concurrency <= 4:
        raise ValueError("同时下载的任务数必须在 1 到 4 之间。")
    if values.get("format") not in ("mp4", "mp3", "srt", "cover"):
        raise ValueError("请重新选择下载格式。")
    quality = str(values.get("quality"))
    if quality != "best" and not (
        quality.isascii() and quality.isdecimal() and len(quality) <= 4 and 1 <= int(quality) <= 8192
    ):
        raise ValueError("请重新选择画质。")
    if any(type(values.get(key, False)) is not bool for key in ("subtitles", "cover", "clipboard")):
        raise ValueError("请检查下载选项。")
    return {**values, "directory": directory, "quality": quality}


def _status(item: dict, state: str, **updates) -> dict:
    return {
        **item,
        "status": state,
        "speed": 0,
        "eta": None,
        "stage": "",
        "error": "",
        "updatedAt": time.time(),
        **updates,
    }


def _new_item(settings: dict, values: dict) -> dict:
    if not isinstance(values, dict) or not isinstance(values.get("url"), str) or not values["url"].strip():
        raise ValueError("缺少视频链接。")
    index = values.get("index")
    if index is not None and (type(index) is not int or index < 1):
        raise ValueError("视频序号必须从 1 开始。")
    item = _validated({**settings, **values})
    item.pop("concurrency", None)
    item.pop("clipboard", None)
    item.update(
        url=item["url"].strip(),
        title=item.get("title") or item["url"].strip(),
        author=item.get("author") or "",
        thumbnail=item.get("thumbnail") or "",
        platform=item.get("platform") or "",
        duration=item.get("duration"),
        index=index,
        id=uuid.uuid4().hex,
        createdAt=time.time(),
        progress=0,
        downloaded=0,
        total=0,
        path="",
        actualQuality=None,
        extras=[],
        warning="",
    )
    return _status(item, "queued")


def _forget(item: dict) -> None:
    # Only the engine knows which partial files it owns. Its cleanup helper
    # checks the task marker and never removes exported media.
    try:
        if (Path(item["directory"]) / ".videodw" / item["id"]).is_dir():
            clear_partial(item)
    except Exception:
        logging.exception("Could not remove the partial files for %s", item["id"])
