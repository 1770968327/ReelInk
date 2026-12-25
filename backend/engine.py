"""Synchronous VideoDw engine, one download per isolated worker process."""

from __future__ import annotations

import io
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

os.environ.setdefault("YTDLP_NO_PLUGINS", "1")

from yt_dlp import YoutubeDL
from yt_dlp.networking.exceptions import RequestError
from yt_dlp.utils import DownloadError

from . import media_assets, translator
from .douyin import resolve_douyin
from .links import normalize_url, platform_for, resolve_short
from .media_files import (
    clear_partial,
    convert,
    discard_invalid,
    output_name,
    prefix,
    publish,
    tool,
    validate,
    workspace,
)
from .media_policy import (
    MediaError,
    denied,
    number,
    qualities,
    resolution,
    select_formats,
    user_error,
    watermark,
)

_LIMIT = 200
_EXTRACTORS = {
    "youtube": ["youtube", "youtube:tab", "youtube:playlist", "YoutubeYtBe"],
    "bilibili": ["BiliBili"],
    "x": ["twitter", "twitter:card", "twitter:amplify", "twitter:broadcast"],
    "douyin": ["Douyin"],
    "web": ["default"],
}
_COOKIE_DOMAINS = {
    "youtube": ("youtube.com", "googlevideo.com"),
    "bilibili": ("bilibili.com",),
    "x": ("x.com", "twitter.com"),
    "douyin": ("douyin.com", "iesdouyin.com"),
}


class _Quiet:
    """Signed URLs and request headers must never reach stdout or the UI."""

    preview_only = False

    def debug(self, message):
        pass

    def warning(self, message):
        if "only the preview will be extracted" in str(message).lower():
            self.preview_only = True

    error = info = debug


def _cookies(path: str | io.StringIO, platform: str) -> io.StringIO:
    """Give yt-dlp a disposable, in-memory Netscape file scoped to this site."""
    try:
        if isinstance(path, io.StringIO):
            lines = path.getvalue().removeprefix("\ufeff").splitlines()
        else:
            src = Path(path)
            if not src.is_file() or src.stat().st_size > 16 * 1024 * 1024:
                raise OSError
            lines = src.read_text("utf-8-sig").splitlines()
    except (ValueError, OSError):
        raise MediaError("Cookie 文件无法读取，请重新选择本机的 Netscape 格式文件。") from None
    if not lines or not re.match(r"^# (?:Netscape )?HTTP Cookie File", lines[0]):
        raise MediaError("Cookie 格式不正确，请选择 Netscape 格式的 TXT 文件。")
    matching = ["# Netscape HTTP Cookie File\n"]
    for line in lines[1:]:
        fields = line.removeprefix("#HttpOnly_").split("\t")
        if len(fields) != 7 or not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]+)?)?", fields[4]):
            continue
        domain = fields[0].lower().lstrip(".")
        if any(domain == root or domain.endswith("." + root) for root in _COOKIE_DOMAINS[platform]):
            matching.append(line + "\n")
    return io.StringIO("".join(matching))


