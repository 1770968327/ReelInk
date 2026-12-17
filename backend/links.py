"""Recognize supported video links, without sending clipboard text to a website.

Known platforms retain only IDs, part numbers and playlist IDs. Other sites
require an explicit HTTP(S) scheme and keep their query for signed media URLs.
"""

from __future__ import annotations

import re
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .web_source import normalize_web_url

_HOSTS = {
    "youtube": {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
        "www.youtu.be",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com",
    },
    "x": {prefix + name for name in ("twitter.com", "x.com") for prefix in ("", "www.", "m.", "mobile.")}
    | {"t.co"},
    "bilibili": {"bilibili.com", "www.bilibili.com", "m.bilibili.com", "player.bilibili.com", "b23.tv"},
    "douyin": {
        "douyin.com",
        "www.douyin.com",
        "m.douyin.com",
        "iesdouyin.com",
        "www.iesdouyin.com",
        "v.douyin.com",
    },
}
_PLATFORM = {host: site for site, hosts in _HOSTS.items() for host in hosts}
_SHORT = {"t.co", "b23.tv", "v.douyin.com"}
_BAD_LINK = "请粘贴视频分享链接或完整的公开网页地址。"
_BILI_ID = r"(?:BV[a-zA-Z0-9]{10}|av[1-9][0-9]{0,19})"
_YT_VIDEO = r"[a-zA-Z0-9_-]{11}"
_YT_LIST = r"[a-zA-Z0-9_-]{2,180}"
_DOUYIN_ID = r"[1-9][0-9]{0,19}"

# Match complete URL tokens before looking for bare BV/av IDs. In particular, a
# link to another site containing a supported link in its query stays one token.
_DOMAIN = "|".join(re.escape(h) for h in sorted(_PLATFORM, key=len, reverse=True))
_PLATFORM_HOST = re.compile(rf"(?:^|\.)(?:{_DOMAIN})(?:\.|$)")
_KNOWN_PREFIX = re.compile(rf"^(?:https?:)?(?://)?(?:{_DOMAIN})/", re.IGNORECASE | re.ASCII)
_TOKENS = re.compile(
    r"(?<![a-z0-9_./@%+-])"
    rf"(?:(?:(?:[a-z][a-z0-9+.-]*:)?//|(?:{_DOMAIN})/)"
    # Preserve punctuation inside signed URLs, but break between adjacent
    # links even when a comma or semicolon has no following whitespace.
    r"""(?:[^\s<>"'‘’“”【】（）《》，。、；：！？,;|{}\u200b-\u200f\u3000\U0001f000-\U0001faff]"""
    rf"|[,;](?!(?:https?:)?//|(?:{_DOMAIN})/|{_BILI_ID}))+"
    rf"|{_BILI_ID}(?:\?p=[0-9]+)?(?![a-z0-9_]))",
    re.IGNORECASE | re.ASCII,
)


def _bili(video_id: str, page: str = "") -> str:
    if not re.fullmatch(_BILI_ID, video_id, re.IGNORECASE | re.ASCII):
        raise ValueError("哔哩哔哩视频链接缺少有效的 BV 号或 av 号。")
    if page and not (re.fullmatch(r"[0-9]{1,6}", page) and int(page) > 0):
        raise ValueError("哔哩哔哩分 P 编号应为正整数。")
    prefix = "BV" if video_id[0].lower() == "b" else "av"
    return f"https://www.bilibili.com/video/{prefix}{video_id[2:]}" + (f"?p={int(page)}" if page else "")


def _youtube(host: str, path: str, params: dict[str, str]) -> str:
    playlist = params.get("list", "")
    if playlist and not re.fullmatch(_YT_LIST, playlist):
        raise ValueError("YouTube 播放列表编号无效。")
    if host.endswith("youtu.be"):
        video_id = path.lstrip("/")
    elif path == "/playlist" or path == "/embed/videoseries":
        if not playlist:
            raise ValueError("YouTube 链接中没有播放列表编号。")
        return f"https://www.youtube.com/playlist?list={playlist}"
    elif path in ("", "/watch", "/watch_popup"):
        video_id = params.get("v", "")
    elif match := re.fullmatch(r"/(?:shorts|embed|live|v)/([^/]+)", path):
        video_id = match[1]
    else:
        raise ValueError("请使用 YouTube 视频、Shorts 或播放列表的分享链接。")
    if not re.fullmatch(_YT_VIDEO, video_id):
        raise ValueError("YouTube 视频编号无效，请复制完整的视频链接。")
    return f"https://www.youtube.com/watch?v={video_id}" + (f"&list={playlist}" if playlist else "")


