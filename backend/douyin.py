"""Fallback reader for public Douyin mobile share pages.

Read the page's JSON, never execute its JavaScript. Media comes only from the
published playback addresses or Douyin's public playback service for the listed
resource ID.  No browser profiles, signatures, third-party parsers or credentials.
"""

from __future__ import annotations

import json
import re
from http.client import HTTPException
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from .links import _NoRedirect, platform_for, resolve_short
from .media_policy import number, watermark

_MOBILE = (
    "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 (KHTML, like Gecko) Mobile Safari/537.36 VideoDw/1.0"
)
_HEADERS = {"User-Agent": _MOBILE, "Referer": "https://www.douyin.com/"}
_VIDEO_HOSTS = ("douyinvod.com", "douyincdn.com", "douyinvod.net", "bytecdn.cn")
_COVER_HOSTS = ("douyinpic.com", "douyinstatic.com", "byteimg.com", "pstatp.com", "douyincdn.com")
_PAGE_LIMIT = 4 * 1024 * 1024
_DENIED = "这条抖音视频未开放访问或下载。"
_MARKED = "只找到标有水印的抖音视频源，已停止下载。"


def _media_url(url: str, domains: tuple[str, ...]) -> bool:
    """Restrict all external media references, including playback redirects."""
    if not isinstance(url, str) or not url.isascii() or len(url) > 8192:
        return False
    if re.search(r"[\x00-\x20\x7f\\]", url):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and re.fullmatch(r"[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+", parts.netloc) is not None
        and any(parts.netloc.lower().endswith("." + host) or parts.netloc.lower() == host for host in domains)
    )


def _item_from_page(html: str, video_id: str) -> dict | None:
    marker = re.search(r"window\s*\.\s*_ROUTER_DATA\s*=\s*", html)
    if not marker:
        return None
    try:
        router, _ = json.JSONDecoder().raw_decode(html, marker.end())
    except (ValueError, RecursionError):
        return None
    loaders = router.get("loaderData") if isinstance(router, dict) else None
    if not isinstance(loaders, dict):
        return None
    for loader in loaders.values():
        info = loader.get("videoInfoRes") if isinstance(loader, dict) else None
        if not isinstance(info, dict):
            continue
        if info.get("status_code") not in (None, 0, "0"):
            raise ValueError("抖音分享页显示视频不可用，请检查链接和访问权限。")
        items = info.get("item_list")
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict) and str(item.get("aweme_id")) == video_id:
                return item
    return None


def _check_access(item: dict, video: dict) -> None:
    if item.get("images"):
        raise ValueError("这是一条抖音图文作品，请改用视频链接。")
    for flags in (item, video, item.get("status"), item.get("video_control"), item.get("aweme_control")):
        if not isinstance(flags, dict):
            continue
        if flags.get("is_delete") in (True, "true", "1"):
            raise ValueError("这条抖音视频已删除。")
        if any(flags.get(k) in (True, "true", "1") for k in ("is_private", "is_prohibited", "is_paid")):
            raise ValueError(_DENIED)
        if any(flags.get(k) in (False, "false", "0") for k in ("allow_download", "can_download", "can_play")):
            raise ValueError(_DENIED)
        if any(flags.get(k) in (True, "true", "1") for k in ("has_drm", "is_drm")):
            raise ValueError("这条抖音视频受 DRM 保护。")
        if watermark(flags) == "marked":
            raise ValueError(_MARKED)


def _urls(address: dict) -> list[str]:
    urls = address.get("url_list") if isinstance(address, dict) else None
    return urls if isinstance(urls, list) else []


def _playback(opener, resource: str, quality: int, deadline: float) -> tuple[str, int] | None:
    """Check both metadata and CDN response using HEAD only, without saving a file."""
    endpoint = f"https://aweme.snssdk.com/aweme/v1/play/?video_id={resource}&ratio={quality}p&line=0"
    for _ in range(3):
        remaining = deadline - monotonic()
        if remaining <= 0:
            return None
        try:
            request = Request(endpoint, headers=_HEADERS, method="HEAD")
            with opener.open(request, timeout=min(remaining, 5.0)) as response:
                if response.headers.get_content_type() != "video/mp4":
                    return None
                return endpoint, int(number(response.headers.get("Content-Length")))
        except HTTPError as err:
            with err:
                if err.code not in (301, 302, 303, 307, 308):
                    return None
                target = err.headers.get("Location")
                if not _media_url(target, _VIDEO_HOSTS) or watermark({"url": target}) == "marked":
                    return None
                endpoint = target
        except (OSError, HTTPException):
            return None
    return None