def _client(
    platform: str,
    *,
    cookies: str | None = None,
    expand: bool = False,
    index: int | None = None,
    mode: str = "mp4",
    cap: int = 0,
    subtitles: bool = False,
    tracker=None,
) -> YoutubeDL:
    options = {
        "logger": _Quiet(),
        "quiet": True,
        "noprogress": True,
        "no_warnings": True,
        "color": "never",
        "cachedir": False,
        "allowed_extractors": _EXTRACTORS[platform],
        "socket_timeout": 16,
        "retries": 3,
        "extractor_retries": 2,
        "fragment_retries": 4,
        "skip_unavailable_fragments": False,
        "continuedl": True,
        "windowsfilenames": True,
        "overwrites": False,
        "ignoreerrors": False,
        "noplaylist": not expand,
        "extract_flat": "in_playlist" if expand else False,
        # Never walk a whole list when processing a single queue item.
        "playlist_items": str(index)
        if index
        else f"1:{_LIMIT + 1}"
        if expand
        else "1:8"
        if platform in {"x", "web"}
        else "1",
        "merge_output_format": "mp4",
        "format_sort": ["res", "vcodec:h264", "acodec:aac", "fps", "br", "proto"],
        "writesubtitles": subtitles,
        "writeautomaticsub": subtitles,
        "subtitlesformat": "srt/vtt/ttml/best",
    }
    if platform == "web":
        from .web_client import PublicYDL, public_formats
    elif os.environ.get("REELINK_ANDROID_BIN") and (js := tool("qjs", required=False)):
        options["js_runtimes"] = {"quickjs": {"path": js}}
    elif deno := tool("deno", required=False):
        options["js_runtimes"] = {"deno": {"path": deno}}
    elif node := tool("node", required=False):
        options["js_runtimes"] = {"node": {"path": node}}
    if ffmpeg := tool("ffmpeg", required=False):
        options["ffmpeg_location"] = str(Path(ffmpeg).parent)
    if cookies and platform != "web":
        options["cookiefile"] = _cookies(cookies, platform)
    if tracker:
        options["progress_hooks"] = [tracker.hook]
        options["postprocessor_hooks"] = [tracker.postprocess]
    ydl = PublicYDL(options) if platform == "web" else YoutubeDL(options)
    if platform == "bilibili" and expand:
        from .media_bilibili import BiliPreviewIE

        ydl.add_info_extractor(BiliPreviewIE())
    selector = ydl.build_format_selector("ba/ba*" if mode == "mp3" else "bv*+ba/b/bv/ba")

    def choose(ctx):
        source = public_formats(ctx["formats"]) if platform == "web" else ctx["formats"]
        formats = select_formats(source, mode, cap)
        if platform == "x" and mode == "mp4":
            # X often omits the codec tags on its full MP4. Without this
            # preference yt-dlp picks the segmented, lower-bitrate stream.
            direct = [
                f
                for f in formats
                if (
                    f.get("ext") == "mp4"
                    and f.get("protocol") == "https"
                    and "none" not in (f.get("vcodec"), f.get("acodec"))
                )
            ]
            formats = direct or formats
        selected = selector(
            {
                **ctx,
                "formats": formats,
                "has_merged_format": any("none" not in (f.get("vcodec"), f.get("acodec")) for f in formats),
                "incomplete_formats": any(
                    all(f.get(k) == "none" for f in formats) for k in ("vcodec", "acodec")
                ),
            }
        )
        if platform == "web":
            return (ydl.check_selection(fmt) for fmt in selected)
        return selected

    ydl.format_selector = choose
    return ydl


def _extract(ydl, url: str, platform: str) -> dict:
    try:
        info = ydl.extract_info(url, download=False)
    except (DownloadError, MediaError) as exc:
        if platform != "douyin" or denied(str(exc)) or "DRM" in str(exc):
            raise
        # Some public links cannot be resolved by the main Douyin extractor.
        # The fallback reads only the public share page, with no cookies.
        try:
            alternative = resolve_douyin(url)
        except ValueError as error:
            raise MediaError(str(error)) from None
        if not alternative:
            raise
        info = ydl.process_ie_result(alternative, download=False)
    if not info:
        raise MediaError("未找到可用的视频，请检查链接。")
    if ydl.params["logger"].preview_only:
        raise MediaError("当前账号只能试看，未下载不完整的视频。")
    return info


def _address(url: str) -> tuple[str, str]:
    try:
        clean = resolve_short(url)
        return clean, platform_for(clean)
    except ValueError as exc:
        raise MediaError(str(exc)) from None


def _check(info: dict) -> None:
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise MediaError("暂不支持直播或尚未开始的首播，请在回放发布后重试。")
    if info.get("has_drm"):
        raise MediaError("视频受 DRM 保护，无法下载。")
    if watermark(info) == "marked" and not any(
        watermark(f) == "unmarked" for f in info.get("requested_formats") or []
    ):
        raise MediaError("只找到标有水印的视频源，已停止下载。")
    if info.get("availability") in {
        "private",
        "needs_auth",
        "premium_only",
        "subscriber_only",
    } and not info.get("formats"):
        raise MediaError("当前账号无权访问该视频。")


