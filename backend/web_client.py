"""Network boundary for a web job. No browser state, alternate transports or
external media downloaders. Each request, including redirected requests and
individual segments, is revalidated before a socket can be opened.
"""

from __future__ import annotations

import http.client
import re
import socket
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from yt_dlp import YoutubeDL
from yt_dlp.downloader.dash import DashSegmentsFD
from yt_dlp.downloader.hls import HlsFD
from yt_dlp.downloader.http import HttpFD
from yt_dlp.extractor.generic import GenericIE
from yt_dlp.networking import Request
from yt_dlp.networking._urllib import HTTPHandler, RedirectHandler, UrllibRH
from yt_dlp.networking.exceptions import RequestError
from yt_dlp.utils.networking import select_proxy

from .media_files import _INPUT, _run, convert, discard_invalid
from .media_policy import MediaError
from .web_source import normalize_web_url, route

_UNSUPPORTED = "此网页没有可用的公开视频源，请尝试视频直链或含标准播放器的页面。"
_MAX_PLAYLIST = 6 * 1024 * 1024
_PROTOCOLS = {
    "http": HttpFD,
    "https": HttpFD,
    "http_dash_segments": DashSegmentsFD,
    "m3u8": HlsFD,
    "m3u8_native": HlsFD,
}


def _dial(addresses, proxy, destination, port, timeout, source):
    """Keep the hostname for Host and TLS verification but dial validated IPs.
    With a loopback proxy, tunnel to the same IP unless it uses synthetic DNS.
    """
    for index, host in enumerate(addresses or (destination,)):
        try:
            if proxy is None:
                return socket.create_connection((host, port), timeout, source)
            tunnel = http.client.HTTPConnection(*proxy, timeout=timeout, source_address=source)
            tunnel.set_tunnel(host, port)
            try:
                tunnel.connect()
                sock, tunnel.sock = tunnel.sock, None
                return sock
            finally:
                tunnel.close()
        except OSError:
            if index + 1 >= len(addresses):
                raise


def _check_url(url):
    try:
        return normalize_web_url(url)
    except ValueError as exc:
        raise RequestError(str(exc)) from None


class _PublicHTTP(HTTPHandler):
    def __init__(self, proxies, **kwargs):
        super().__init__(**kwargs)
        self.proxies = proxies

    def http_request(self, req):
        req.full_url = _check_url(req.full_url)
        for header in ("Host", "Proxy-authorization", "Ytdl-request-proxy", "Ytdl-socks-proxy"):
            req.remove_header(header)
        # Do not repeat a signed page URL as a referrer on another server.
        if referrer := req.get_header("Referer"):
            req.remove_header("Referer")
            try:
                source = urlsplit(normalize_web_url(referrer))
            except ValueError:
                pass
            else:
                target = urlsplit(req.full_url)
                if source[:2] == target[:2]:
                    req.add_header("Referer", referrer)
                elif target.scheme == "https" or source.scheme == "http":
                    req.add_header("Referer", f"{source.scheme}://{source.netloc}/")
        return super().http_request(req)

    https_request = http_request

    def http_open(self, req):
        url = _check_url(req.full_url)
        try:
            addresses, proxy = route(url, select_proxy(url, self.proxies))
        except ValueError as exc:
            raise RequestError(str(exc)) from None

        def connection(host, **kwargs):
            if req.type == "https":
                conn = http.client.HTTPSConnection(host, context=self._context, **kwargs)
            else:
                conn = http.client.HTTPConnection(host, **kwargs)

            def connect(endpoint, timeout, source_address):
                return _dial(addresses, proxy, *endpoint, timeout, source_address)

            conn._create_connection = connect
            return conn

        return self.do_open(connection, req)

    https_open = http_open


