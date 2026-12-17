"""Small generated fixtures exercise the shipped FFmpeg binaries, without network access."""

import json
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from backend import local
from backend.media_files import sample_frames, tool
from backend.media_policy import MediaError

FFMPEG = tool("ffmpeg", required=False)
SRT = "1\n00:00:00,000 --> 00:00:00,500\n你好\n\n2\n00:00:00,500 --> 00:00:01,000\nWorld!\n\n"


def ff(*args):
    return subprocess.run(
        [FFMPEG, "-v", "error", "-nostdin", *map(str, args)], capture_output=True, timeout=30, check=True
    ).stdout


@unittest.skipUnless(FFMPEG and tool("ffprobe", required=False), "Requires FFmpeg and FFprobe")
class LocalMediaTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "目录 01"
        self.root.mkdir()
        self.captions = self.root / "原始字幕.srt"
        self.captions.write_text(SRT, encoding="utf-8")

    def video(self, name="短片.mkv", video="mpeg4", audio="aac", subtitles=False):
        path = self.root / name
        inputs = ["-f", "lavfi", "-i", "testsrc=size=176x144:rate=10:duration=1"]
        if audio:
            inputs.extend(["-f", "lavfi", "-i", "sine=frequency=440:duration=1"])
        if subtitles:
            inputs.extend(["-i", self.captions])
        ff(*inputs, "-pix_fmt", "yuv420p", "-c:v", video, "-c:a", audio or "aac", "-c:s", "srt", path)
        return path

    def task(self, source, mode):
        return {
            "platform": "local",
            "url": str(source),
            "format": mode,
            "id": uuid.uuid4().hex,
            "directory": str(self.root),
        }

    def convert(self, source, mode):
        events = []
        task = self.task(source, mode)
        result = local.convert_file(task, events.append)
        self.assertEqual(events[0]["progress"], 0)
        self.assertEqual(events[-1]["progress"], 100)
        self.assertTrue(all(0 <= event["progress"] <= 100 for event in events))
        self.assertTrue(Path(result["path"]).is_file())
        self.assertFalse((self.root / ".videodw" / task["id"]).exists())
        return result

    def test_probe_mux_cover_audio_subtitle_and_collision(self):
        src = self.video(subtitles=True)
        original = src.read_bytes()
        meta = local.probe_file(str(src))
        self.assertEqual(meta["availableFormats"], ["mp4", "mp3", "cover", "srt"])
        self.assertEqual(meta["resolution"], "176×144")
        self.assertEqual(meta["filesize"], len(original))
        self.assertAlmostEqual(meta["duration"], 1, delta=0.1)
        result = self.convert(src, "mp4")
        self.assertNotIn("warning", result)
        self.assertEqual(result["quality"], 144)

        def bitstream(file):
            return ff("-i", file, "-map", "0:v:0", "-c:v", "copy", "-f", "hash", "-hash", "sha256", "-")

        self.assertEqual(bitstream(src), bitstream(result["path"]))
        again = self.convert(result["path"], "mp4")
        self.assertNotEqual(result["path"], again["path"])
        self.assertEqual(bitstream(src), bitstream(again["path"]))
        self.assertTrue(Path(self.convert(src, "cover")["path"]).read_bytes().startswith(b"\xff\xd8"))
        mp3 = Path(self.convert(src, "mp3")["path"])
        self.assertEqual(local.probe_file(str(mp3))["availableFormats"], ["mp3"])
        srt = Path(self.convert(src, "srt")["path"])
        self.assertIn("你好", srt.read_text(encoding="utf-8"))
        self.assertEqual(original, src.read_bytes())

    def test_frame_inspection_never_modifies_or_writes_next_to_export(self):
        src = self.video("镜头 01.mkv")
        path = Path(self.convert(src, "mp4")["path"])
        original = path.read_bytes()
        before = set(self.root.iterdir())
        frames = sample_frames(path)
        self.assertEqual(3, len(frames))
        self.assertTrue(frames[0]["seconds"] < frames[1]["seconds"] < frames[2]["seconds"])
        for frame in frames:
            self.assertTrue(frame["image"].startswith("data:image/jpeg;base64,/9j/"))
        self.assertEqual(original, path.read_bytes())
        self.assertEqual(before, set(self.root.iterdir()))

    def test_incompatible_audio_only_is_reencoded(self):
        src = self.video(audio="wmav2")
        result = self.convert(src, "mp4")
        self.assertIn("AAC", result["warning"])
        info = local._inspect(Path(result["path"]))
        self.assertEqual(info["video"]["codec_name"], "mpeg4")
        self.assertEqual(info["audio"]["codec_name"], "aac")

    def test_incompatible_video_transcodes_to_h264(self):
        if b"libopenh264" not in ff("-encoders"):
            self.skipTest("This build lacks the bundled H.264 encoder")
        src = self.video("legacy.wmv", "wmv2", "wmav2")
        result = self.convert(src, "mp4")
        self.assertIn("H.264", result["warning"])
        self.assertEqual(local._inspect(Path(result["path"]))["video"]["codec_name"], "h264")

    def test_silent_video_is_not_offered_as_audio(self):
        src = self.video(audio=None)
        self.assertEqual(local.probe_file(str(src))["availableFormats"], ["mp4", "cover"])
        self.convert(src, "mp4")
        with self.assertRaisesRegex(MediaError, "音轨"):
            self.convert(src, "mp3")
        with self.assertRaisesRegex(MediaError, "字幕"):
            self.convert(src, "srt")

    def test_vtt_ass_and_legacy_srt_to_utf8(self):
        formats = [
            ("vtt", "WEBVTT\n\n00:00:00.000 --> 00:00:00.500\n你好\n", "utf-8"),
            (
                "ass",
                "[Script Info]\nScriptType: v4.00+\n\n[Events]\nFormat: Layer, Start, End, Style, "
                "Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: "
                "0,0:00:00.00,0:00:00.50,Default,,0,0,0,,你好\n",
                "utf-8",
            ),
            ("srt", SRT, "gb18030"),
            ("srt", SRT, "utf-16"),
        ]
        for ext, text, encoding in formats:
            with self.subTest(ext=ext, encoding=encoding):
                src = self.root / f"字幕.{ext}"
                raw = text.encode(encoding)
                src.write_bytes(raw)
                self.assertEqual(local.probe_file(str(src))["availableFormats"], ["srt"])
                out = Path(self.convert(src, "srt")["path"])
                self.assertIn("00:00:00,000 --> 00:00:00,500\n你好", out.read_text(encoding="utf-8"))
                self.assertEqual(raw, src.read_bytes())

    def test_rejects_nonlocal_files_fake_playlists_and_bad_subtitles(self):
        for path in (
            "file:foo.mp4",
            "https://invalid.local/a.mp4",
            "clip.mp4",
            r"\\server\media\file.mkv",
            str(self.root / "file.exe"),
            "",
        ):
            with self.subTest(path=path), self.assertRaises(MediaError):
                local.local_source(path)
        for suffix, content in (
            ("mp4", "ffconcat version 1.0\nfile '原始字幕.srt'\n"),
            ("srt", "wrong format"),
        ):
            bad = self.root / ("bad." + suffix)
            bad.write_text(content, encoding="utf-8")
            with self.assertRaises(MediaError):
                local.probe_file(str(bad))

    def test_stdio_worker_preserves_chinese_paths(self):
        src = self.video("片段 🎞.mkv")
        for operation, payload in (("probe", {"file": str(src)}), ("worker", self.task(src, "mp3"))):
            process = subprocess.run(
                [sys.executable, "-B", "-m", "backend.entry", operation],
                input=(json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"),
                capture_output=True,
                check=True,
                timeout=15,
            )
            final = json.loads(process.stdout.splitlines()[-1])
            if operation == "probe":
                self.assertEqual(final["results"][0]["title"], src.stem)
            else:
                self.assertEqual(final["type"], "done", final)
                self.assertEqual(Path(final["path"]).stem, src.stem)
