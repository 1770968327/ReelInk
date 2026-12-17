import copy
import uuid
from pathlib import Path

import pytest
from yt_dlp import YoutubeDL

from backend.engine import (
    MediaError,
    _client,
    _entries,
    _extract,
    _Progress,
    _single,
    clear_partial,
    download,
    inspect_url,
)
from backend.media_files import output_name, prefix, publish, tool, validate, workspace
from backend.media_policy import qualities, select_formats, user_error, watermark
from tests.engine_fixture import create_files, fake_info, serve_files

URL = "https://www.youtube.com/watch?v=abcdefghijk"


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    if not all(tool(name, required=False) for name in ("ffmpeg", "ffprobe")):
        pytest.skip("Real FFmpeg and FFprobe are needed to run media integration tests")
    folder = tmp_path_factory.mktemp("media")
    create_files(folder)
    with serve_files(folder) as (url, requests):
        yield folder, url, requests


@pytest.fixture
def local(monkeypatch, media, tmp_path):
    _, url, requests = media
    requests.clear()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")

    def load(kind="split"):
        info = fake_info(url, kind)

        def extract(ydl, address, *, download=False):
            assert address == URL and not download
            return ydl.process_ie_result(copy.deepcopy(info), download=False)

        monkeypatch.setattr(YoutubeDL, "extract_info", extract)
        return info

    load()
    task = {
        "id": uuid.uuid4().hex,
        "url": URL,
        "format": "mp4",
        "quality": "best",
        "directory": str(tmp_path / "中文目录 10%"),
        "cover": False,
        "subtitles": False,
    }
    return load, task, requests


def test_preview_and_download_separate_streams(local):
    _, task, requests = local
    task.update(cover=True, subtitles=True)
    [meta] = inspect_url(URL)
    assert meta["qualities"] == [180, 90]
    assert meta["author"] == "本机"
    assert meta["watermark"] == "unknown"
    assert not requests
    events = []
    done = download(task, events.append)
    output = Path(done["path"])
    assert output.suffix == ".mp4" and output.stem == meta["title"]
    assert done["resolution"] == "320×180"
    assert validate(output, "mp4", expect_audio=True)["height"] == 180
    assert {Path(path).suffix for path in done["extras"]} == {".png", ".srt"}
    assert "本地字幕测试" in output.with_suffix(".srt").read_text("utf-8")
    assert output.with_suffix(".png").read_bytes().startswith(b"\x89PNG")
    assert {path for path, _ in requests} == {"/180.mp4", "/tone.m4a", "/image.png", "/subtitle.vtt"}
    assert [event["progress"] for event in events] == sorted(event["progress"] for event in events)
    assert events[0]["progress"] == 0 and events[-1]["progress"] == 100
    assert any(event["stage"] == "合并音视频" for event in events)
    assert not (output.parent / ".videodw").exists()


def test_webm_lossless_mp4_remux(local):
    load, task, requests = local
    load("webm")
    output = Path(download(task, lambda event: None)["path"])
    assert validate(output, "mp4", expect_audio=True)["codec_name"] == "vp9"
    assert requests == [("/all.webm", 0)]


def test_native_hls_segment_download_and_container_fixup(local):
    load, task, requests = local
    load("hls")
    output = Path(download(task, lambda event: None)["path"])
    assert validate(output, "mp4", expect_audio=True)["height"] == 180
    assert {path for path, _ in requests} == {"/stream.m3u8", "/stream0.ts", "/stream1.ts"}


def test_direct_mp4_resume_and_no_overwrite(local, media):
    load, task, requests = local
    load("mp4")
    directory, folder = workspace(task)
    with _client("youtube") as ydl:
        info = _extract(ydl, URL, "youtube")
    source = (media[0] / "all.mp4").read_bytes()
    (folder / f"{prefix(info)}.mp4.part").write_bytes(source[:8192])
    existing = directory / "单元测试 🎬.mp4"
    existing.write_bytes(b"unrelated file")
    path = Path(download(task, lambda event: None)["path"])
    assert path.stem.endswith("(2)")
    assert path.read_bytes() == source
    assert existing.read_bytes() == b"unrelated file"
    assert requests == [("/all.mp4", 8192)]


