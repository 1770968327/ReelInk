"""Regression checks for the private Whisper subprocess boundary."""

import json
import subprocess
from pathlib import Path

import pytest

from backend import local_speech as speech
from backend.media_policy import MediaError


@pytest.fixture
def layout(tmp_path, monkeypatch):
    tools = tmp_path / "新 版本" / "speech"
    tools.mkdir(parents=True)
    scratch = tmp_path / "临时 文件"
    scratch.mkdir()
    audio = scratch / "audio.wav"
    audio.write_bytes(b"synthetic")
    monkeypatch.setattr(speech, "directory", lambda: tools)
    monkeypatch.setattr(speech, "available", lambda: True)
    monkeypatch.setenv("OPENAI_API_KEY", "private-fixture-token")
    return tools, audio, scratch / "local-transcript.json"


def test_unicode_install_and_scratch_paths_are_separate(layout, monkeypatch):
    tools, audio, transcript = layout

    def run(args, **kwargs):
        # The Windows model loader loses characters on non-ASCII absolute paths.
        assert kwargs["cwd"] == tools.resolve()
        assert args[0] == str(tools.resolve() / speech.EXE)
        assert args[args.index("-m") + 1] == speech.MODEL
        assert args[args.index("-vm") + 1] == speech.VAD
        assert Path(args[args.index("-f") + 1]) == audio
        assert Path(args[args.index("-of") + 1] + ".json") == transcript
        assert "private-fixture-token" not in str(kwargs["env"])
        assert not kwargs.get("shell")
        rows = [{"text": " 早上好 ", "offsets": {"from": 120, "to": 2260}}]
        transcript.write_text(json.dumps({"transcription": rows}, ensure_ascii=False), encoding="utf-8-sig")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", run)
    assert speech.transcribe(audio) == [{"start": 0.12, "end": 2.26, "text": "早上好"}]
    assert audio.is_file() and not transcript.exists()


@pytest.mark.parametrize(
    ("exit_code", "error"),
    [(None, "超时"), (0xC0000135, "运行库"), (1, "未完成"), (0, "无法读取")],
)
def test_partial_output_cleaned_after_error(layout, monkeypatch, exit_code, error):
    _, audio, transcript = layout

    def run(args, **kwargs):
        transcript.write_bytes(b'{"transcription":[')
        if exit_code is None:
            raise subprocess.TimeoutExpired(args, 1200)
        return subprocess.CompletedProcess(args, exit_code)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(MediaError, match=error):
        speech.transcribe(audio)
    assert not transcript.exists()


def test_does_not_consume_stale_output(layout):
    _, audio, transcript = layout
    transcript.write_bytes(b"old")
    with pytest.raises(MediaError, match="缓存冲突"):
        speech.transcribe(audio)
    assert transcript.read_bytes() == b"old"


def test_missing_components_do_not_launch_process(layout, monkeypatch):
    _, audio, _ = layout
    monkeypatch.setattr(speech, "available", lambda: False)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: pytest.fail("unexpected process"))
    with pytest.raises(MediaError, match="组件不完整"):
        speech.transcribe(audio)
