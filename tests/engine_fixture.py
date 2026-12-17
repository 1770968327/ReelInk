"""Offline fixtures: local colour bars, tone, captions and HTTP range support."""

from __future__ import annotations

import contextlib
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from backend.media_files import tool


def _make(path: Path, *args: str):
    subprocess.run(
        [tool("ffmpeg"), "-v", "error", "-nostdin", "-y", *args, str(path)],
        check=True,
        timeout=60,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def create_files(folder: Path):
    for w, h in ((320, 180), (160, 90), (640, 360)):
        _make(
            folder / f"{h}.mp4",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=s={w}x{h}:r=15:d=2",
            "-c:v",
            "mpeg4",
            "-q:v",
            "3",
        )
    _make(folder / "tone.m4a", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", "aac")
    _make(folder / "all.mp4", "-i", str(folder / "180.mp4"), "-i", str(folder / "tone.m4a"), "-c", "copy")
    _make(
        folder / "all.webm",
        "-i",
        str(folder / "all.mp4"),
        "-c:v",
        "libvpx-vp9",
        "-deadline",
        "realtime",
        "-c:a",
        "libopus",
    )
    encoders = subprocess.check_output([tool("ffmpeg"), "-v", "error", "-encoders"])
    h264 = "libopenh264" if b"libopenh264" in encoders else "libx264"
    _make(
        folder / "stream.m3u8",
        "-i",
        str(folder / "all.mp4"),
        "-c:v",
        h264,
        "-c:a",
        "copy",
        "-g",
        "15",
        "-f",
        "hls",
        "-hls_time",
        "1",
        "-hls_list_size",
        "0",
    )
    _make(folder / "image.png", "-f", "lavfi", "-i", "color=c=teal:s=160x90", "-frames:v", "1")
    (folder / "subtitle.vtt").write_text(
        "WEBVTT\n\n00:00:00.000 --> 00:00:01.500\n本地字幕测试\n", encoding="utf-8"
    )


@contextlib.contextmanager
def serve_files(folder: Path):
    requests = []
    resources = {"/" + file.name: file.read_bytes() for file in folder.iterdir() if file.is_file()}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            data = resources.get(self.path)
            if data is None:
                self.send_error(404)
                return
            start = 0
            end = len(data) - 1
            match = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            if match:
                start = int(match[1])
                end = min(end, int(match[2] or end))
            requests.append((self.path, start))
            self.send_response(206 if match else 200)
            self.send_header("Accept-Ranges", "bytes")
            if match:
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            self.wfile.write(data[start : end + 1])

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests
        finally:
            server.shutdown()
            thread.join()


def fake_info(base: str, kind: str = "split") -> dict:
    def video(h: int) -> dict:
        return {
            "url": f"{base}/{h}.mp4",
            "format_id": str(h),
            "vcodec": "mp4v",
            "acodec": "none",
            "width": h * 16 // 9,
            "height": h,
        }

    if kind == "split":
        formats = [
            {**video(360), "format_note": "Download video, watermarked"},
            video(180),
            video(90),
            {"url": f"{base}/tone.m4a", "format_id": "audio", "vcodec": "none", "acodec": "aac"},
        ]
    elif kind == "silent":
        formats = [video(180)]
    elif kind == "hls":
        formats = [
            {
                "format_id": kind,
                "protocol": "m3u8_native",
                "url": f"{base}/stream.m3u8",
                "ext": "mp4",
                "acodec": "aac",
                "vcodec": "avc1",
                "width": 320,
                "height": 180,
            }
        ]
    else:
        formats = [{"format_id": kind, "url": f"{base}/all.{kind}", "width": 320, "height": 180}]
    return {
        "id": "abcdefghijk",
        "title": "单元测试 🎬",
        "uploader": "本机",
        "duration": 2,
        "extractor": "youtube",
        "extractor_key": "Youtube",
        "formats": formats,
        "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk",
        "thumbnail": f"{base}/image.png",
        "subtitles": {
            "danmaku": [{"ext": "xml", "url": f"{base}/fake.xml"}],
            "zh-Hans": [{"ext": "vtt", "url": f"{base}/subtitle.vtt"}],
        },
    }