@pytest.mark.parametrize(
    ("mode", "suffix", "expected"),
    [
        ("mp3", ".mp3", "/tone.m4a"),
        ("srt", ".srt", "/subtitle.vtt"),
        ("cover", ".png", "/image.png"),
    ],
)
def test_only_requested_asset_is_downloaded(local, mode, suffix, expected):
    _, task, requests = local
    output = Path(download({**task, "format": mode}, lambda event: None)["path"])
    assert output.is_file() and output.suffix == suffix
    assert requests == [(expected, 0)]
    if mode == "mp3":
        assert validate(output, mode)["audio"]
    if mode == "srt":
        assert "本地字幕测试" in output.read_text("utf-8")


def test_missing_optional_subtitle_is_warning(local):
    load, task, _ = local
    info = load("mp4")
    info["subtitles"].pop("zh-Hans")
    done = download({**task, "subtitles": True}, lambda event: None)
    assert "字幕" in done["warning"] and Path(done["path"]).is_file()
    with pytest.raises(MediaError, match="字幕"):
        download({**task, "format": "srt"}, lambda event: None)


def test_translated_srt_preserves_original(local, monkeypatch):
    load, task, requests = local
    info = load("mp4")
    info["language"] = "en"
    info["subtitles"]["en"] = [{"ext": "srt", "data": "1\n00:00:00,000 --> 00:00:01,000\nHello\n"}]
    config = {"model": "local:test", "language": "zh-Hans", "bilingual": True}

    def local_model(path, payload=None, **kwargs):
        if path == "/api/tags":
            return {"models": [{"name": "local:test", "size": 100}]}
        if path == "/api/show":
            return {"capabilities": ["completion"]}
        assert path == "/api/generate" and "Hello" in payload["prompt"]
        return {"response": '{"0":"你好"}'}

    monkeypatch.setattr("backend.translator._request", local_model)
    events = []
    result = download({**task, "format": "srt", "translation": config}, events.append)
    output = Path(result["path"])
    [original] = map(Path, result["extras"])
    assert output.name.endswith(".zh-Hans.srt") and original.name.endswith("🎬.srt")
    assert "你好\nHello" in output.read_text("utf-8")
    assert "Hello" in original.read_text("utf-8") and "你好" not in original.read_text("utf-8")
    assert any("翻译" in event["stage"] for event in events)
    assert not requests
    assert not (output.parent / ".videodw").exists()


def test_invalid_subtitle_translation_is_not_published(local, monkeypatch):
    _, task, _ = local
    monkeypatch.setattr("backend.translator.list_models", list)
    with pytest.raises(MediaError, match="模型"):
        download(
            {**task, "format": "srt", "translation": {"model": "missing", "language": "en"}}, lambda event: None
        )
    assert not list(Path(task["directory"]).glob("*.srt"))
    clear_partial(task)
    assert not (Path(task["directory"]) / ".videodw").exists()


def test_silent_video(local):
    load, task, _ = local
    load("silent")
    done = download(task, lambda event: None)
    assert "音轨" in done["warning"] and Path(done["path"]).is_file()
    with pytest.raises(MediaError, match="音轨"):
        download({**task, "format": "mp3"}, lambda event: None)


def test_no_unintended_network_for_watermarked_only(local):
    load, task, requests = local
    info = load("mp4")
    info["formats"][0]["has_watermark"] = True
    with pytest.raises(MediaError, match="水印"):
        download(task, lambda event: None)
    assert not requests


