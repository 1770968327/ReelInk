"""Save one real cover image or one readable subtitle track for a video."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from yt_dlp.networking import Request
from yt_dlp.networking.exceptions import RequestError
from yt_dlp.utils import dfxp2srt

from .media_files import convert
from .media_policy import MediaError


def _fetch(ydl, item: dict, info: dict) -> bytes:
    data = item.get("data")
    if isinstance(data, str):
        return data.encode("utf-8")
    url = item.get("url", "")
    if not url or urlsplit(url).scheme not in {"http", "https"}:
        raise MediaError("无法访问附加文件。")
    limit = 24 * 1024 * 1024
    headers = item.get("http_headers") or info.get("http_headers") or {}
    # Keep only presentation headers. The request handler sends any cookies
    # from its own jar, scoped to the *destination* host.
    headers = {k: v for k, v in headers.items() if k.lower() in ("referer", "user-agent", "origin")}
    with ydl.urlopen(Request(url, headers=headers)) as response:
        payload = response.read(limit + 1)
        if not 0 < len(payload) <= limit:
            raise MediaError("附加文件大小异常。")
        return payload


def _image_type(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in data:
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in data:
        return "png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if data[4:12] in (b"ftypavif", b"ftypavis"):
        return "avif"
    return ""


def cover(ydl, info: dict, base: Path) -> Path:
    seen = set()
    failed = False
    for item in reversed([{"url": info.get("thumbnail")}, *(info.get("thumbnails") or [])]):
        url = item.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        try:
            payload = _fetch(ydl, item, info)
            ext = _image_type(payload)
            if ext:
                output = base.with_suffix(".cover." + ext)
                output.write_bytes(payload)
                return output
        except (RequestError, MediaError, ValueError):
            failed = True
        if len(seen) >= 6:
            break
    if failed:
        raise MediaError("暂时无法获取封面，请稍后重试。")
    raise MediaError("当前视频没有可下载的封面。")


def _tracks(info: dict, prefer_original: bool = False):
    """Prefer authored subtitles before auto-captions; danmaku is not a track."""
    original = str(info.get("language") or "").lower().replace("_", "-")

    def order(lang: str) -> tuple[int, str]:
        code = lang.lower().replace("_", "-").removeprefix("ai-")
        if prefer_original and (code.endswith("-orig") or (original and code == original)):
            return -1, code
        if code.startswith(("zh-cn", "zh-hans", "zh-sg")):
            return 0, code
        if code.startswith(("zh", "cmn", "yue")):
            return 1, code
        if code.startswith("en"):
            return 2, code
        return 3 if code.endswith("-orig") else 4, code

    extensions = ("srt", "vtt", "ttml", "dfxp", "tt", "ass", "ssa")
    for group in ("subtitles", "automatic_captions"):
        tracks = info.get(group) or {}
        for language in sorted(tracks, key=order):
            if language in ("danmaku", "live_chat", "comments"):
                continue
            for extension in extensions:
                for entry in tracks[language] or []:
                    if entry.get("ext") == extension:
                        yield entry


def subtitles(ydl, info: dict, base: Path, *, prefer_original: bool = False) -> Path:
    output = base.with_suffix(".sub.srt")
    attempts = 0
    for track in _tracks(info, prefer_original):
        attempts += 1
        if attempts > 4:
            break
        extension = track["ext"]
        try:
            data = _fetch(ydl, track, info)
            if extension in ("ttml", "dfxp", "tt"):
                output.write_text(dfxp2srt(data), encoding="utf-8")
            elif extension == "srt":
                output.write_bytes(data)
            else:
                source = base.with_suffix(".sub." + extension)
                source.write_bytes(data)
                convert(source, output)
            if re.search(rb"\d+:\d\d:\d\d[,.]\d+\s*-->", output.read_bytes()):
                return output
        except (RequestError, MediaError, ValueError, SyntaxError):
            continue
    if attempts:
        raise MediaError("字幕获取或转换失败，请稍后重试。")
    raise MediaError("未找到可用字幕，部分字幕需要账号权限。")
