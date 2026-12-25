"""Public web routing with a local HTTP transport and no external requests."""

from __future__ import annotations

import socket
import subprocess
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from yt_dlp.downloader.external import FFmpegFD
from yt_dlp.networking import Request
from yt_dlp.networking.exceptions import RequestError

from backend import engine
from backend.media_files import tool, validate
from backend.media_policy import MediaError, user_error
from backend.web_client import PublicYDL
from backend.web_source import normalize_web_url, route
from tests.engine_fixture import create_files, fake_info

SITE = "http://media.example.org"
IP = "93.184.216.34"


@pytest.mark.parametrize(
    "candidate",
    [
        "ftp://public.example.org/a.mp4",
        "file:///C:/Downloads/a.mp4",
        "https://user:password@public.example.org/a",
        "https://@public.example.org/",
        "https://www.example.org\\@10.0.0.1/a",
        "https://127.0.0.1/video.mp4",
        "https://127.1/video.mp4",
        "http://0177.0.0.1/",
        "http://0x7f000001/",
        "http://2130706433/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::1]/",
        "http://[fe80::1%25eth0]/",
        "http://[64:ff9b::7f00:1]/",
        "http://169.254.169.254/",
        "http://192.168.11.12/",
        "http://100.64.0.1/",
        "http://198.18.0.1/",
        "http://[2001:2::12]/",
        "http://224.0.0.1/",
        "http://10.11.12.13/",
        "http://localhost./",
        "http://printer.local/",
        "http://intranet/",
        "https://malformed..example.org/a",
        "https://bad.example.org:0/a",
        "https://example.org/\n",
    ],
)
def test_public_address_policy(candidate):
    with pytest.raises(ValueError):
        normalize_web_url(candidate)


def dns(*addresses):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 80)) for address in addresses]


def test_every_dns_answer_must_be_public(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: dns(IP, "192.168.0.1"))
    with pytest.raises(ValueError, match="内网"):
        route(SITE, None)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: dns(IP))
    assert route(SITE, None) == ((IP,), None)


def test_synthetic_dns_requires_explicit_loopback_http_proxy(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: dns("198.18.88.9"))
    proxy = "http://127.0.0.1:8080"
    assert route(SITE, proxy) == ((), ("127.0.0.1", 8080))
    for invalid in (None, "socks5://127.0.0.1:8080", "http://10.2.3.4:8080", "http://a:b@127.0.0.1:80"):
        with pytest.raises(ValueError, match="代理"):
            route(SITE, invalid)
    with pytest.raises(ValueError, match="内网"):
        route("https://198.18.88.9/video", proxy)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: dns("198.18.88.9", "127.0.0.1"))
    with pytest.raises(ValueError, match="内网"):
        route(SITE, proxy)


@pytest.mark.parametrize("answers", [("2001:2::42",), ("198.18.1.7", "2001:2::42")])
def test_proxy_resolves_only_wholly_synthetic_names(monkeypatch, answers):
    proxy = "http://127.0.0.1:8080"
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: dns(*answers))
    assert route(SITE, proxy) == ((), ("127.0.0.1", 8080))
    for invalid in (None, "http://10.1.1.1:8080", "socks5://127.0.0.1:8080"):
        with pytest.raises(ValueError, match="代理"):
            route(SITE, invalid)
    with pytest.raises(ValueError, match="内网"):
        route("https://[2001:2::42]/video", proxy)
    for other in (IP, "192.168.1.88", "::1", "fc00::8", "fe80::a", "2001:db8::1"):
        monkeypatch.setattr(socket, "getaddrinfo", lambda *a, mixed=other, **kw: dns(*answers, mixed))
        with pytest.raises(ValueError, match="内网"):
            route(SITE, proxy)


