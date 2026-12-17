"""Synthetic local fixtures. No provider, browser, real accounts or network required."""

import array
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend import ai_media as media
from backend.media_files import tool
from backend.media_policy import MediaError

FFMPEG = tool("ffmpeg", required=False)
FFPROBE = tool("ffprobe", required=False)
SRT = "1\n00:00:00,100 --> 00:00:00,750\n你好\n\n2\n00:00:01,250 --> 00:00:01,990\n第二行\n"


def ff(*args):
    return subprocess.run(
        [FFMPEG, "-v", "error", "-nostdin", *map(str, args)], check=True, capture_output=True, timeout=30
    ).stdout


def streams(path):
    return json.loads(
        subprocess.run(
            [FFPROBE, "-v", "error", "-show_streams", "-of", "json", str(path)],
            capture_output=True,
            check=True,
            timeout=10,
        ).stdout
    )["streams"]


class Inputs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "材料"
        self.events = []
        self.synthetic = Mock(return_value=[{"start": 0.1, "end": 0.8, "text": "模拟识别"}])
        fake = types.SimpleNamespace(transcribe=self.synthetic)
        mapping = patch.dict(sys.modules, {"backend.ai_providers": fake})
        mapping.start()
        self.addCleanup(mapping.stop)

    def prepare(self, source, mode="auto", subtitle=None, vision=False, speech=True):
        self.events.clear()
        result = media.prepare(
            source,
            mode=mode,
            subtitle=subtitle,
            speech={"mock": True} if speech else None,
            vision=vision,
            folder=self.folder,
            emit=self.events.append,
        )
        values = [event["progress"] for event in self.events]
        self.assertEqual(values, sorted(values))
        self.assertEqual((values[0], values[-1]), (1, 50))
        self.assertNotIn(str(self.root), json.dumps(result, ensure_ascii=False))
        self.assertEqual(
            sorted(p.name for p in self.folder.iterdir()), [entry["file"] for entry in result["frames"]]
        )
        return result


class Captions(Inputs):
    def test_gb18030_srt_and_utf16_txt(self):
        srt = self.root / "原片.srt"
        srt.write_bytes(SRT.encode("gb18030"))
        note = self.prepare(srt)
        self.assertEqual(note["source"], "subtitle")
        self.assertEqual(note["timing"], "exact")
        self.assertEqual(note["duration"], 1.99)
        self.assertEqual(note["segments"][0], {"start": 0.1, "end": 0.75, "text": "你好"})
        txt = self.root / "文字.txt"
        txt.write_text("说明\n第二段 🎞", encoding="utf-16")
        note = self.prepare(txt, vision=True)
        self.assertEqual(note["source"], "text")
        self.assertEqual(note["timing"], "none")
        self.assertEqual(note["segments"], [{"start": 0, "end": 0, "text": "说明\n第二段 🎞"}])
        self.assertIn("没有可提取", note["warning"])
        self.synthetic.assert_not_called()

    def test_vtt_headers_timestamps_and_rolling_captions(self):
        vtt = self.root / "音频.vtt"
        vtt.write_text(
            "WEBVTT\nKind: captions\n\nNOTE internal\n\n"
            "first\n00:00.050 --> 00:01.100 align:start\n<v 人物>你好 <c.yellow>世界</c>\n\n"
            "00:01.100 --> 00:02.300\n你好 世界\n<00:01.300>第 2 行 &amp; 重点\n\n"
            "00:02.300 --> 00:02.320\n第 2 行 &amp; 重点\n",
            encoding="utf-8-sig",
        )
        note = self.prepare(vtt)
        self.assertEqual(
            note["segments"],
            [
                {"start": 0.05, "end": 1.1, "text": "你好 世界"},
                {"start": 1.1, "end": 2.32, "text": "第 2 行 & 重点"},
            ],
        )
        self.synthetic.assert_not_called()

    def test_invalid_or_remote_path(self):
        bad = self.root / "已过期.srt"
        bad.write_text("no timeline", encoding="utf-8")
        for path in (
            bad,
            Path("https://invalid.example/remote.mp4"),
            Path("file.srt"),
            self.root / "missing.txt",
            Path(r"\\invalid.example\media\file.mp4"),
        ):
            with self.subTest(path=path), self.assertRaises(MediaError):
                self.prepare(path)
        self.synthetic.assert_not_called()

    def test_long_text_is_lossless_and_has_no_invented_time(self):
        src = self.root / "文章.txt"
        text = "内容。" * 400 + "\n" + "下一段！" * 900
        src.write_text(text, encoding="utf-8")
        segments = self.prepare(src)["segments"]
        self.assertEqual("".join(row["text"] for row in segments), text)
        self.assertTrue(segments[0]["text"].endswith("\n"))
        self.assertTrue(all(row["start"] == row["end"] == 0 and len(row["text"]) <= 1600 for row in segments))
        self.synthetic.assert_not_called()

    def test_text_limits_are_checked_before_processing(self):
        src = self.root / "过长.txt"
        src.write_bytes(b"a" * 2_000_001)
        with self.assertRaisesRegex(MediaError, "200 万"):
            self.prepare(src)
        with src.open("wb") as f:
            f.truncate(16 * 1024 * 1024 + 1)
        with self.assertRaisesRegex(MediaError, "16 MB"):
            self.prepare(src)
        self.synthetic.assert_not_called()


