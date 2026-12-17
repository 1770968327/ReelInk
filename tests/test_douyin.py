"""Exercise the public share page fallback with synthetic metadata, no real video."""

from __future__ import annotations

import json
from email.message import Message
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from backend.douyin import resolve_douyin
from backend.media_policy import qualities, watermark

URL = "https://www.douyin.com/video/123456789"
SHARE = "https://www.iesdouyin.com/share/video/123456789/"
CDN = "https://v1.douyinvod.com/video/example.mp4"
COVER = "https://p1.douyinpic.com/example.jpg"
MARKED = "https://aweme.snssdk.com/aweme/v1/playwm/?video_id=v123456789012"


class Response(BytesIO):
    def __init__(self, body: str = "", content_type: str = "text/html", size: int = 0):
        super().__init__(body.encode())
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.headers["Content-Length"] = str(size)


def page(video: dict, **extra) -> Response:
    item = {
        "aweme_id": 123456789,
        "desc": "演示作品",
        "author": {"nickname": "测试用户"},
        "video": {"cover": {"url_list": [COVER]}, "width": 1080, "height": 1920, "duration": 12012, **video},
        **extra,
    }
    other = {"aweme_id": "9876543", "desc": "推荐内容", "video": {"play_addr": {"url_list": [CDN]}}}
    payload = {
        "loaderData": {
            "root": None,
            "video_(id)/page": {"videoInfoRes": {"status_code": 0, "item_list": [other, item]}},
        }
    }
    return Response("<script>window._ROUTER_DATA = " + json.dumps(payload) + ";otherJS()</script>")


def redirect(url: str, code: int = 302) -> HTTPError:
    return HTTPError("", code, "test", {"Location": url}, BytesIO())


def public_page() -> Response:
    return page({"play_addr": {"uri": "v123456789012", "url_list": [MARKED]}})


