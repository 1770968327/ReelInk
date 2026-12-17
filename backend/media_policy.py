"""Media selection rules shared by preview and download."""

from __future__ import annotations

import math
import re
from urllib.parse import parse_qs, unquote, urlsplit


class MediaError(RuntimeError):
    """A message safe to show in the user interface."""


def number(value) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return n if math.isfinite(n) and n > 0 else 0


def resolution(fmt: dict) -> int:
    """Use the short edge for portrait clips as well as landscape video."""
    width, height = int(number(fmt.get("width"))), int(number(fmt.get("height")))
    return min(width, height) if width and height else height or width


def watermark(fmt: dict) -> str:
    """Absence of a tag is not evidence of a watermark-free picture."""
    keys = ("has_watermark", "is_watermarked", "watermarked", "watermark")
    has = {str(fmt[k]).strip().lower() for k in keys if k in fmt}
    note = " ".join(str(fmt.get(k) or "") for k in ("format_note", "format_id")).lower()
    clean_note = re.compile(r"(?:no|without)[\s_-]*watermark(?:ed)?|watermark[\s_-]*free|unwatermarked|无水印")
    try:
        url = urlsplit(str(fmt.get("url") or ""))
        path = unquote(url.path).lower()
        tags = {
            value.lower()
            for key, values in parse_qs(url.query).items()
            if key.lower() in (*keys, "wm")
            for value in values
        }
    except ValueError:
        path, tags = "", set()
    if (
        (has | tags) & {"1", "true", "yes", "marked", "watermarked"}
        or re.search(r"(?<![a-z])watermark(?:ed)?(?![a-z])|水印", clean_note.sub("", note))
        or re.search(r"/(?:playwm|watermark(?:ed)?)(?:[/._-]|$)", path)
    ):
        return "marked"
    if has & {"0", "false", "no", "unmarked"} or clean_note.search(note):
        return "unmarked"
    return "unknown"


def _eligible(fmt: dict) -> bool:
    return (
        not fmt.get("has_drm")
        and fmt.get("protocol") != "mhtml"
        and not (fmt.get("vcodec") == "none" and fmt.get("acodec") == "none")
        and watermark(fmt) != "marked"
    )


def qualities(info: dict) -> list[int]:
    return sorted(
        {
            resolution(f)
            for f in info.get("formats") or [info]
            if f.get("vcodec") != "none" and resolution(f) and _eligible(f)
        },
        reverse=True,
    )


def select_formats(formats: list[dict], mode: str, cap: int) -> list[dict]:
    """Preserve yt-dlp's ranking within one resolution and watermark group."""
    available = [f for f in formats if _eligible(f)]
    audio = [f for f in available if f.get("vcodec") == "none"]
    videos = [f for f in available if f.get("vcodec") != "none"]
    if not available or (mode == "mp4" and not videos):
        if any(watermark(f) == "marked" for f in formats):
            raise MediaError("只找到标有水印的视频源，已停止下载。")
        if any(f.get("has_drm") for f in formats):
            raise MediaError("视频受 DRM 保护，无法下载。")
        raise MediaError("当前权限下没有可用的视频源。")
    if mode == "mp3":
        if not any(f.get("acodec") != "none" for f in available):
            raise MediaError("视频没有可提取的音轨。")
        return available
    if not videos:
        return available
    # Avoid choosing a silent stream if another format carries the audio.
    combined = [f for f in videos if f.get("acodec") != "none"]
    if combined and not audio:
        videos = combined
    known = [f for f in videos if resolution(f)]
    if cap and known:
        fitting = [f for f in known if resolution(f) <= cap]
        if not fitting:
            smallest = min(map(resolution, known))
            fitting = [f for f in known if resolution(f) == smallest]
        videos = fitting
    clean = [f for f in videos if watermark(f) == "unmarked"]
    videos = clean or videos
    highest = max(map(resolution, videos))
    return audio + [f for f in videos if resolution(f) == highest]


def denied(message: str) -> bool:
    return bool(
        re.search(
            r"private video|protected (?:account|tweet)|only available (?:to|in)|"
            r"sign in|login required|log in to|requires? (?:a )?login|"
            r"members.only|age.restricted|premium.only|paid content|"
            r"geo.restricted|drm.protected|(?:会员|登录|不可见|已删除|隐私|地区限制)",
            message,
            re.IGNORECASE,
        )
    )


