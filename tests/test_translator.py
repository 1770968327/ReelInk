"""No installed model or network is required. Simulate Ollama's local JSON responses."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import local, translator
from backend.media_files import tool
from backend.media_policy import MediaError

MODEL = "qwen3:4b"
CONFIG = {"model": MODEL, "language": "zh-Hans", "bilingual": True}


def sample(count=2):
    return "".join(f"{i}\n00:00:{i:02},100 --> 00:00:{i:02},500\nLine {i}\n\n" for i in range(1, count + 1))


def fake(path, payload=None, *, timeout=None):
    if path == "/api/tags":
        return {"models": [{"name": MODEL, "size": 2_000_000_000}]}
    if path == "/api/show":
        return {"capabilities": ["completion"]}
    assert path == "/api/generate"
    return {
        "response": json.dumps(
            {key: value.replace("Line ", "字幕") for key, value in json.loads(payload["prompt"]).items()}
        )
    }


class TranslationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "episode.srt"
        self.target = self.root / "episode.zh-Hans.srt"
        self.source.write_text(sample(), encoding="utf-8")
        self.events = []

    def translate(self, config=CONFIG):
        translator.translate(self.source, self.target, config, lambda n, total: self.events.append((n, total)))

    @patch("backend.translator._request", side_effect=fake)
    def test_translations_preserve_timing_original_and_optional_bilingual_text(self, request):
        self.translate()
        self.assertEqual(self.events, [(2, 2)])
        original = translator.cues(self.source)
        result = translator.cues(self.target)
        self.assertEqual([c[0] for c in original], [c[0] for c in result])
        self.assertEqual(result[0][1], "字幕1\nLine 1")
        self.assertEqual(self.source.read_text(encoding="utf-8"), sample())
        self.assertEqual(
            [call.args[0] for call in request.call_args_list], ["/api/tags", "/api/show", "/api/generate"]
        )
        payload = request.call_args.args[1]
        self.assertEqual(json.loads(payload["prompt"]), {"0": "Line 1", "1": "Line 2"})
        self.assertNotIn(self.source.name, str(payload))
        self.assertFalse(payload["stream"])
        self.translate({**CONFIG, "bilingual": False})
        self.assertEqual(translator.cues(self.target)[0][1], "字幕1")

    @patch("backend.translator.http.client.HTTPConnection")
    def test_loopback_only_no_redirect_or_cloud_model(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(
            {
                "models": [
                    {"name": MODEL, "size": 2_000_000_000},
                    {"name": "qwen:cloud", "size": 5},
                    {"name": "qwen", "size": 5, "remote_host": "https://invalid.example/"},
                    {"name": "admin:latest", "size": 5, "remote_model": "external"},
                    {"name": "text-embed", "size": 1234},
                    {"name": "empty", "size": 0},
                ]
            }
        ).encode()
        self.assertEqual(translator.list_models(), [MODEL])
        connection.assert_called_once_with("127.0.0.1", 11434, timeout=5)
        self.assertEqual(connection.return_value.request.call_args.args[:2], ("GET", "/api/tags"))
        response.status = 307
        with self.assertRaises(MediaError):
            translator.list_models()
        self.assertEqual(connection.call_count, 2)
        response.status = 200
        response.read.side_effect = TimeoutError
        with self.assertRaisesRegex(MediaError, "本机 Ollama"):
            translator.list_models()

    def test_model_must_be_installed_locally_and_support_text(self):
        for entry in (
            {"remote_model": "remote", "capabilities": ["completion"]},
            {"remote_host": "remote", "capabilities": ["completion"]},
            {"capabilities": ["embedding"]},
        ):
            with patch("backend.translator._request", side_effect=[fake("/api/tags"), entry]) as call:
                with self.assertRaises(MediaError):
                    self.translate()
                self.assertEqual(call.call_count, 2)
        with patch("backend.translator._request", return_value={"models": []}) as call:
            with self.assertRaises(MediaError):
                self.translate()
            self.assertEqual(call.call_count, 1)

    def test_invalid_options_and_cues_never_reach_service(self):
        with patch("backend.translator._request") as call:
            for overrides in (
                {"model": "name:cloud"},
                {"model": "../model"},
                {"model": "https://invalid"},
                {"language": "../../"},
                {"bilingual": "false"},
                {"language": ["en"]},
            ):
                with self.assertRaises(MediaError):
                    self.translate({**CONFIG, **overrides})
            self.source.write_text("broken", encoding="utf-8")
            with self.assertRaises(MediaError):
                self.translate()
            call.assert_not_called()

    def test_invalid_model_output_splits_batches_and_preserves_cue_count(self):
        def omit_key(path, payload=None, **kw):
            if path == "/api/generate" and len(json.loads(payload["prompt"])) > 1:
                return {"response": "{}"}
            return fake(path, payload, **kw)

        with patch("backend.translator._request", side_effect=omit_key) as call:
            self.translate()
            self.assertEqual(call.call_count, 5)
        self.assertEqual(len(translator.cues(self.target)), 2)

    def test_bad_translation_never_publishes_partial_subtitles(self):
        def broken(path, payload=None, **kw):
            if path == "/api/generate":
                return {"response": json.dumps({"0": "line\n\n00:00:00,000 --> 00:01:00,000\ninjected"})}
            return fake(path, payload, **kw)

        with patch("backend.translator._request", side_effect=broken):
            with self.assertRaises(MediaError):
                self.translate()
        self.assertFalse(self.target.exists())
        self.assertEqual(self.source.read_text(encoding="utf-8"), sample())

    def test_restart_ignores_truncated_cache_tail_and_reuses_completed_cues(self):
        self.source.write_text(sample(12), encoding="utf-8")

        def interrupt(path, payload=None, **kw):
            if path == "/api/generate" and "Line 9" in payload["prompt"]:
                raise MediaError("test interruption")
            return fake(path, payload, **kw)

        with patch("backend.translator._request", side_effect=interrupt):
            with self.assertRaises(MediaError):
                self.translate()
        self.assertFalse(self.target.exists())
        self.assertEqual(self.events, [(8, 12)])
        with next(self.root.glob("*.jsonl")).open("ab") as cache:
            cache.write(b'["truncated')
        with patch("backend.translator._request", side_effect=fake) as call:
            self.translate()
            self.assertEqual(call.call_count, 3)
            self.assertEqual(json.loads(call.call_args.args[1]["prompt"])["0"], "Line 9")
        self.assertEqual(len(translator.cues(self.target)), 12)
        self.assertEqual(self.events[-1], (12, 12))

    @unittest.skipUnless(tool("ffprobe", required=False), "Requires FFprobe")
    @patch("backend.translator._request", side_effect=fake)
    def test_local_task_exports_an_independent_srt_without_replacing_a_previous_file(self, _):
        self.target.write_text("existing translation", encoding="utf-8")
        result = local.convert_file(
            {
                "id": "translation",
                "url": str(self.source),
                "format": "srt",
                "translation": CONFIG,
                "directory": str(self.root),
            },
            lambda report: None,
        )
        self.assertEqual(self.target.read_text(encoding="utf-8"), "existing translation")
        self.assertEqual(Path(result["path"]).name, "episode.zh-Hans (2).srt")
        self.assertEqual(self.source.read_text(encoding="utf-8"), sample())
        self.assertEqual(translator.cues(Path(result["path"]))[1][1], "字幕2\nLine 2")
        self.assertFalse((self.root / ".videodw").exists())
