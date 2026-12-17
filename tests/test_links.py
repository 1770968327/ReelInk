"""Cross-platform link handling, including short URLs, without network requests."""

from __future__ import annotations

from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from backend.links import extract_links, normalize_url, platform_for, resolve_short


def redirect(target: str, code: int = 302) -> HTTPError:
    return HTTPError("", code, "test", {"Location": target}, BytesIO())


class LinkTests(TestCase):
    def test_common_link_variants_are_stable(self):
        cases = (
            ("youtube", "youtu.be/Abcd123-4_X?si=ab", "https://www.youtube.com/watch?v=Abcd123-4_X"),
            (
                "youtube",
                "http://m.youtube.com/shorts/Abcd123-4_X",
                "https://www.youtube.com/watch?v=Abcd123-4_X",
            ),
            (
                "youtube",
                "//www.youtube-nocookie.com/embed/Abcd123-4_X",
                "https://www.youtube.com/watch?v=Abcd123-4_X",
            ),
            (
                "youtube",
                "https://youtube.com/live/Abcd123-4_X?t=4",
                "https://www.youtube.com/watch?v=Abcd123-4_X",
            ),
            (
                "youtube",
                "music.youtube.com/watch?t=5&v=Abcd123-4_X&list=PL123",
                "https://www.youtube.com/watch?v=Abcd123-4_X&list=PL123",
            ),
            (
                "youtube",
                "www.youtube.com/playlist?list=PL-Ab_123&si=2",
                "https://www.youtube.com/playlist?list=PL-Ab_123",
            ),
            ("x", "mobile.twitter.com/user_Name/status/123?s=10&t=xx", "https://x.com/i/status/123"),
            ("x", "https://x.com/i/web/status/999/video/2", "https://x.com/i/status/999/video/2"),
            ("x", "https://twitter.com/statuses/777", "https://x.com/i/status/777"),
            ("x", "https://twitter.com/i/videos/tweet/123", "https://x.com/i/status/123"),
            ("x", "https://t.co/example?t=3", "https://t.co/example"),
            ("bilibili", "bV1bK411W797", "https://www.bilibili.com/video/BV1bK411W797"),
            ("bilibili", "AV1234?p=3", "https://www.bilibili.com/video/av1234?p=3"),
            (
                "bilibili",
                "http://m.bilibili.com/video/bv1bK411W797/?t=1&p=02",
                "https://www.bilibili.com/video/BV1bK411W797?p=2",
            ),
            ("bilibili", "https://b23.tv/BV1bK411W797?p=2", "https://www.bilibili.com/video/BV1bK411W797?p=2"),
            ("bilibili", "https://b23.tv/kpuYz_1?share_source=xx", "https://b23.tv/kpuYz_1"),
            (
                "bilibili",
                "https://player.bilibili.com/player.html?aid=88&page=2",
                "https://www.bilibili.com/video/av88?p=2",
            ),
            (
                "bilibili",
                "https://www.bilibili.com/festival/name?bvid=BV1bK411W797",
                "https://www.bilibili.com/video/BV1bK411W797",
            ),
            (
                "douyin",
                "https://www.iesdouyin.com/share/video/12345678/?r=2",
                "https://www.douyin.com/video/12345678",
            ),
            (
                "douyin",
                "https://www.douyin.com/user/abc?modal_id=12345678",
                "https://www.douyin.com/video/12345678",
            ),
            (
                "douyin",
                "https://www.douyin.com/search/电影?modal_id=12345678",
                "https://www.douyin.com/video/12345678",
            ),
            ("douyin", "https://v.douyin.com/qT9-A8_3/?xx=1", "https://v.douyin.com/qT9-A8_3/"),
        )
        for platform, original, canonical in cases:
            with self.subTest(original):
                self.assertEqual(normalize_url(original), canonical)
                self.assertEqual(normalize_url(canonical), canonical)
                self.assertEqual(platform_for(original), platform)
                self.assertEqual(extract_links(original), [canonical])

    def test_mixed_share_text_punctuation_and_deduplication(self):
        mixed = (
            "6.23 打开抖音，看看【测试作品】https://v.douyin.com/qT9-A8_3/复制此链接 05/20 aBw:/\n"
            "分享链接:https://youtu.be/Abcd123-4_X?si=asd，https://www.youtube.com/shorts/Abcd123-4_X。"
            "https://youtu.be/Abcd123-4_X😀 (https://twitter.com/News/status/123?)\n"
            "BV1bK411W797?p=2；【av89】<https://x.com/i/web/status/123> https://example.com/video/2 "
            "youtube.com/watch?v=Abcd123-4_X&amp;list=PL123"
        )
        with patch("backend.links.build_opener") as opener:
            self.assertEqual(
                extract_links(mixed),
                [
                    "https://v.douyin.com/qT9-A8_3/",
                    "https://www.youtube.com/watch?v=Abcd123-4_X",
                    "https://x.com/i/status/123",
                    "https://www.bilibili.com/video/BV1bK411W797?p=2",
                    "https://www.bilibili.com/video/av89",
                    "https://example.com/video/2",
                    "https://www.youtube.com/watch?v=Abcd123-4_X&list=PL123",
                ],
            )
            opener.assert_not_called()
        self.assertEqual(extract_links("复制口令只有文字，没有视频地址。"), [])

    def test_explicit_external_urls_survive_as_a_single_token_without_network(self):
        examples = [
            "https://example.com/?url=https://x.com/u/status/22",
            "https://example.com/av123",
            "https://hanime1.me/watch?v=409204",
            "https://cdn.example.org/media/a.m3u8?value=a%2Bb&not=1&value=a+b",
            "https://cdn.example.org/clip(2).mp4?parts=1,2,3;token=signed",
            "http://[2606:4700:4700::1111]/play.mp4",
        ]
        with patch("socket.getaddrinfo", side_effect=AssertionError):
            for url in examples:
                with self.subTest(url):
                    self.assertEqual(platform_for(url), "web")
                    self.assertEqual(normalize_url(url), url)
                    self.assertEqual(resolve_short(url), url)
                    self.assertEqual(extract_links(f"复制（{url}），链接 {url}。"), [url])
        self.assertEqual(
            extract_links("【HTTPS://EXAMPLE.ORG:443/视频?a=1&amp;b=2#fragment】"),
            ["https://example.org/%E8%A7%86%E9%A2%91?a=1&b=2"],
        )
        self.assertEqual(
            extract_links("(https://example.org/clip(2)),https://example.org/clip(3);av123"),
            [
                "https://example.org/clip(2)",
                "https://example.org/clip(3)",
                "https://www.bilibili.com/video/av123",
            ],
        )

    def test_unsupported_and_malformed_urls(self):
        for link in (
            "https://www.youtube.com.evil.example/watch?v=Abcd123-4_X",
            "https://x.com@127.0.0.1/u/status/22",
            "file:///C:/video.mp4",
            "https://user:pass@x.com/u/status/4",
            "https://t.co:999/a",
            "ftp://www.douyin.com/video/123",
            "https://www.bilibili.com/video/BV123",
            "https://www.youtube.com.evil.com/watch?v=Abcd123-4_X",
            "example.org/video",
            "//example.org/video",
            "https://127.1/video",
            "https://localhost/video",
            "www.youtube.com/watch?v=short",
            "https://youtube.com/watch?v=Abcd123-4_X&list=%2F",
            "www.youtube.com/channel/abc",
            "douyin.com/user/artist",
            "douyin.com/note/123",
            "https://x.com/notavideo",
            "https://www.bilibili.com/video/av123?p=0",
            "v.douyin.com/abc/def",
            "https://www.douyin.com\\@bad.example/video/123",
            "https://www.x.com/u/status/1/video/0",
            "https://www.youtube.com/watch?v=abcdefghijkXX",
            "https://www.youtube.com/playlist",
            "",
        ):
            with self.subTest(link):
                with self.assertRaises(ValueError):
                    normalize_url(link)
                self.assertEqual(extract_links(link), [])

    def test_limits(self):
        with self.assertRaises(ValueError):
            extract_links("x" * 1_000_001)
        with self.assertRaises(ValueError):
            normalize_url("https://youtu.be/Abcd123-4_X?" + "a" * 8200)
        with self.assertRaises(ValueError):
            normalize_url("https://youtu.be/Abcd123-4_X?" + "a=1&" * 200)

    def test_short_links_only_follow_validated_redirects(self):
        cases = (
            (
                "v.douyin.com/token",
                "https://www.iesdouyin.com/share/video/999/",
                "https://www.douyin.com/video/999",
            ),
            (
                "b23.tv/token",
                "https://www.bilibili.com/video/BV1bK411W797/?p=3&spm=abc",
                "https://www.bilibili.com/video/BV1bK411W797?p=3",
            ),
            (
                "t.co/token",
                "https://twitter.com/profile/status/123/video/2",
                "https://x.com/i/status/123/video/2",
            ),
        )
        for short, target, canonical in cases:
            with self.subTest(short), patch("backend.links.build_opener") as build:
                request = build.return_value.open
                request.side_effect = redirect(target)
                self.assertEqual(resolve_short(short), canonical)
                self.assertEqual(request.call_count, 1)
                self.assertEqual(request.call_args.args[0].full_url, normalize_url(short))
                self.assertEqual(resolve_short(canonical), canonical)
                self.assertEqual(request.call_count, 1)

    def test_short_links_fail_closed(self):
        for problem in (
            redirect("https://127.0.0.1/video"),
            redirect("file:///C:/video.mp4"),
            redirect("https://www.douyin.com/video/123"),
            redirect("https://b23.tv/token"),
            redirect("https://www.bilibili.com/video/av123", 404),
            TimeoutError(),
        ):
            with self.subTest(problem), patch("backend.links.build_opener") as build:
                request = build.return_value.open
                request.side_effect = problem
                with self.assertRaises(ValueError):
                    resolve_short("b23.tv/token")
                self.assertEqual(request.call_count, 1)

    def test_short_redirect_limit(self):
        with patch("backend.links.build_opener") as build:
            request = build.return_value.open
            request.side_effect = [redirect(f"/token{i}") for i in range(8)]
            with self.assertRaisesRegex(ValueError, "重定向"):
                resolve_short("https://v.douyin.com/token/")
            self.assertEqual(request.call_count, 4)