def normalize_url(url: str) -> str:
    """Return a canonical URL without DNS, network or short-link lookups."""
    if not isinstance(url, str) or len(url) > 8192:
        raise ValueError(_BAD_LINK)
    url = url.strip().replace("&amp;", "&")
    if not url or re.search(r"[\s\x00-\x1f\x7f\\]", url):
        raise ValueError(_BAD_LINK)
    if bare := re.fullmatch(rf"({_BILI_ID})(?:\?p=([0-9]+))?", url, re.IGNORECASE | re.ASCII):
        return _bili(bare[1], bare[2] or "")
    explicit = url.lower().startswith(("http://", "https://"))
    if url.startswith("//"):
        url = "https:" + url
    elif "://" not in url:
        url = "https://" + url
    try:
        parts = urlsplit(url)
        host = parts.netloc.lower()
        platform = _PLATFORM.get(host)
        if parts.scheme not in ("http", "https") or (not explicit and not platform):
            raise ValueError
        if platform:
            params = {k: v[0] for k, v in parse_qs(parts.query, max_num_fields=160).items()}
    except ValueError:
        raise ValueError(_BAD_LINK) from None
    if not platform:
        public = normalize_web_url(url)
        # A typo, lookalike domain or nonstandard port must not silently
        # change a platform-specific request into a generic extraction.
        if _PLATFORM_HOST.search(urlsplit(public).hostname or ""):
            raise ValueError(_BAD_LINK)
        return public
    path = parts.path.rstrip("/")
    if host == "b23.tv" and re.fullmatch(_BILI_ID, path[1:], re.IGNORECASE | re.ASCII):
        return _bili(path[1:], params.get("p", ""))
    if host in _SHORT:
        if not re.fullmatch(r"/[a-zA-Z0-9_-]{1,96}", path):
            raise ValueError("短链接格式不正确，请复制完整分享链接。")
        return f"https://{host}{path}" + ("/" if host == "v.douyin.com" else "")
    if platform == "youtube":
        return _youtube(host, path, params)
    if platform == "bilibili":
        if match := re.fullmatch(r"/video/([^/]+)", path):
            return _bili(match[1], params.get("p", ""))
        if path.startswith("/festival/") or (host == "player.bilibili.com" and path == "/player.html"):
            return _bili(
                params.get("bvid") or "av" + params.get("aid", ""), params.get("p") or params.get("page", "")
            )
        raise ValueError("请使用哔哩哔哩视频链接、BV 号或 av 号。")
    if platform == "x":
        match = re.fullmatch(
            r"/(?:(?:i/web|[a-zA-Z0-9_]+)/status|statuses|i/videos(?:/tweet)?)/"
            r"([1-9][0-9]{0,19})(?:/(?:video|photo)/([1-9][0-9]?))?",
            path,
        )
        if not match:
            raise ValueError("请粘贴包含视频的 X 帖子链接。")
        return f"https://x.com/i/status/{match[1]}" + (f"/video/{match[2]}" if match[2] else "")
    if match := re.fullmatch(rf"/(?:share/)?video/({_DOUYIN_ID})", path):
        video_id = match[1]
    else:
        video_id = params.get("modal_id", "")
        if not re.fullmatch(_DOUYIN_ID, video_id):
            raise ValueError("请复制抖音视频的分享链接，暂不支持图文和用户主页。")
    return f"https://www.douyin.com/video/{video_id}"


def platform_for(url: str) -> str:
    """Validate first, including for callers that did not use extract_links()."""
    return _PLATFORM.get(urlsplit(normalize_url(url)).netloc, "web")


def extract_links(text: str) -> list[str]:
    """Find and deduplicate videos in mixed share text. No network I/O."""
    if not isinstance(text, str):
        raise ValueError(_BAD_LINK)
    if len(text) > 1_000_000:
        raise ValueError("粘贴的文本过长，请分批添加。")
    urls: dict[str, None] = {}
    for token in _TOKENS.finditer(text.replace("&amp;", "&")):
        value = token[0].rstrip(".!?:…,;")
        for left, right in (("(", ")"), ("[", "]")):
            if value.endswith(right) and (extra := value.count(right) - value.count(left)) > 0:
                value = value[: max(len(value.rstrip(right)), len(value) - extra)]
        # Share text often continues without a space. Retain CJK in a Douyin
        # search path when it precedes the modal_id, but not in an ID.
        if not value.isascii() and "modal_id=" not in value and _KNOWN_PREFIX.match(value):
            value = re.split(r"[^\x00-\x7f]", value, maxsplit=1)[0]
        try:
            url = normalize_url(value)
        except ValueError:
            continue
        urls[url] = None
    return list(urls)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def resolve_short(url: str, *, timeout: float = 10.0) -> str:
    """Only request known shortener hosts and check every redirect before use."""
    url = normalize_url(url)
    site = platform_for(url)
    seen = set()
    while urlsplit(url).netloc in _SHORT:
        if url in seen or len(seen) >= 4:
            raise ValueError("短链接重定向异常，请使用视频完整地址。")
        seen.add(url)
        request = Request(url, headers={"Accept": "text/html", "User-Agent": "VideoDw/1.0"})
        try:
            with build_opener(_NoRedirect()).open(request, timeout=timeout):
                raise ValueError("短链接未指向视频，请复制浏览器中的完整视频地址。")
        except HTTPError as err:
            with err:
                location = err.headers.get("Location")
                if err.code not in (301, 302, 303, 307, 308) or not location:
                    raise ValueError("短链接无法访问，请复制完整视频地址。") from None
        except (OSError, HTTPException):
            raise ValueError("无法连接短链接服务，请检查网络或使用完整视频地址。") from None
        url = normalize_url(urljoin(url, location))
        if platform_for(url) != site:
            raise ValueError("短链接跳转到了其他网站，请粘贴原平台的视频地址。")
    return url