@patch("backend.douyin.build_opener")
class DouyinTests(TestCase):
    def test_resource_playback_uses_no_media_body_or_credentials(self, build):
        request = build.return_value.open
        request.side_effect = [
            public_page(),
            redirect(CDN),
            Response(content_type="video/mp4", size=2000),
            redirect(CDN + "?q=720"),
            Response(content_type="video/mp4", size=1500),
        ]
        info = resolve_douyin(URL)
        self.assertEqual(info["id"], "123456789")
        self.assertEqual(info["title"], "演示作品")
        self.assertEqual(info["duration"], 12.012)
        self.assertEqual(info["thumbnail"], COVER)
        self.assertEqual(info["uploader"], "测试用户")
        self.assertEqual(qualities(info), [1080, 720])
        self.assertEqual([f["filesize"] for f in info["formats"]], [2000, 1500])
        self.assertEqual([watermark(f) for f in info["formats"]], ["unknown", "unknown"])
        calls = [call.args[0] for call in request.call_args_list]
        self.assertEqual(calls[0].full_url, SHARE)
        self.assertEqual([req.get_method() for req in calls], ["GET", "HEAD", "HEAD", "HEAD", "HEAD"])
        for req in calls:
            self.assertFalse(req.has_header("Cookie") or req.has_header("Authorization"))
            self.assertNotIn("playwm", req.full_url)

    def test_mirrors_and_duplicate_bitrate_entries(self, build):
        request = build.return_value.open
        request.return_value = page(
            {
                "play_addr": {"url_list": [MARKED, CDN, CDN + "?mirror=2"], "has_watermark": False},
                "bit_rate": [
                    {"play_addr": {"url_list": [CDN]}},
                    {"play_addr": {"width": 720, "height": 1280, "url_list": [CDN + "?q=720"]}},
                    {"play_addr": {"url_list": [CDN + "?has_watermark=1"]}},
                    {"play_addr": {"url_list": [CDN + "?drm=1"], "has_drm": True}},
                ],
            }
        )
        info = resolve_douyin(URL)
        self.assertEqual(qualities(info), [1080, 720])
        self.assertEqual([watermark(f) for f in info["formats"]], ["unmarked", "unknown"])
        self.assertEqual([f["url"] for f in info["formats"]], [CDN, CDN + "?q=720"])
        self.assertEqual(request.call_count, 1)

    def test_watermarked_sources_are_not_selected(self, build):
        for video in (
            {"play_addr": {"url_list": [MARKED]}},
            {"play_addr": {"url_list": [CDN + "?watermark=1"]}},
            {"play_addr": {"has_watermark": True, "url_list": [CDN]}},
            {"play_addr": {"uri": "v123456789012", "has_watermark": True, "url_list": [CDN]}},
            {"has_watermark": True, "play_addr": {"url_list": [CDN]}},
            {"play_addr": {"uri": "https://example.com/clip.mp3", "url_list": [MARKED]}},
        ):
            with self.subTest(video):
                build.return_value.open.return_value = page(video)
                with self.assertRaisesRegex(ValueError, "水印"):
                    resolve_douyin(URL)

    def test_untrusted_references_and_redirects(self, build):
        for target in (
            "https://v1.douyinvod.com.evil.example/path",
            "https://user@v1.douyinvod.com/v",
            "https://127.0.0.1/x",
            "file:///C:/path",
            "http://v1.douyinvod.com/video",
            "https://v1.douyinvod.com:1234/video",
            "https://foo..douyinvod.com/video",
            "https://[bad",
        ):
            with self.subTest(target):
                request = build.return_value.open
                request.reset_mock()
                request.side_effect = [
                    page({"play_addr": {"url_list": [target]}}),
                    public_page(),
                    redirect(target),
                    redirect(target),
                ]
                self.assertIsNone(resolve_douyin(URL))
                with self.assertRaisesRegex(ValueError, "水印"):
                    resolve_douyin(URL)
                self.assertEqual(request.call_count, 4)
                self.assertTrue(all(call.args[0].full_url != target for call in request.call_args_list))

    def test_denials_are_not_retried(self, build):
        request = build.return_value.open
        for response in (
            page({}, status={"is_private": True}),
            page({}, status={"is_delete": True}),
            page({}, video_control={"allow_download": False}),
            page({}, is_paid=1),
            page({"has_drm": True}),
            page({}, images=[{}]),
            redirect("", 401),
            redirect("", 403),
            redirect("", 429),
        ):
            with self.subTest(response):
                request.reset_mock()
                request.side_effect = [response]
                with self.assertRaises(ValueError):
                    resolve_douyin(URL)
                self.assertEqual(request.call_count, 1)

    def test_fallback_never_picks_related_video_or_executes_script(self, build):
        request = build.return_value.open
        for response in (
            page({}, aweme_id="not-our-video"),
            Response("<html>No data</html>"),
            Response("window._ROUTER_DATA = invalidJavascript()"),
            Response('window._ROUTER_DATA = {"loaderData":{"x":1}}'),
            Response("window._ROUTER_DATA = []"),
            Response(content_type="video/mp4"),
            TimeoutError(),
        ):
            request.side_effect = [response]
            self.assertIsNone(resolve_douyin(URL))
        with self.assertRaises(ValueError):
            resolve_douyin("https://x.com/i/status/123")

    def test_deduplicate_equivalent_resolutions(self, build):
        build.return_value.open.side_effect = [
            public_page(),
            redirect(CDN),
            Response(content_type="video/mp4", size=128),
            redirect(CDN + "?q=720"),
            Response(content_type="video/mp4", size=128),
        ]
        info = resolve_douyin(URL)
        self.assertEqual(len(info["formats"]), 1)

    def test_partial_cdn_failure_keeps_other_format(self, build):
        build.return_value.open.side_effect = [
            public_page(),
            redirect(CDN),
            Response("not a video"),
            redirect(CDN + "?q=720"),
            Response(content_type="video/mp4", size=1024),
        ]
        info = resolve_douyin(URL)
        self.assertEqual(qualities(info), [720])