@pytest.mark.parametrize(
    "item",
    [
        {"format_note": "watermarked"},
        {"url": "https://media.example/playwm/?id=1"},
        {"has_watermark": True},
        {"url": "https://media.example/clip?wm=1"},
        {"format_id": "file-WATERMARKED-1"},
        {"format_note": "带水印"},
        {"is_watermarked": 1, "format_note": "无水印"},
    ],
)
def test_explicit_watermarks_are_rejected(item):
    assert watermark(item) == "marked"


def test_resolution_priority_and_safety():
    unknown = {"width": 1440, "height": 2560, "vcodec": "h264"}
    marked = {"width": 2160, "height": 3840, "format_note": "watermarked"}
    clean = {"width": 1080, "height": 1920, "format_note": "no watermark"}
    low = {"width": 720, "height": 1280, "has_watermark": False}
    formats = [low, marked, unknown, clean]
    assert qualities({"formats": formats}) == [1440, 1080, 720]
    assert select_formats(formats, "mp4", 0) == [clean]
    assert select_formats(formats, "mp4", 720) == [low]
    assert select_formats(formats, "mp4", 360) == [low]
    assert watermark(unknown) == "unknown"
    assert watermark(clean) == watermark(low) == "unmarked"
    with pytest.raises(MediaError, match="DRM"):
        select_formats([dict(unknown, has_drm=True)], "mp4", 0)


def test_x_prefers_full_mp4_to_same_size_segmented_variant():
    direct = {
        "format_id": "http-2000",
        "ext": "mp4",
        "url": "https://example.test/full.mp4",
        "protocol": "https",
        "width": 1280,
        "height": 720,
    }
    segmented = {
        **direct,
        "format_id": "hls-500",
        "protocol": "m3u8_native",
        "url": "https://example.test/index.m3u8",
        "acodec": "none",
        "vcodec": "avc1",
    }
    info = fake_info("https://example.test", "split")
    info["formats"] = [direct, segmented, info["formats"][-1]]
    with _client("x") as ydl:
        chosen = ydl.process_ie_result(info, download=False)
    assert chosen["format_id"] == direct["format_id"]


def test_paid_preview_is_not_reported_as_complete(monkeypatch):
    def preview(ydl, url, download=False):
        ydl.report_warning("This is a supporter-only video, only the preview will be extracted")
        return {"title": "sample"}

    monkeypatch.setattr(YoutubeDL, "extract_info", preview)
    with pytest.raises(MediaError, match="试看"):
        inspect_url("BV1bK411W797")


def test_playlist_metadata_and_post_index():
    data = {
        "title": "合集",
        "entries": [
            {"url": URL},
            {"url": "https://untrusted.example/test.mkv"},
            {"url": URL.replace("abcdefghijk", "12345678901")},
            {"url": URL, "is_live": True},
        ],
    }
    entries = _entries(data, "https://www.youtube.com/playlist?list=PL123", "youtube")
    assert len(entries) == 2 and entries[0]["title"] == "合集 · P1"
    assert entries[1]["url"].endswith("12345678901")
    video = {"id": "123", "title": "first"}
    posts = _entries({"entries": [video, {"id": "456"}]}, "https://x.com/i/status/123", "x")
    assert [item["index"] for item in posts] == [1, 2]
    with pytest.raises(MediaError, match="顺序"):
        _single({"entries": [video]}, posts[1])


def test_bilibili_expand_includes_each_part_without_extra_requests(monkeypatch):
    from backend.media_bilibili import BiliPreviewIE

    bvid = "BV1bK411W797"
    root = f"https://www.bilibili.com/video/{bvid}"

    def parts(self, url):
        assert url == root
        self.owner_name, self.poster = "测试作者", "https://i.example.test/cover.jpg"
        return self.playlist_from_matches(
            [{"page": 1, "part": "开始", "duration": 10}, {"page": 2, "part": "结束", "duration": 20}],
            bvid,
            "合集",
            getter=lambda part: f"{root}?p={part['page']}",
        )

    monkeypatch.setattr(BiliPreviewIE, "_real_extract", parts)
    first, second = inspect_url(root + "?p=2", playlist=True)
    assert first["url"] == root + "?p=1"
    assert second["videoId"] == f"{bvid}_p2"
    assert second["author"] == "测试作者" and second["title"] == "合集 · P2 结束"
    assert second["duration"] == 20 and second["thumbnail"].endswith(".jpg")