class _PublicRedirect(RedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = _check_url(newurl)
        result = super().redirect_request(req, fp, code, msg, headers, newurl)
        if urlsplit(newurl)[:2] != urlsplit(req.full_url)[:2]:
            result.remove_header("Referer")
        return result


class PublicRH(UrllibRH):
    _SUPPORTED_URL_SCHEMES = ("http", "https")
    _SUPPORTED_PROXY_SCHEMES = ("http",)

    def _create_instance(self, proxies, cookiejar, legacy_ssl_support=None):
        # build_opener() would implicitly install default proxy and file
        # handlers. Explicitly install only these handlers, using OS proxy
        # settings and the fresh in-memory jar for this one job.
        opener = urllib.request.OpenerDirector()
        for handler in (
            _PublicHTTP(self.proxies, context=self._make_sslcontext()),
            urllib.request.HTTPCookieProcessor(self.cookiejar),
            urllib.request.UnknownHandler(),
            urllib.request.HTTPDefaultErrorHandler(),
            urllib.request.HTTPErrorProcessor(),
            _PublicRedirect(),
        ):
            opener.add_handler(handler)
        opener.addheaders = []
        return opener


def _check_manifest(manifest: str, *, media: bool) -> None:
    if not manifest.startswith("#EXTM3U") or len(manifest) > _MAX_PLAYLIST:
        raise MediaError("视频分段清单无效或过大，无法下载。")
    if re.search(r"#EXT-X-(?:SESSION-)?KEY:(?!METHOD=NONE(?:\s|$))", manifest, re.I):
        raise MediaError("无法下载加密或受保护的分段视频。")
    if media or "#EXTINF:" in manifest or "#EXT-X-TARGETDURATION:" in manifest:
        if not re.search(r"(?m)^#EXT-X-ENDLIST\s*$", manifest):
            raise MediaError("暂不支持直播或未结束的分段视频，请使用完整回放。")
        # Without TARGETDURATION yt-dlp treats each segment as another
        # variant to probe, instead of treating this as a media playlist.
        if "#EXT-X-TARGETDURATION:" not in manifest:
            raise MediaError("视频分段清单缺少时长信息。")


class _PageIE(GenericIE):
    @classmethod
    def ie_key(cls):
        return GenericIE.ie_key()

    def _parse_m3u8_formats_and_subtitles(self, m3u8_doc, *args, **kwargs):
        _check_manifest(m3u8_doc, media=False)
        return super()._parse_m3u8_formats_and_subtitles(m3u8_doc, *args, **kwargs)

    def _extract_embeds(self, url, webpage, *, urlh=None, info_dict=None):
        """Prefer a page's own player to unrelated embedded posts and ads."""
        if re.search(r"<video(?:\s|>)", webpage, re.I):
            page = urlh.url if urlh else url
            video_id = self._generic_id(page)
            title = self._generic_title(page, webpage)
            entries = self._parse_html5_media_entries(page, webpage, video_id, m3u8_id="hls", mpd_id="dash")
            videos = [e for e in entries if any(f.get("vcodec") != "none" for f in e.get("formats", []))]
            for idx, video in enumerate(videos, 1):
                video["id"] = f"{video_id}-{idx}"
                video["title"] = title if len(videos) == 1 else f"{title} ({idx})"
            if videos:
                return videos
        return super()._extract_embeds(url, webpage, urlh=urlh, info_dict=info_dict or {})


def public_formats(formats):
    """Exclude private, non-native and unsupported candidate formats before ranking."""
    valid = []
    rejected = None
    for fmt in formats:
        if fmt.get("protocol") not in _PROTOCOLS or fmt.get("ext") == "unknown_video":
            continue
        try:
            normalize_web_url(fmt.get("url"))
        except ValueError as exc:
            rejected = str(exc)
            continue
        valid.append(fmt)
    if not valid:
        raise MediaError(rejected or _UNSUPPORTED)
    return valid


class PublicYDL(YoutubeDL):
    _depth = 0

    def __init__(self, options):
        super().__init__(
            {
                **options,
                "usenetrc": False,
                "enable_file_urls": False,
                "cookiefile": None,
                "cookiesfrombrowser": None,
                "js_runtimes": {},
                "geo_bypass": False,
                "remote_components": set(),
                "external_downloader": "native",
                "hls_prefer_native": True,
                "check_formats": False,
                "allow_unplayable_formats": False,
            }
        )
        self.add_info_extractor(_PageIE())

    def build_request_director(self, handlers, preferences=None):
        return super().build_request_director([PublicRH])

    def urlopen(self, req):
        if isinstance(req, str):
            req = Request(_check_url(req))
        elif isinstance(req, urllib.request.Request):
            req.full_url = _check_url(req.full_url)
        else:
            req.url = _check_url(req.url)
            req.proxies.clear()
        for key in list(req.headers):
            if key.lower() in {"ytdl-request-proxy", "ytdl-socks-proxy", "proxy-authorization"}:
                del req.headers[key]
        return super().urlopen(req)

    def extract_info(self, url, download=False, *args, **kwargs):
        if self._depth > 12:
            raise MediaError("网页嵌套或跳转过多，请使用视频的直接地址。")
        self._depth += 1
        try:
            return super().extract_info(_check_url(url), False, *args, **kwargs)
        finally:
            self._depth -= 1

    def check_selection(self, selected):
        for fmt in selected.get("requested_formats") or [selected]:
            url = _check_url(fmt["url"])
            try:
                route(url, select_proxy(url, self.proxies))
            except ValueError as exc:
                raise MediaError(str(exc)) from None
        return selected

    def _playlist(self, track):
        # Cache the exact manifest checked here to prevent a second fetch
        # switching to a live, encrypted or external-downloader-only stream.
        manifest = track.get("hls_media_playlist_data")
        if not manifest:
            request = Request(track["url"], headers=track.get("http_headers"))
            with self.urlopen(request) as response:
                manifest = response.read(_MAX_PLAYLIST + 1).decode("utf-8-sig", errors="replace")
                track["url"] = response.url
        _check_manifest(manifest, media=True)
        if track.get("hls_aes") or not HlsFD.can_download(manifest, track):
            raise MediaError("无法下载加密或受保护的分段视频。")
        track["hls_media_playlist_data"] = manifest

    def dl(self, name, info, subtitle=False, test=False):
        # Select the native downloader directly. Do not call process_info():
        # external downloaders and automatic FFmpeg fixups must never handle
        # an untrusted URL, manifest or extractor-provided filename.
        if test or subtitle or info.get("is_live") or info.get("has_drm"):
            raise MediaError(_UNSUPPORTED)
        track = public_formats([info])[0].copy()
        track.pop("filepath", None)
        track.pop("requested_formats", None)
        downloader = _PROTOCOLS[track["protocol"]]
        if downloader is HlsFD:
            self._playlist(track)
        fd = downloader(self, self.params)
        for hook in self._progress_hooks:
            fd.add_progress_hook(hook)
        return fd.download(name, track)

    def save_media(self, info: dict, base: Path, mode: str, tracker) -> Path:
        formats = info.get("requested_formats") or [info]
        if len(formats) > 2 or (len(formats) > 1 and mode != "mp4"):
            raise MediaError(_UNSUPPORTED)
        tracks = []
        for idx, fmt in enumerate(formats):
            path = base.with_suffix(f".stream{idx}")
            ok, _ = self.dl(str(path), fmt)
            if not ok or not path.is_file() or path.is_symlink():
                raise MediaError("视频流下载失败，请稍后重新解析。")
            tracks.append(path)
        tracker.send("转换音频" if mode == "mp3" else "合并音视频", 95)
        output = base.with_suffix(".export." + mode)
        try:
            if len(tracks) == 1:
                convert(tracks[0], output)
            else:
                inputs = [item for path in tracks for item in (*_INPUT, "-i", str(path))]
                _run(
                    "ffmpeg",
                    [
                        "-y",
                        "-nostdin",
                        *inputs,
                        "-map",
                        "0:v:0",
                        "-map",
                        "1:a:0",
                        "-c",
                        "copy",
                        "-movflags",
                        "+faststart",
                        str(output),
                    ],
                    6 * 60 * 60,
                )
        except MediaError:
            for path in tracks:
                discard_invalid(path)
            raise
        return output