def user_error(exc: Exception, platform: str = "") -> MediaError:
    """Never forward logs containing signed URLs, cookies or local paths."""
    if isinstance(exc, MediaError):
        return exc
    message = str(exc).lower()
    if platform == "web":
        from .web_source import INVALID_ADDRESS, PRIVATE_ADDRESS, PROXY_REQUIRED, PROXY_UNSUPPORTED

        for safe in (INVALID_ADDRESS, PRIVATE_ADDRESS, PROXY_REQUIRED, PROXY_UNSUPPORTED):
            if safe.lower() in message:
                return MediaError(safe)
        if "unsupported proxy" in message:
            return MediaError(PROXY_UNSUPPORTED)
        if "unsupported url" in message or "no suitable extractor" in message or "no video" in message:
            return MediaError("网页未提供可识别的公开视频，请尝试视频直链或含标准播放器的页面。")
    if isinstance(exc, PermissionError) or "permission denied" in message:
        return MediaError("保存位置不可写，或文件正在被占用。请更换目录后再试。")
    if "disk full" in message or "no space left" in message or "磁盘空间不足" in message:
        return MediaError("磁盘空间不足，请清理空间或更换保存目录。")
    if "too long" in message or "winerror 206" in message:
        return MediaError("保存路径过长，请选择层级更少的文件夹。")
    if "drm" in message:
        return MediaError("内容受 DRM 保护，无法下载。")
    if "ffmpeg" in message or "ffprobe" in message:
        return MediaError("音视频处理失败，请检查 FFmpeg 和 FFprobe 是否完整。")
    if "postprocessing:" in message or "conversion failed" in message:
        return MediaError("无法封装所选音视频格式，请尝试其他画质。")
    if re.search(r"http (?:error )?5\d\d\b", message):
        return MediaError("平台或网络代理暂时无法提供视频，请稍后重试。")
    if "429" in message or "too many requests" in message or "rate limit" in message:
        return MediaError("平台暂时限制了请求频率，请稍后重试。")
    if "timed out" in message or "timeout" in message or isinstance(exc, TimeoutError):
        return MediaError("连接超时，请确认可以访问该平台后重试。")
    if "certificate" in message or "ssl:" in message:
        return MediaError("无法验证平台的安全证书，请检查系统时间和网络。")
    if any(
        word in message
        for word in (
            "connection",
            "getaddrinfo",
            "resolve host",
            "dns",
            "network is unreachable",
            "proxyerror",
        )
    ):
        return MediaError("无法连接平台，请检查网络和系统代理。")
    if "not available in your" in message or "geo-restricted" in message or "地区" in message:
        return MediaError("视频在当前地区不可用。")
    if any(
        word in message
        for word in (
            "not found",
            "404",
            "deleted",
            "已删除",
            "video is unavailable",
            "video unavailable",
            "tweet is unavailable",
        )
    ):
        return MediaError("未找到视频，请确认链接有效，视频仍可观看。")
    if "private" in message or "protected tweet" in message or "protected account" in message:
        return MediaError("内容设为私密或受保护，当前没有访问权限。")
    if "not a bot" in message or "confirm you" in message or "captcha" in message:
        return MediaError("平台要求完成验证，请先在浏览器中确认该视频可访问。")
    if "fresh cookies" in message and platform == "douyin":
        return MediaError("抖音暂未返回可用视频源，请检查链接，或在设置中选择有效的抖音 Cookie 文件。")
    if "cookie" in message or denied(message) or "401" in message:
        if platform == "web":
            return MediaError("此网站要求登录或额外权限，通用网页仅支持公开视频。")
        return MediaError("平台要求登录或额外权限，请确认有权访问后，在设置中选择有效的 Cookie 文件。")
    if "403" in message or "forbidden" in message or "412" in message:
        return MediaError("平台拒绝了本次请求，请检查视频访问权限，稍后重新解析。")
    if platform == "x" and ("no video" in message or "no suitable extractor" in message):
        return MediaError("未找到 X 帖子中的原生视频，请检查链接和访问权限。")
    if "requested format" in message or "no video formats" in message:
        return MediaError("未找到可用的音视频格式，请重新解析链接。")
    return MediaError("无法处理这条链接，请确认视频可访问并稍后重试。")