def test_hidden_or_live_playlist_items_do_not_block_an_available_video():
    info = {
        "entries": [
            {"url": URL, "availability": "private"},
            {"url": URL, "live_status": "is_upcoming"},
            {"url": URL, "title": "available"},
        ]
    }
    [entry] = _entries(info, "https://www.youtube.com/playlist?list=PL123", "youtube")
    assert entry["title"] == "available"


def test_douyin_fallback_does_not_retry_an_explicit_denial(monkeypatch):
    from yt_dlp.utils import DownloadError

    def fail(self, url, download=False):
        raise DownloadError("Login required")

    def forbidden(url):
        raise AssertionError("Unexpected fallback request")

    monkeypatch.setattr(YoutubeDL, "extract_info", fail)
    monkeypatch.setattr("backend.engine.resolve_douyin", forbidden)
    with pytest.raises(MediaError, match="登录"):
        inspect_url("https://www.douyin.com/video/6961737553342991651")


def test_scoped_cookie_file_is_never_modified(tmp_path):
    path = tmp_path / "synthetic.txt"
    cookie = (
        "# Netscape HTTP Cookie File\n"
        ".youtube.com\tTRUE\t/\tTRUE\t0\tname\ttest\n"
        ".x.com\tTRUE\t/\tTRUE\t0\tname\tother\n"
    )
    path.write_bytes(cookie.encode())
    with _client("youtube", cookies=str(path)) as ydl:
        assert ydl.cookiejar.get_cookie_header(URL) == "name=test"
        assert not ydl.cookiejar.get_cookie_header("https://x.com/")
    assert path.read_bytes() == cookie.encode()
    path.write_text('{"example":"value"}')
    with pytest.raises(MediaError, match="Netscape"):
        _client("youtube", cookies=str(path))


def test_no_sensitive_error_details():
    assert "private-token" not in str(user_error(RuntimeError("HTTP 403 https://example.test/?private-token")))
    assert "超时" in str(user_error(TimeoutError()))
    assert "登录" in str(user_error(RuntimeError("Sign in to watch")) or "")


def test_workspace_and_export_boundaries(tmp_path):
    task = {"id": uuid.uuid4().hex, "directory": str(tmp_path)}
    with pytest.raises(MediaError):
        workspace({**task, "id": "../abc"})
    _, folder = workspace(task)
    partial = folder / "vd-0000000000000000.mp4.part"
    partial.write_bytes(b"data")
    unrelated = folder / "personal.mp4"
    unrelated.write_bytes(b"unrelated")
    clear_partial(task)
    assert unrelated.read_bytes() == b"unrelated" and not partial.exists()
    title = output_name("../../NUL.mp4", tmp_path)
    assert "/" not in title and not title.startswith(".")
    assert output_name("CON", tmp_path).startswith("_")
    output = publish(unrelated, tmp_path, title)
    assert output.is_file() and output.parent == tmp_path


def test_progress_aggregates_tracks():
    events = []
    tracker = _Progress(events.append)
    tracker.prepare(
        {
            "requested_formats": [
                {"format_id": "v", "filesize": 9000},
                {"format_id": "a", "filesize": 1000},
            ]
        }
    )
    tracker.hook({"status": "finished", "info_dict": {"format_id": "v"}, "downloaded_bytes": 9000})
    assert 80 < events[-1]["progress"] < 90 and events[-1]["total"] == 10000
    tracker.hook({"status": "finished", "info_dict": {"format_id": "a"}, "downloaded_bytes": 1000})
    assert events[-1]["downloaded"] == 10000 and events[-1]["progress"] == 94