def _formats(video: dict, opener, deadline: float) -> list[dict]:
    """Read exposed bitrate/CDN entries, then try the resource playback endpoint."""
    width, height = int(number(video.get("width"))), int(number(video.get("height")))
    found = {}
    marked = False
    bitrates = video.get("bit_rate")
    sources = [video, *(bitrates if isinstance(bitrates, list) else [])]
    for source in sources:
        if not isinstance(source, dict) or source.get("has_drm"):
            continue
        for key in ("play_addr", "play_addr_h264", "play_addr_265", "play_addr_bytevc1"):
            address = source.get(key)
            if not isinstance(address, dict) or address.get("has_drm"):
                continue
            if watermark(address) == "marked" or watermark(source) == "marked":
                marked = True
                continue
            for url in _urls(address):
                if not isinstance(url, str):
                    continue
                if watermark({"url": url}) == "marked":
                    marked = True
                    continue
                if not _media_url(url, _VIDEO_HOSTS):
                    continue
                if url in found:
                    break
                fmt = {
                    "url": url,
                    "ext": "mp4",
                    "format_id": f"douyin-{len(found)}",
                    "width": int(number(address.get("width"))) or width or None,
                    "height": int(number(address.get("height"))) or height or None,
                    "tbr": number(source.get("bit_rate")) / 1000 or None,
                    "filesize": int(number(address.get("data_size"))) or None,
                }
                if watermark(address) == "unmarked" or watermark(source) == "unmarked":
                    fmt["has_watermark"] = False
                found[url] = fmt
                break  # Other addresses for this stream are CDN mirrors.
    if found:
        return list(found.values())

    address = video.get("play_addr")
    resource = address.get("uri") if isinstance(address, dict) else None
    if isinstance(resource, str) and re.fullmatch(r"v[a-zA-Z0-9_-]{10,127}", resource):
        # Public share pages can provide a separate playback ID and a watermarked
        # save link. The latter is never used, nor are its query/signature fields.
        if address.get("has_drm"):
            raise ValueError("视频受 DRM 保护。")
        if watermark(address) == "marked":
            raise ValueError(_MARKED)
        sizes = set()
        for quality in (1080, 720):
            result = _playback(opener, resource, quality, deadline)
            if not result:
                continue
            url, size = result
            if size and size in sizes:
                continue
            sizes.add(size)
            scale = min(1, quality / min(width, height)) if width and height else 1
            found[url] = {
                "url": url,
                "ext": "mp4",
                "format_id": f"douyin-play-{quality}",
                "width": round(width * scale) or None,
                "height": round(height * scale) or None,
                "filesize": size or None,
            }
    if not found and marked:
        raise ValueError(_MARKED)
    return list(found.values())


def resolve_douyin(url: str, *, timeout: float = 10.0) -> dict | None:
    """Return a yt-dlp video result; distinguish missing data from denied access."""
    if platform_for(url) != "douyin":
        raise ValueError("请粘贴抖音视频链接。")
    url = resolve_short(url, timeout=timeout)
    video_id = url.rsplit("/", 1)[1]
    opener = build_opener(_NoRedirect())
    deadline = monotonic() + timeout
    share_url = f"https://www.iesdouyin.com/share/video/{video_id}/"
    request = Request(share_url, headers={"User-Agent": _MOBILE, "Accept": "text/html"})
    try:
        with opener.open(request, timeout=timeout) as response:
            if response.headers.get_content_type() != "text/html":
                return None
            html = response.read(_PAGE_LIMIT).decode("utf-8", "replace")
    except HTTPError as err:
        with err:
            if err.code in (401, 403):
                raise ValueError(_DENIED) from None
            if err.code == 429:
                raise ValueError("抖音暂时限制了请求频率，请稍后再试。") from None
            return None
    except (OSError, HTTPException):
        return None
    item = _item_from_page(html, video_id)
    if not item:
        return None
    video = item.get("video") if isinstance(item.get("video"), dict) else {}
    _check_access(item, video)
    formats = _formats(video, opener, deadline)
    if not formats:
        return None
    author = item.get("author") if isinstance(item.get("author"), dict) else {}
    cover = next(
        (
            address
            for key in ("cover", "origin_cover", "dynamic_cover")
            for address in _urls(video.get(key))
            if _media_url(address, _COVER_HOSTS)
        ),
        None,
    )
    description = str(item.get("desc") or "").strip()
    return {
        "id": video_id,
        "webpage_url": url,
        "original_url": url,
        "extractor": "douyin",
        "extractor_key": "Douyin",
        "title": description[:180] or f"抖音视频 {video_id}",
        "description": description,
        "uploader": str(author.get("nickname") or author.get("unique_id") or ""),
        "timestamp": int(number(item.get("create_time"))) or None,
        "duration": number(video.get("duration") or item.get("duration")) / 1000 or None,
        "thumbnail": cover,
        "formats": formats,
        "http_headers": dict(_HEADERS),
    }
