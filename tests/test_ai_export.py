"""Offline export regression tests with in-memory JPEG fixtures."""

from __future__ import annotations

import io
import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader

from backend.ai_export import export_note
from backend.media_policy import MediaError


def _picture(color: str, size=(960, 540)) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", size, color).save(data, "JPEG", comment=b"private-comment")
    return data.getvalue() + b"private-trailer"


class NoteExports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "导出"
        self.note = {
            "id": "private-identifier",
            "title": "学习笔记",
            "platform": "youtube",
            "sourceTitle": r"C:\private-user\Downloads\案例.mp4",
            "sourceUrl": "https://youtu.be/0123456789Z?list=private-list&token=private-token#private-query",
            "duration": 3970,
            "createdAt": 1797392900,
            "tags": ["课程剪辑", "人声"],
            "summary": "课前先留一段环境声。",
            "points": ["要点一", "要点二"],
            "chapters": [{"start": 3723, "title": "起点", "body": "整段复听。"}],
            "actions": ["听一次。"],
            "mindmap": [{"title": "后期", "children": ["降噪", "压缩"]}],
            "frames": [{"start": 9, "file": "frame-01.jpg", "caption": "第一张图的说明"}],
            "timing": "exact",
            "segments": [{"start": 6, "end": 8.0, "text": "可选原文"}],
            "memo": "每晚练习。",
            "warning": "试听说明。",
            "provider": "private-provider",
            "model": "private-model",
        }
        self.pictures = {"frame-01.jpg": _picture("#1a4be0")}

    def export(self, kind="txt", transcript=False):
        return export_note(
            self.note, directory=self.folder, kind=kind, pictures=self.pictures, transcript=transcript
        )

    def test_text_keeps_chinese_sections_optional_transcript_and_clean_source(self):
        path = self.export()
        text = path.read_text(encoding="utf-8")
        for part in (
            "案例.mp4",
            "课前先留一段环境声。",
            "课程剪辑",
            "核心要点",
            "01:02:03",
            "01:06:10",
            "整段复听。",
            "第一张图的说明",
            "思维导图",
            "降噪",
            "行动清单",
            "听一次。",
            "每晚练习。",
            "试听说明。",
            "https://www.youtube.com/watch?v=0123456789Z",
        ):
            self.assertIn(part, text)
        self.assertNotIn("可选原文", text)
        self.assertNotIn("private-", text)
        self.assertNotIn("frame-", text)
        self.assertEqual(list(self.folder.iterdir()), [path])
        full = self.export("txt", True).read_text("utf-8")
        self.assertIn("完整原文", full)
        self.assertIn("00:06  可选原文", full)
        self.assertEqual(path.read_text("utf-8"), text)

    def test_no_guessing_timestamps_for_text_or_false_precision_for_speech(self):
        self.note.update(duration=0, timing="none", frames=[])
        text = self.export("txt", True).read_text("utf-8")
        self.assertNotRegex(text, r"\d\d:\d\d")
        self.note["timing"] = "chunk"
        text = self.export("txt", True).read_text("utf-8")
        self.assertIn("约 01:02:03", text)
        self.assertIn("约 00:06  可选原文", text)

    def test_source_urls_are_canonical_and_never_resolved(self):
        pairs = (
            ("x", "https://twitter.com/name/status/123?token=private-x", "https://x.com/i/status/123"),
            (
                "douyin",
                "https://www.douyin.com/video/765?password=private-p",
                "https://www.douyin.com/video/765",
            ),
            ("bilibili", "BV1234abcdef?p=2", "https://www.bilibili.com/video/BV1234abcdef?p=2"),
            ("web", "https://private-web.example/page?api_key=secret", ""),
            ("local", "https://x.com/i/status/123", ""),
            ("x", "https://t.co/private-short", ""),
            ("douyin", "https://v.douyin.com/private-short", ""),
            (
                "youtube",
                "https://www.youtube.com/watch?v=0123456789Z&token=private-k",
                "https://www.youtube.com/watch?v=0123456789Z",
            ),
            ("youtube", "https://www.youtube.com/playlist?list=private-token", ""),
            ("youtube", "https://www.youtube.com.evil.invalid/watch?v=0123456789Z", ""),
            ("bilibili", "https://www.youtube.com/watch?v=0123456789Z", ""),
            ("youtube", "https://private-user:pass@youtube.com/watch?v=0123456789Z", ""),
        )
        with patch("socket.socket.connect", side_effect=AssertionError("unexpected network")):
            for site, url, expected in pairs:
                with self.subTest(site=site, url=url):
                    self.note.update(platform=site, sourceUrl=url)
                    text = self.export().read_text("utf-8")
                    self.assertNotIn("private-", text)
                    self.assertEqual(re.findall(r"https?://[^\s]+", text), [expected] if expected else [])

    def test_untrusted_markdown_plain_text_and_no_external_images(self):
        self.note.update(
            title="NUL",
            platform="local",
            summary='<img src="https://evil.example/get">\n# 前缀\n<script>bad()</script>',
            memo="![本地图](file:///private-x) [点我](javascript:payload)\n[ref]: https://evil.invalid\n---",
            frames=[
                {"start": 1, "file": "../escape.jpg", "caption": "untrusted-caption"},
                {"start": 2, "file": "file:///secret.jpg", "caption": "untrusted-caption"},
                {"start": 3, "file": "frame-00.jpg", "caption": "untrusted-caption"},
                {"start": 4, "file": "frame-21.jpg", "caption": "untrusted-caption"},
                {"start": 5, "file": "frame-01.jpg", "caption": "示意图"},
                {"start": 6, "file": "frame-01.jpg", "caption": "untrusted-caption"},
            ],
        )
        self.pictures["../escape.jpg"] = self.pictures["frame-01.jpg"]
        path = self.export("md")
        self.assertEqual(path.name, "_NUL.md")
        text = path.read_text("utf-8")
        for suspect in (
            "https:",
            "file:",
            "javascript:",
            "<img",
            "<script",
            "untrusted-caption",
            "\n---",
            "\n# 前缀",
        ):
            self.assertNotIn(suspect, text)
        [relative] = re.findall(r"!\[[^]]+\]\(([^)]+)\)", text)
        self.assertRegex(relative, r"^reelink-frames-[a-z0-9_-]+/frame-01\.jpg$")
        data = (path.parent / relative).read_bytes()
        self.assertFalse(b"private-" in data)
        with Image.open(io.BytesIO(data)) as picture:
            self.assertEqual(picture.size, (960, 540))
        self.assertFalse((self.folder / "escape.jpg").exists())

    def test_bad_or_missing_images_keep_caption_and_no_broken_link(self):
        for value in (
            b"not-a-picture",
            b"\xff\xd8BAD\xff\xd9",
            "https://example.invalid",
            _picture("white", (3000, 50)),
        ):
            self.pictures["frame-01.jpg"] = value
            text = self.export("md").read_text("utf-8")
            self.assertNotIn("![", text)
            self.assertIn("第一张图的说明", text)
        self.assertTrue(all(p.is_file() for p in self.folder.iterdir()))

    def test_two_parallel_exports_preserve_files_and_use_independent_picture_folders(self):
        self.folder.mkdir()
        existing = self.folder / "学习笔记.md"
        existing.write_text("保留原有笔记", encoding="utf-8")
        with ThreadPoolExecutor(max_workers=2) as pool:
            paths = list(pool.map(self.export, ["md", "md"]))
        self.assertEqual({p.name for p in paths}, {"学习笔记 (2).md", "学习笔记 (3).md"})
        self.assertEqual(existing.read_text("utf-8"), "保留原有笔记")
        refs = [re.search(r"\((reelink-frames-[^)]*)\)", p.read_text("utf-8"))[1] for p in paths]
        self.assertNotEqual(refs[0], refs[1])
        self.assertTrue(all((self.folder / ref).is_file() for ref in refs))

    def test_failed_publish_rolls_back_only_new_assets(self):
        self.folder.mkdir()
        original = self.folder / "原文.md"
        original.write_text("内容", encoding="utf-8")
        with patch("backend.ai_export.publish", side_effect=PermissionError("private-directory")):
            with self.assertRaises(MediaError) as problem:
                self.export("md")
        self.assertNotIn("private-", str(problem.exception))
        self.assertEqual(list(self.folder.iterdir()), [original])

    def test_invalid_path_or_kind(self):
        with self.assertRaises(MediaError):
            self.export("../../txt")
        for bad in (Path("relative"), Path(r"\\private-server\folder\docs")):
            with self.assertRaises(MediaError):
                export_note(self.note, directory=bad, kind="md", pictures={})
        self.assertFalse(self.folder.exists())
        self.note["title"] = r"..\..\路径*?<>|测试" + "\u202e" + "名" * 250
        path = self.export("txt")
        self.assertEqual(path.parent, self.folder)
        self.assertLessEqual(len(path.stem), 120)
        self.assertNotRegex(path.name, r"[<>?*|\u202e]")

    def test_pdf_is_searchable_and_illustrated_and_has_no_external_actions(self):
        self.note.update(summary='中文摘要 <img src="file:///fake"> 仅作为文字。', memo="注释。" * 1800)
        self.note["frames"].append({"start": 23, "file": "frame-02.jpg", "caption": "竖屏演示"})
        self.pictures["frame-02.jpg"] = _picture("#334455", (768, 1366))
        path = self.export("pdf", True)
        reader = PdfReader(path)
        self.assertEqual(reader.metadata.author, "LiteSave")
        self.assertEqual(reader.metadata.creator, "LiteSave · 轻存")
        self.assertTrue(all("轻存" in p.extract_text() and "LiteSave" in p.extract_text() for p in reader.pages))
        self.assertGreater(len(reader.pages), 2)
        self.assertEqual(sum(len(p.images) for p in reader.pages), 2 + len(reader.pages))
        self.assertTrue(all(not p.get("/Annots") for p in reader.pages))
        self.assertNotIn("/OpenAction", reader.root_object)
        self.assertNotIn("/JavaScript", reader.root_object)
        text = "\n".join(page.extract_text() for page in reader.pages)
        for part in ("中文摘要", "核心要点", "关键画面", "竖屏演示", "我的笔记（续）", "完整原文", "可选原文"):
            self.assertIn(part, text)
        self.assertNotIn("private-", text)
        self.assertFalse(b"private-" in path.read_bytes())
        self.assertNotIn("可选原文", "".join(p.extract_text() for p in PdfReader(self.export("pdf")).pages))

    def test_heading_fonts_and_icons_change_without_leaking_between_exports(self):
        icons = {}
        for style, theme in (
            ("classic", "mist"),
            ("rounded", "graphite"),
            ("sans", "mist"),
            ("classic", "graphite"),
            ("unknown", "../other.png"),
        ):
            with self.subTest(style=style, theme=theme):
                path = export_note(
                    self.note, directory=self.folder, kind="pdf", pictures={}, typeface=style, theme=theme
                )
                page = PdfReader(path).pages[0]
                text = page.extract_text()
                self.assertIn("学习笔记", text)
                self.assertIn("内容摘要", text)
                fonts = " ".join(
                    str(ref.get_object()["/BaseFont"]) for ref in page["/Resources"]["/Font"].values()
                )
                self.assertEqual("ReelInkRounded-heading" in fonts, style == "rounded")
                self.assertEqual("ReelInkDisplay" in fonts, style == "classic")
                key = "graphite" if theme == "graphite" else "mist"
                self.assertEqual(icons.setdefault(key, page.images[0].data), page.images[0].data)
        self.assertNotEqual(icons["mist"], icons["graphite"])

    def test_long_transcript_continues_with_timestamps_and_without_data_loss(self):
        self.note["segments"] = [{"start": i * 12, "text": f"第{i:03}行。"} for i in range(100)]
        reader = PdfReader(self.export("pdf", True))
        pages = [p.extract_text() for p in reader.pages]
        self.assertIn("完整原文（续）", pages[-1])
        self.assertIn("19:48", pages[-1])
        self.assertEqual(re.findall(r"第(\d+)行", "".join(pages)), [f"{i:03}" for i in range(100)])