def _text(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _label(value, limit: int, platform: str) -> str:
    text = _text(value, limit)
    if platform == "web":
        # Some generic extractors fall back to a URL as a title/ID.
        text = re.sub(r"(?i)(https?://[^\s?#]+)[?#]\S*", r"\1", text)
        text = re.sub(r"\?\S*=\S*", "", text)
    return text


def _metadata(info: dict, url: str, platform: str) -> dict:
    _check(info)
    if platform == "web":
        if info.get("availability") in {"private", "needs_auth", "premium_only", "subscriber_only"}:
            raise MediaError("此网站要求登录或额外权限，通用网页仅支持公开视频。")
        if info.get("formats"):
            from .web_client import public_formats

            info = {**info, "formats": public_formats(info["formats"])}
    image = info.get("thumbnail") or next(
        (item.get("url") for item in reversed(info.get("thumbnails") or []) if item.get("url")),
        "",
    )
    if platform == "bilibili" and image.startswith("http://"):
        image = "https://" + image[7:]
    elif image.startswith("//"):
        image = "https:" + image
    # Untrusted posters must not bypass the request guard via the WebView.
    # Saving a requested cover uses the guarded client inside this worker.
    if platform == "web" or not image.startswith(("https://", "http://")) or len(image) > 8192:
        image = ""
    selected = next((f for f in info.get("requested_formats") or [] if f.get("vcodec") != "none"), info)
    return {
        "url": url,
        "platform": platform,
        "videoId": _label(info.get("id"), 120, platform),
        "title": _label(info.get("title") or info.get("id") or url, 500, platform),
        "author": _label(info.get("uploader") or info.get("channel") or info.get("creator"), 200, platform),
        "duration": number(info.get("duration")),
        "thumbnail": image,
        "qualities": qualities(info),
        "watermark": "unmarked" if watermark(selected) == "unmarked" else "unknown",
    }


def _entries(info: dict, url: str, platform: str) -> list[dict]:
    if "entries" not in info:
        return [_metadata(info, url, platform)]
    entries = list(info.get("entries") or [])
    results = []
    for index, entry in enumerate(entries[:_LIMIT], start=1):
        if not entry:
            continue
        try:
            address = url
            if platform not in {"x", "web"}:
                address = normalize_url(entry.get("webpage_url") or entry.get("url", ""))
                if platform_for(address) != platform or urlsplit(address).path == "/playlist":
                    continue
                if platform == "youtube":
                    address = address.split("&list=")[0]
            row = _metadata(entry, address, platform)
        except (ValueError, MediaError):
            continue  # Exclude unavailable playlist entries and off-site links.
        if not entry.get("title"):
            row["title"] = _label(f"{info.get('title') or '视频'} · P{index}", 500, platform)
        if not row["author"]:
            row["author"] = _label(info.get("uploader") or info.get("channel"), 200, platform)
        if platform in {"x", "web"}:
            row["index"] = entry.get("playlist_index") or index
        if len(entries) > _LIMIT:
            row["truncated"] = True
        results.append(row)
    if not results:
        raise MediaError("列表中没有可下载的视频，请检查访问权限。")
    return results


def inspect_url(url: str, *, playlist: bool = False, cookies: str | None = None) -> list[dict]:
    """Return UI metadata and the input address, never resolved CDN URLs."""
    url, platform = _address(url)
    if platform == "youtube":
        from .demand import require

        require("deno")
    expand = platform in ("youtube", "bilibili") and (playlist or urlsplit(url).path == "/playlist")
    if expand and platform == "bilibili":
        # b23.tv may add ?p=1 on redirect. An explicit "all parts" choice
        # takes precedence over that otherwise-valid single-part selector.
        url = url.split("?", 1)[0]
    try:
        with _client(platform, cookies=cookies, expand=expand) as ydl:
            return _entries(_extract(ydl, url, platform), url, platform)
    except Exception as exc:
        raise user_error(exc, platform) from None


class _Progress:
    """Combine separate video and audio transfers without resetting progress."""

    def __init__(self, emit: Callable[[dict], None]):
        self.emit = emit
        self.bytes = {}
        self.sizes = {}
        self.percent = 0.0
        self.last_emit = 0.0

    def prepare(self, info: dict) -> None:
        for fmt in info.get("requested_formats") or [info]:
            key = fmt.get("format_id")
            self.sizes[key] = int(number(fmt.get("filesize") or fmt.get("filesize_approx")))
            self.bytes[key] = 0

    def send(self, stage: str, percent: float, speed: float = 0, eta=None, **extra) -> None:
        self.last_emit = time.monotonic()
        self.percent = max(self.percent, percent)
        downloaded = sum(self.bytes.values())
        total = max(downloaded, sum(self.sizes.values())) if all(self.sizes.values()) else 0
        self.emit(
            {
                "stage": stage,
                "progress": round(self.percent, 2),
                "speed": speed,
                "eta": eta,
                "downloaded": downloaded,
                "total": total,
                **extra,
            }
        )

    def hook(self, event: dict) -> None:
        if event["status"] not in ("downloading", "finished"):
            return
        key = event.get("info_dict", {}).get("format_id")
        if key not in self.sizes and len(self.sizes) == 1:
            key = next(iter(self.sizes))
        self.bytes[key] = int(number(event.get("downloaded_bytes")))
        reported = int(number(event.get("total_bytes") or event.get("total_bytes_estimate")))
        self.sizes[key] = reported or self.sizes.get(key, 0)
        finished = event["status"] == "finished"
        if finished:
            self.sizes[key] = self.bytes[key] or self.sizes[key] or 1
            self.bytes[key] = self.sizes[key]
        elif time.monotonic() - self.last_emit < 0.15:
            return
        speed = number(event.get("speed"))
        eta = event.get("eta")
        if all(self.sizes.values()):
            size = sum(self.sizes.values())
            downloaded = sum(self.bytes.values())
            ratio = downloaded / size
            if speed:
                eta = max(0, round((size - downloaded) / speed))
        else:
            ratio = sum(min(1, self.bytes[k] / size) for k, size in self.sizes.items() if size) / len(
                self.sizes
            )
        self.send("正在下载", 1 + 93 * min(1, ratio), speed, int(number(eta)) if eta is not None else None)

    def postprocess(self, event: dict) -> None:
        if event.get("status") == "started" and event.get("postprocessor") == "Merger":
            self.send("合并音视频", 95)


def _single(data: dict, task: dict) -> dict:
    if "entries" in data:
        entries = list(data.get("entries") or [])
        if len(entries) != 1 or not entries[0]:
            raise MediaError("链接包含多个视频，请重新解析后选择具体条目。")
        data = entries[0]
    _check(data)
    if (
        task.get("index")
        and task.get("videoId")
        and task["videoId"] != _label(data.get("id"), 120, task.get("platform", ""))
    ):
        raise MediaError("原帖的视频顺序有变，请重新解析并选择视频。")
    return data


def _platform_media(ydl, info: dict, base: Path, mode: str, tracker: _Progress) -> Path:
    ydl.params["outtmpl"]["default"] = base.name + ".%(ext)s"
    ydl.params["paths"] = {"home": str(base.parent), "temp": str(base.parent)}
    # Fetch requested sidecars separately. Broken subtitles should not turn a
    # good video download into a failed job.
    ydl.params.update(writesubtitles=False, writeautomaticsub=False)
    selected = {**info, "requested_subtitles": None}
    ydl.process_info(selected)
    if not selected.get("filepath"):
        raise MediaError("平台没有返回下载文件，请重新解析。")
    source = Path(selected["filepath"]).resolve()
    if source.parent != base.parent or not source.name.startswith(base.name + ".") or not source.is_file():
        raise MediaError("临时文件路径无效，请更换保存目录。")
    output = source
    if source.suffix.lower() != "." + mode:
        tracker.send("转换音频" if mode == "mp3" else "合并音视频", 95)
        output = base.with_suffix(".export." + mode)
        convert(source, output)
    return output


def _media(ydl, info: dict, base: Path, mode: str, tracker: _Progress, platform: str) -> tuple[Path, dict]:
    tool("ffmpeg")
    tool("ffprobe")
    tracker.prepare(info)
    expected_audio = any(
        f.get("vcodec") == "none" or f.get("acodec") not in (None, "none")
        for f in info.get("requested_formats") or [info]
    )
    if platform == "web":
        output = ydl.save_media(info, base, mode, tracker)
    else:
        output = _platform_media(ydl, info, base, mode, tracker)
    tracker.send("正在校验", 97)
    try:
        stream = validate(output, mode, expect_audio=expected_audio)
    except MediaError:
        # A corrupt complete file must not be treated as already downloaded
        # on retry. Partial files use .part and never reach this branch.
        discard_invalid(output)
        raise
    return output, stream


def _download(task: dict, tracker: _Progress, url: str, platform: str) -> dict:
    from .demand import require

    mode = task.get("format", "mp4")
    if platform == "youtube":
        require("deno")
    if mode in {"mp4", "mp3"}:
        require("ffmpeg")
    if mode not in {"mp4", "mp3", "srt", "cover"}:
        raise MediaError("请选择有效的下载格式。")
    if platform == "youtube" and urlsplit(url).path == "/playlist":
        raise MediaError("请先解析播放列表，再选择要下载的视频。")
    index = task.get("index") if platform in {"x", "web"} else None
    if index is not None and (type(index) is not int or index < 1):
        raise MediaError("视频序号无效，请重新解析。")
    cap = int(number(task.get("quality")))
    want_subs = mode == "srt" or (mode in ("mp4", "mp3") and bool(task.get("subtitles")))
    translation = (
        translator.options(task["translation"])
        if mode == "srt" and task.get("translation") is not None
        else None
    )
    with _client(
        platform,
        cookies=task.get("cookies"),
        index=index,
        mode=mode,
        cap=cap,
        subtitles=want_subs,
        tracker=tracker,
    ) as ydl:
        info = _single(_extract(ydl, url, platform), task)
        directory, folder = workspace(task)
        base = folder / prefix(info)
        meta = _metadata(info, url, platform)
        title = output_name(meta["title"], directory)
        result = {k: meta[k] for k in ("title", "author", "thumbnail", "duration", "watermark")}
        warnings = []
        extras = []
        if mode in ("mp4", "mp3"):
            tracker.send("正在下载", 1, **result)
            main, stream = _media(ydl, info, base, mode, tracker, platform)
            if not result["duration"]:
                result["duration"] = number(stream.get("duration"))
            if mode == "mp4":
                actual = resolution(stream)
                result.update(
                    quality=actual,
                    height=stream.get("height", 0),
                    resolution=f"{stream.get('width', 0)}×{stream.get('height', 0)}",
                )
                if actual and cap and actual > cap:
                    warnings.append(f"没有更低画质，已保存 {actual}p。")
                if not stream["audio"]:
                    warnings.append("所选视频源没有音轨。")
            for requested, stage, handler in (
                (task.get("cover"), "下载封面", media_assets.cover),
                (want_subs, "下载字幕", media_assets.subtitles),
            ):
                if not requested:
                    continue
                tracker.send(stage, 98)
                try:
                    extras.append(handler(ydl, info, base))
                except MediaError as error:
                    warnings.append(str(error))
                except (OSError, RequestError, ValueError, SyntaxError):
                    warnings.append(stage + "失败。")
        elif mode == "cover":
            tracker.send("下载封面", 10, **result)
            main = media_assets.cover(ydl, info, base)
        else:
            tracker.send("下载字幕", 10, **result)
            main = media_assets.subtitles(ydl, info, base, prefer_original=bool(translation))

    stem = title
    if translation:
        tracker.send("正在翻译字幕", 12)
        translated = base.with_suffix(".translated.srt")
        translator.translate(
            main,
            translated,
            translation,
            lambda done, count: tracker.send(
                f"翻译字幕 {done}/{count}",
                12 + 85 * done / count,
            ),
        )
        translator.cues(translated)
        extras.append(main)
        main = translated
        stem += "." + translation["language"]
    path = publish(main, directory, stem)
    result["path"] = str(path)
    result["extras"] = []
    for accessory in extras:
        try:
            result["extras"].append(str(publish(accessory, directory, title if translation else path.stem)))
        except (OSError, MediaError):
            warnings.append("未能保存附加文件。")
    if warnings:
        result["warning"] = " ".join(warnings)
    clear_partial(task)
    tracker.send("已完成", 100, eta=0)
    return result


def download(task: dict, emit: Callable[[dict], None]) -> dict:
    """Re-resolve the URL each run so expired CDN links do not break resumption."""
    tracker = _Progress(emit)
    tracker.send("正在解析", 0)
    url, platform = _address(task.get("url", ""))
    try:
        return _download(task, tracker, url, platform)
    except Exception as exc:
        raise user_error(exc, platform) from None