@unittest.skipUnless(FFMPEG and FFPROBE, "Requires FFmpeg and FFprobe")
class Movies(Inputs):
    def test_legacy_ass_subtitle_keeps_chinese_and_breaks(self):
        src = self.root / "旧版字幕.ass"
        header = (
            "[Script Info]\nScriptType: v4.00+\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour\nStyle: Default,Arial,24,&H00FFFFFF\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        )
        line = r"Dialogue: 0,0:00:02.00,0:00:04.40,Default,,0,0,0,,{\i1}你好\N第二行。"
        src.write_bytes((header + line).encode("gb18030"))
        note = self.prepare(src, "subtitle")
        self.assertEqual(note["segments"], [{"start": 2.0, "end": 4.4, "text": "你好\n第二行。"}])
        self.synthetic.assert_not_called()

    def movie(
        self,
        title="private 名称.mp4",
        *,
        picture="testsrc=size=192x108:r=8:d=4",
        sound=True,
        subtitles=False,
        offset=0,
    ):
        path = self.root / title
        inputs = ["-f", "lavfi", "-i", picture]
        if sound:
            inputs += ["-itsoffset", str(offset), "-f", "lavfi", "-i", "sine=duration=2"]
        if subtitles:
            a, b = self.root / "inner.srt", self.root / "inner-en.srt"
            a.write_text(SRT, encoding="utf-8")
            b.write_text(SRT.replace("你好", "unused"), encoding="utf-8")
            inputs += [
                "-i",
                b,
                "-i",
                a,
                "-map",
                "0:v",
                "-map",
                "1:a",
                "-map",
                "2:s",
                "-map",
                "3:s",
                "-metadata:s:s:0",
                "language=eng",
                "-metadata:s:s:1",
                "language=zho",
            ]
        ff(
            *inputs,
            "-metadata",
            "title=sensitive-title",
            "-metadata",
            "artist=sensitive-artist",
            "-c:v",
            "mpeg4",
            "-q:v",
            "3",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-c:s",
            "mov_text",
            path,
        )
        return path

    def test_prefer_chinese_internal_or_explicit_subtitles_no_network(self):
        src = self.movie(subtitles=True)
        external = src.with_suffix(".srt")
        external.write_text(SRT.replace("你好", "外部字幕"), encoding="utf-8")
        self.assertEqual(self.prepare(src)["segments"][0]["text"], "你好")
        self.assertEqual(self.prepare(src, subtitle=external)["segments"][0]["text"], "外部字幕")
        external.write_text("broken", encoding="utf-8")
        with self.assertRaises(MediaError):
            self.prepare(src, subtitle=external)
        self.synthetic.assert_not_called()

    def test_no_automatic_sidecar_or_audio_in_subtitle_mode(self):
        src = self.movie()
        src.with_suffix(".srt").write_text(SRT, encoding="utf-8")
        with self.assertRaisesRegex(MediaError, "字幕"):
            self.prepare(src, "subtitle")
        with self.assertRaisesRegex(MediaError, "语音"):
            self.prepare(src, speech=False)
        self.synthetic.assert_not_called()
        self.assertEqual(self.prepare(src)["source"], "speech")

    def test_privacy_and_late_audio_correction(self):
        def check(speech, path, *, timeout):
            self.assertEqual(path.name, "audio.mp3")
            self.assertEqual(timeout, 120)
            self.assertEqual(speech, {"mock": True})
            self.assertNotIn(b"sensitive-", path.read_bytes())
            self.assertNotIn(b"private", path.read_bytes())
            [audio] = streams(path)
            self.assertEqual(
                (audio["codec_name"], audio["channels"], audio["sample_rate"]), ("mp3", 1, "16000")
            )
            samples = array.array("h", ff("-i", path, "-f", "s16le", "pipe:1"))
            first_sound = next(i for i, n in enumerate(samples) if abs(n) > 100) / 16000
            self.assertAlmostEqual(first_sound, 1.5, delta=0.11)
            return [{"start": 1.5, "end": 2.0, "text": "识别"}]

        self.synthetic.side_effect = check
        src = self.movie(subtitles=True, offset=1.5)
        note = self.prepare(src, "speech")
        self.assertEqual(note["source"], "speech")
        self.assertEqual(note["timing"], "exact")
        self.assertEqual(note["segments"][0]["start"], 1.5)
        self.assertFalse(self.synthetic.call_args.args[1].exists())

    def test_five_minute_audio_chunks_and_coarse_time(self):
        path = self.root / "test.wav"
        ff("-f", "lavfi", "-i", "sine=sample_rate=8000:duration=303.5", path)
        sizes = []

        def answer(speech, audio, *, timeout):
            sizes.append(audio.stat().st_size)
            if len(sizes) == 1:
                return [{"start": 0, "end": 0, "text": "第一段"}]
            return [{"start": 0.2, "end": 8, "text": "第二段"}]

        self.synthetic.side_effect = answer
        note = self.prepare(path)
        self.assertEqual(note["timing"], "chunk")
        self.assertIn("时间", note["warning"])
        self.assertEqual(
            note["segments"],
            [
                {"start": 0.0, "end": 300.0, "text": "第一段"},
                {"start": 300.2, "end": 303.5, "text": "第二段"},
            ],
        )
        self.assertTrue(1_700_000 < sizes[0] < 2_000_000)
        self.assertTrue(16_000 < sizes[1] < 25_000)

    def test_visual_only_excludes_black_detects_slides_strips_tags(self):
        src = self.movie(
            picture=(
                "color=black:s=192x108:r=5:d=1[b];color=red:s=192x108:r=5:d=2[r];"
                "color=blue:s=192x108:r=5:d=1[u];testsrc=s=192x108:r=5:d=2[t];"
                "[b][r][u][t]concat=n=4:v=1:a=0"
            )
        )
        note = self.prepare(src, "visual", subtitle=self.root / "absent.srt")
        self.assertEqual(note["source"], "visual")
        self.assertEqual(note["segments"], [])
        self.synthetic.assert_not_called()
        frames = note["frames"]
        self.assertEqual(len(frames), 6)
        positions = [f["start"] for f in frames]
        self.assertEqual(positions, sorted(set(positions)))
        self.assertTrue(all(1 <= t < 6 for t in positions))
        for seek in (1, 3, 4):
            self.assertTrue(any(0 <= t - seek <= 0.4 for t in positions))
        for i, frame in enumerate(frames, 1):
            name = frame["file"]
            self.assertEqual(name, f"frame-{i:02}.jpg")
            data = (self.folder / name).read_bytes()
            self.assertTrue(data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"))
            self.assertNotIn(b"sensitive-", data)
        [image] = streams(self.folder / "frame-01.jpg")
        self.assertEqual((image["width"], image["height"]), (960, 540))

    def test_visual_fallback_no_audio_and_portrait(self):
        src = self.movie(sound=False, picture="testsrc=size=108x192:r=5:d=3")
        note = self.prepare(src, vision=True)
        self.assertEqual(note["source"], "visual")
        self.assertIn("音轨", note["warning"])
        self.synthetic.assert_not_called()
        [image] = streams(self.folder / "frame-01.jpg")
        self.assertEqual(image["width"], 768)
        self.assertLessEqual(image["height"], 1536)

    def test_existing_picture_is_never_replaced_and_partial_frames_are_removed(self):
        self.folder.mkdir()
        existing = self.folder / "frame-02.jpg"
        existing.write_bytes(b"untouched")
        with self.assertRaisesRegex(MediaError, "同名"):
            self.prepare(self.movie(), "visual")
        self.assertEqual(existing.read_bytes(), b"untouched")
        self.assertEqual(list(self.folder.iterdir()), [existing])
        self.synthetic.assert_not_called()

    def test_mixed_input_and_silent_black_picture(self):
        src = self.movie(picture="color=black:s=192x108:r=5:d=1", subtitles=True)
        self.assertEqual(self.prepare(src, vision=True)["source"], "subtitle")
        with self.assertRaisesRegex(MediaError, "全黑"):
            self.prepare(src, "visual")
        self.synthetic.assert_not_called()

    def test_no_speech_service_no_audio_upload(self):
        result = self.prepare(self.movie(), vision=True, speech=False)
        self.assertEqual(result["source"], "visual")
        self.assertIn("未配置", result["warning"])
        self.synthetic.assert_not_called()

    def test_no_usable_transcription_visual_fallback(self):
        self.synthetic.return_value = []
        result = self.prepare(self.movie(), vision=True)
        self.assertEqual(result["source"], "visual")
        self.assertIn("有效语音", result["warning"])
        self.assertFalse(self.synthetic.call_args.args[1].exists())

    def test_cleanup_after_provider_failure_and_no_exception_details(self):
        self.synthetic.side_effect = RuntimeError("sensitive-credential")
        with self.assertRaises(MediaError) as problem:
            self.prepare(self.movie())
        self.assertNotIn("sensitive-credential", str(problem.exception))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_rejects_misleading_playlist_without_reading_other_files(self):
        src = self.root / "playlist.mp4"
        for content in (
            "ffconcat version 1.0\nfile 'other.mp4'\n",
            "#EXTM3U\n#EXT-X-TARGETDURATION:8\n#EXTINF:3,\nother.ts\n#EXT-X-ENDLIST\n",
        ):
            src.write_text(content, encoding="utf-8")
            with self.assertRaises(MediaError):
                self.prepare(src)
        self.synthetic.assert_not_called()