@pytest.fixture(scope="module")
def origin(tmp_path_factory):
    if not all(tool(name, required=False) for name in ("ffmpeg", "ffprobe")):
        pytest.skip("FFmpeg and FFprobe required for media fixtures")
    folder = tmp_path_factory.mktemp("site")
    create_files(folder)
    # The Windows DASH muxer writes fragments relative to cwd when the
    # manifest path contains backslashes. Keep all outputs in the fixture.
    subprocess.run(
        [tool("ffmpeg"), "-v", "error", "-nostdin", "-i", "all.mp4", "-c", "copy", "-f", "dash", "stream.mpd"],
        cwd=folder,
        check=True,
        timeout=60,
        capture_output=True,
    )
    resources = {"/" + file.name: file.read_bytes() for file in folder.iterdir()}
    resources.update(
        {
            "/page": (
                b'<html><head><title>Sample</title></head><body><video poster="/image.png">'
                b'<source src="/all.mp4?token=do-not-expose" type="video/mp4">'
                b'<track kind="subtitles" srclang="en" src="/subtitle.vtt"></video>'
                b'<iframe src="http://localhost/private"></iframe></body></html>'
            ),
            "/multi": b'<html><video src="/90.mp4"></video><video src="/all.mp4"></video></html>',
            "/bad": b'<html><video src="http://127.0.0.1/private.mp4"></video></html>',
            "/hidden": b'<html><video src="http://private.example.org/private.mp4"></video></html>',
            "/empty": b"<html><title>Empty web page</title></html>",
            "/master.m3u8": (b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=320x180\nstream.m3u8\n"),
            "/private.m3u8": (
                b"#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nhttp://127.0.0.1/private.ts\n#EXT-X-ENDLIST\n"
            ),
            "/locked.m3u8": (
                b'#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="/private"\n#EXTINF:1,\nstream0.ts\n#EXT-X-ENDLIST\n'
            ),
            "/live.m3u8": b"#EXTM3U\n#EXTINF:1,\nstream0.ts\n",
            "/malformed.m3u8": b"#EXTM3U\n#EXTINF:1,\nstream0.ts\n#EXT-X-ENDLIST\n",
        }
    )
    seen = []
    redirects = {
        "/redirect": "/page",
        "/loopback": "http://127.0.0.1/private",
        "/localdns": "http://private.example.org/private",
        "/userinfo": "http://u:p@media.example.org/private",
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            seen.append((self.path, self.headers))
            if path in redirects:
                self.send_response(302)
                self.send_header("Location", redirects[path])
                self.end_headers()
                return
            if path not in resources:
                self.send_error(404)
                return
            data = resources[path]
            mime = {
                ".mp4": "video/mp4",
                ".m3u8": "application/vnd.apple.mpegurl",
                ".ts": "video/mp2t",
                ".mpd": "application/dash+xml",
                ".m4s": "video/iso.segment",
            }
            self.send_response(200)
            self.send_header("Content-Type", mime.get(Path(path).suffix, "text/html"))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port, seen
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def site(monkeypatch, origin):
    port, seen = origin
    seen.clear()

    def resolve(host, *args, **kwargs):
        assert host in ("media.example.org", "private.example.org")
        return dns(IP if host == "media.example.org" else "10.1.2.3")

    def connect(endpoint, timeout, source_address):
        # The transport must already have a pinned, validated IP. Only this
        # dummy IP is mapped to the local fixture; no real network is used.
        assert endpoint == (IP, 80)
        sock = socket.socket()
        sock.settimeout(timeout)
        sock.connect(("127.0.0.1", port))
        return sock

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket, "create_connection", connect)
    monkeypatch.setattr("urllib.request.getproxies", lambda: {})
    monkeypatch.setattr(engine, "_cookies", lambda *a: pytest.fail("web job opened cookies"))
    monkeypatch.setattr(FFmpegFD, "real_download", lambda *a: pytest.fail("ffmpeg used for network I/O"))
    return seen


def run_task(folder, item, **options):
    task = dict(id=uuid.uuid4().hex, directory=str(folder), cookies="never-open", **item, **options)
    events = []
    result = engine.download(task, events.append)
    assert events[-1]["progress"] == 100
    assert "do-not-expose" not in repr([result, events])
    return result


def test_page_signed_url_cover_and_subtitles(site, tmp_path):
    (item,) = engine.inspect_url(SITE + "/redirect", cookies="never-open")
    assert item["platform"] == "web" and item["url"] == SITE + "/redirect"
    assert item["title"] == "Sample" and not item["thumbnail"]
    assert "do-not-expose" not in repr(item)
    result = run_task(tmp_path, item, subtitles=True, cover=True)
    assert validate(Path(result["path"]), "mp4", expect_audio=True)["height"] == 180
    assert result["duration"] == pytest.approx(2, abs=0.1)
    assert {Path(path).suffix for path in result["extras"]} == {".png", ".srt"}
    assert "/all.mp4?token=do-not-expose" in {path for path, _ in site}
    assert all(headers["Host"] == "media.example.org" and "Cookie" not in headers for _, headers in site)


def test_multiple_players_select_by_index(site, tmp_path):
    first, second = engine.inspect_url(SITE + "/multi")
    assert [first["index"], second["index"]] == [1, 2]
    assert first["url"] == second["url"] == SITE + "/multi"
    assert run_task(tmp_path, second)["height"] == 180


@pytest.mark.parametrize(
    ("path", "mode"),
    [("/all.mp4", "mp3"), ("/stream.m3u8", "mp4"), ("/master.m3u8", "mp4"), ("/stream.mpd", "mp4")],
)
def test_direct_video_and_segments(site, tmp_path, path, mode):
    (item,) = engine.inspect_url(SITE + path)
    if path == "/master.m3u8":
        assert item["qualities"] == [180]
    result = run_task(tmp_path, item, format=mode)
    assert validate(Path(result["path"]), mode, expect_audio=True)


def test_separate_tracks_are_merged_only_after_local_transfer(site, tmp_path, monkeypatch):
    data = fake_info(SITE)
    monkeypatch.setattr(
        PublicYDL, "extract_info", lambda self, *a, **kw: self.process_ie_result(data, download=False)
    )
    result = run_task(tmp_path, {"url": SITE + "/split"})
    assert validate(Path(result["path"]), "mp4", expect_audio=True)["height"] == 180


@pytest.mark.parametrize("path", ["/loopback", "/localdns", "/userinfo", "/bad", "/hidden", "/empty"])
def test_bad_redirects_private_media_and_empty_pages_fail_closed(site, path):
    with pytest.raises(MediaError) as error:
        engine.inspect_url(SITE + path + "?token=do-not-expose")
    assert "do-not-expose" not in str(error.value)
    assert all("private" not in request for request, _ in site)


@pytest.mark.parametrize("path", ["/locked.m3u8", "/private.m3u8", "/live.m3u8", "/malformed.m3u8"])
def test_forbidden_manifests_are_not_sent_to_ffmpeg(site, path, tmp_path):
    with pytest.raises(MediaError):
        run_task(tmp_path, {"url": SITE + path})
    requests = [request for request, _ in site]
    assert not {"/private.ts", "/private", "/stream0.ts"}.intersection(requests), requests


def test_no_alternative_handlers_or_per_request_proxy(site):
    with engine._client("web", cookies="never-open") as client:
        assert list(client._request_director.handlers) == ["Public"]
        assert not client.params.get("cookiefile")
        assert not client.params.get("js_runtimes")
        for forbidden in ["file:///tmp/data", "ftp://example.org/data", "http://127.0.0.1/data"]:
            with pytest.raises(RequestError):
                client.urlopen(forbidden)
        request = Request(
            SITE + "/page",
            proxies={"http": "http://127.0.0.1:9000"},
            headers={
                "Host": "localhost",
                "Ytdl-request-proxy": "http://127.0.0.1:9000",
                "Referer": "http://other.example.org/path?signature=private",
            },
        )
        with client.urlopen(request) as response:
            assert response.status == 200
        assert site[-1][1]["Host"] == "media.example.org"
        assert site[-1][1]["Referer"] == "http://other.example.org/"


def test_generic_errors_never_request_cookies_or_echo_url():
    error = user_error(ValueError("Login required: https://example.org/?token=secret"), "web")
    assert "公开" in str(error) and "Cookie" not in str(error) and "secret" not in str(error)


def test_paid_preview_does_not_grant_public_access():
    preview = {"availability": "premium_only", "formats": [{"protocol": "https", "url": SITE + "/all.mp4"}]}
    with pytest.raises(MediaError, match="权限"):
        engine._metadata(preview, SITE, "web")
