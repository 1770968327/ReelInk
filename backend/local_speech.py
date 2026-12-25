"""Bundled multilingual Whisper transcription. Audio never leaves the worker."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from .media_policy import MediaError, number

PROFILE = "local-whisper"
MODEL = "ggml-small-q5_1.bin"
VAD = "ggml-silero-v6.2.0.bin"
VERSION = "small-q5_1-vad6.2"
EXE = "whisper-cli.exe"
_MISSING = "本机语音组件不完整，请完整解压新版程序或在“模型分配”中改用在线转写。"
_RUNTIME = "本机转写组件无法启动，请检查 Microsoft Visual C++ x64 运行库或改用在线转写。"


def directory() -> Path:
    if os.environ.get("REELINK_SPEECH"):
        return Path(os.environ["REELINK_SPEECH"])
    parent = Path(os.environ.get("VIDEODW_BIN") or Path(__file__).resolve().parents[1] / "tools" / "bin")
    return parent / "speech"


def available() -> bool:
    folder = directory()
    try:
        if os.name == "posix" and os.environ.get("REELINK_ANDROID_BIN"):
            return (
                (Path(os.environ["REELINK_ANDROID_BIN"]) / "whisper").is_file()
                and (folder / MODEL).stat().st_size == 190085487
                and (folder / VAD).stat().st_size == 885098
            )
        return (
            os.name == "nt"
            and (folder / EXE).is_file()
            and (folder / MODEL).stat().st_size == 190085487
            and (folder / VAD).stat().st_size == 885098
            and all((folder / f).is_file() for f in ("whisper.dll", "ggml.dll", "ggml-base.dll"))
        )
    except OSError:
        return False


def _parse(raw: bytes) -> list[dict]:
    try:
        rows = json.loads(raw.decode("utf-8-sig"))["transcription"]
        if not isinstance(rows, list):
            raise ValueError
        result = []
        for row in rows:
            text = row["text"]
            times = row["offsets"]
            if not isinstance(text, str) or not isinstance(times, dict) or "\x00" in text:
                raise ValueError
            if not text.strip():
                continue
            start, end = number(times.get("from")), number(times.get("to"))
            result.append({"start": start / 1000, "end": end / 1000, "text": text.strip()})
        return result
    except (KeyError, TypeError, ValueError, UnicodeError, RecursionError):
        raise MediaError("无法读取本机转写结果，请检查语音组件或改用在线转写。") from None


def transcribe(audio: Path) -> list[dict]:
    from .demand import require

    require("speech")
    if not available():
        raise MediaError(_MISSING)
    folder = directory().resolve()
    # Only a temporary, stripped PCM file is passed in. No API credentials,
    # original filename, user settings or original video path go to the CLI.
    audio = audio.absolute()
    output = audio.parent / "local-transcript.json"
    if output.exists() or output.is_symlink():
        raise MediaError("转写缓存冲突，请重试。")
    threads = min(6, max(1, (os.cpu_count() or 4) // 2))
    # The Windows CLI's model reader can lose non-ASCII path components.
    # Resolve the model filenames in the component directory via CreateProcessW.
    # The audio and JSON readers accept absolute paths to the private workspace.
    args = [
        str(folder / EXE),
        "-m",
        MODEL,
        "-ng",
        "-t",
        str(threads),
        "-l",
        "auto",
        "-bs",
        "2",
        "-bo",
        "2",
        "-nf",
        "-sns",
        "--vad",
        "-vm",
        VAD,
        "-vt",
        "0.45",
        "-vp",
        "160",
        "-vsd",
        "400",
        "-oj",
        "-of",
        str(output.with_suffix("")),
        "-f",
        str(audio),
    ]
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
    env["PATH"] = os.pathsep.join([str(folder), str(Path(env.get("SYSTEMROOT", r"C:\Windows")) / "System32")])
    if os.name == "posix" and (tools := os.environ.get("REELINK_ANDROID_BIN")):
        args[0] = str(Path(tools) / "whisper")
        env = {"PATH": tools + ":/system/bin", "TMPDIR": str(audio.parent)}
    try:
        result = subprocess.run(
            args,
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1200,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode & 0xFFFFFFFF in (0xC0000135, 0xC0000139, 0xC0000142):
            raise MediaError("无法启动本机转写，请检查组件。" if os.environ.get("REELINK_ANDROID_BIN") else _RUNTIME)
        if (
            result.returncode
            or not output.is_file()
            or output.is_symlink()
            or output.stat().st_size > 16 * 1024 * 1024
        ):
            raise MediaError("本机转写未完成，请检查内存和语音组件，或改用在线转写。")
        return _parse(output.read_bytes())
    except subprocess.TimeoutExpired:
        raise MediaError("本机转写超时，请缩短素材或改用在线转写。") from None
    except OSError:
        raise MediaError("无法启动本机转写，请检查组件。" if os.environ.get("REELINK_ANDROID_BIN") else _RUNTIME) from None
    finally:
        output.unlink(missing_ok=True)
