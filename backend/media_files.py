"""Isolated resumable work files and lossless publication of finished media."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path, PureWindowsPath

from .media_policy import MediaError, number

# FFmpeg should consume just the file already downloaded into the task folder.
# A disguised playlist must not cause additional local or network reads.
_INPUT = [
    "-protocol_whitelist",
    "file",
    "-format_whitelist",
    (
        "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,flv,mpegts,mpeg,mpegvideo,m4v,"
        "ogg,mp3,aac,wav,flac,ac3,eac3,srt,webvtt,ass"
    ),
]


def tool(name: str, *, required: bool = True) -> str | None:
    if os.name == "posix" and (mobile := os.environ.get("REELINK_ANDROID_BIN")):
        # Keep ffmpeg and ffprobe beside one another for yt-dlp. The links
        # reference read-only binaries installed by the Android package manager.
        path = Path(mobile) / name
        if path.is_file():
            return str(path)
        if required:
            raise MediaError(f"找不到 {name}，请重新安装轻存。")
        return None
    suffix = ".exe" if os.name == "nt" else ""
    directory = os.environ.get("VIDEODW_BIN") or Path(__file__).resolve().parents[1] / "tools" / "bin"
    from . import demand

    if demand.NATIVE:
        if name == "deno":
            directory = os.environ["REELINK_DENO"]
        part = "deno" if name == "deno" else "ffmpeg"
        if required:
            demand.require(part)
        elif not demand.available(part):
            return None
    candidate = Path(directory) / (name + suffix)
    path = str(candidate.resolve()) if candidate.is_file() else None if demand.NATIVE else shutil.which(name)
    if required and not path:
        raise MediaError(f"找不到 {name}，请检查下载组件是否完整。")
    return path


def _root(task: dict) -> tuple[Path, Path]:
    directory = Path(task.get("directory") or "")
    ident = task.get("id") or ""
    if not directory.is_absolute() or not re.fullmatch(r"[\w-]{1,80}", ident, re.ASCII):
        raise MediaError("下载任务或保存目录无效。")
    directory = directory.resolve()
    folder = directory / ".videodw" / ident
    if any(p.is_symlink() or p.is_junction() for p in (folder.parent, folder)):
        raise MediaError("临时目录指向了其他位置，请更换保存目录。")
    return directory, folder


def workspace(task: dict) -> tuple[Path, Path]:
    directory, folder = _root(task)
    owner = folder / ".owner"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        # Our worker receives a UUID per task. An interrupted job keeps the
        # same UUID and directory for HTTP Range and fragment resumption.
        if not any(folder.iterdir()):
            with owner.open("x", encoding="ascii") as marker:
                marker.write(task["id"])
        if (
            owner.is_symlink()
            or not owner.is_file()
            or owner.stat().st_size > 80
            or owner.read_text("ascii") != task["id"]
        ):
            raise MediaError("临时目录已被占用，请更换保存目录。")
        if any(p.is_symlink() or p.is_junction() or p.stat().st_nlink > 1 for p in folder.iterdir()):
            raise MediaError("临时目录包含外部文件链接，请更换保存目录。")
    except UnicodeError:
        raise MediaError("临时目录无效，请更换保存目录。") from None
    return directory, folder


def clear_partial(task: dict) -> None:
    """Delete only our own interrupted downloads, never arbitrary directories."""
    try:
        _, folder = _root(task)
        owner = folder / ".owner"
        if (
            owner.is_symlink()
            or not owner.is_file()
            or owner.stat().st_size > 80
            or owner.read_text("ascii") != task["id"]
        ):
            return
        for child in folder.iterdir():
            if child.is_file() and not child.is_symlink() and re.fullmatch(r"vd-[0-9a-f]{16}\..+", child.name):
                child.unlink()
        if set(folder.iterdir()) == {owner}:
            owner.unlink()
            folder.rmdir()
            folder.parent.rmdir()  # Only succeeds if no other tasks remain.
    except (OSError, UnicodeError, MediaError):
        pass  # Files may still be locked briefly after terminating FFmpeg.


def prefix(info: dict) -> str:
    # A format can change when the account or available qualities change.
    # Do not append bytes for a new representation onto a different one.
    fields = ["id", "format_id", "width", "height", "vcodec", "acodec", "filesize"]
    identity = json.dumps([info.get(key) for key in fields], ensure_ascii=False)
    return "vd-" + hashlib.sha256(identity.encode()).hexdigest()[:16]


def output_name(title: str, directory: Path) -> str:
    clean = re.sub(r'[\0-\x1f\x7f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]', " ", title)
    clean = " ".join(clean.split()).strip(". ") or "LiteSave"
    if os.name == "posix" and os.environ.get("REELINK_ANDROID_BIN"):
        return clean.encode("utf-8")[:196].decode("utf-8", "ignore").rstrip(". ") or "LiteSave"
    if PureWindowsPath(clean).is_reserved():
        clean = "_" + clean
    # Keep room for the extension and a collision counter, including on
    # systems that still apply MAX_PATH to Explorer and media players.
    limit = max(16, min(120, 240 - len(str(directory).encode("utf-16-le")) // 2))
    return clean.encode("utf-16-le")[: limit * 2].decode("utf-16-le", "ignore").rstrip(". ")


def publish(source: Path, directory: Path, stem: str) -> Path:
    """Atomic create-if-absent, even if two jobs finish at the same time."""
    if not source.is_file() or not source.stat().st_size:
        raise MediaError("未收到有效的媒体文件，请重试。")
    for n in range(1, 10001):
        target = directory / (stem + (f" ({n})" if n > 1 else "") + source.suffix)
        try:
            if os.name == "posix" and os.environ.get("REELINK_ANDROID_BIN"):
                # A private per-job staging directory. Android apps may not
                # create hard links. Claim a fresh name before atomic rename.
                with target.open("xb"):
                    pass
                try:
                    os.replace(source, target)
                except OSError:
                    target.unlink(missing_ok=True)
                    raise
            elif os.name == "nt":
                os.rename(source, target)  # Windows refuses to replace an existing file.
            else:
                os.link(source, target)
                source.unlink()
            return target
        except FileExistsError:
            continue
    raise MediaError("保存目录中同名文件过多，请更换目录。")


def _run(name: str, args: list[str], timeout: int) -> bytes:
    try:
        result = subprocess.run(
            [tool(name), "-v", "error", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise MediaError("处理媒体文件超时，请稍后重试。") from None
    if result.returncode:
        if b"No space left" in result.stderr:
            raise MediaError("磁盘空间不足，请清理空间或更换保存目录。")
        raise MediaError("无法读取或转换媒体文件，请重新解析并更换画质。")
    return result.stdout


def convert(source: Path, target: Path) -> None:
    """MP4 remux always copies video. Only requested MP3 output is re-encoded."""
    args = {
        ".mp3": ["-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-q:a", "2"],
        ".mp4": ["-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-movflags", "+faststart"],
        ".srt": ["-map", "0:s:0", "-c:s", "srt"],
    }[target.suffix]
    _run("ffmpeg", ["-y", "-nostdin", *_INPUT, "-i", str(source), *args, str(target)], 6 * 60 * 60)


def validate(path: Path, mode: str, *, expect_audio: bool = False) -> dict:
    try:
        metadata = json.loads(
            _run(
                "ffprobe",
                [
                    *_INPUT,
                    "-show_entries",
                    "stream=codec_type,codec_name,width,height:stream_disposition=attached_pic:format=format_name,duration",
                    "-of",
                    "json",
                    str(path),
                ],
                90,
            )
        )
    except ValueError:
        raise MediaError("媒体文件校验失败，请重新下载。") from None
    streams = metadata.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        {},
    )
    if mode == "mp3" and audio.get("codec_name") != "mp3":
        raise MediaError("未检测到 MP3 音轨，请重新选择音频源。")
    if mode == "mp4" and (not video or "mp4" not in metadata.get("format", {}).get("format_name", "")):
        raise MediaError("视频容器或画面校验失败，请更换清晰度。")
    if expect_audio and not audio:
        raise MediaError("文件缺少所选音轨，请重新下载。")
    return {**video, "audio": bool(audio), "duration": number(metadata.get("format", {}).get("duration"))}


def sample_frames(path: Path) -> list[dict]:
    """Return three stills for manual inspection, without changing the export."""
    fields = _run(
        "ffprobe",
        [
            *_INPUT,
            "-select_streams",
            "V:0",
            "-show_entries",
            "stream=duration,avg_frame_rate:format=duration",
            "-of",
            "json",
            str(path),
        ],
        12,
    )
    metadata = json.loads(fields)
    stream = next(iter(metadata.get("streams") or []), {})
    duration = number(stream.get("duration")) or number(metadata.get("format", {}).get("duration"))
    frames, _, seconds_per_group = str(stream.get("avg_frame_rate", "")).partition("/")
    period = (number(seconds_per_group) / number(frames)) if number(frames) else 0
    # A container can run past the final video frame (e.g. an audio tail).
    # Keep the last seek strictly before it, especially on low frame-rate clips.
    last = max(0.0, duration - max(0.1, period * 1.25))
    samples = []
    for fraction in (0.1, 0.5, 0.9) if last >= max(0.2, period * 2) else (0,):
        seconds = round(min(last, duration * fraction), 3)
        try:
            image = _run(
                "ffmpeg",
                [
                    "-nostdin",
                    "-ss",
                    str(seconds),
                    *_INPUT,
                    "-i",
                    str(path),
                    "-map",
                    "0:V:0",
                    "-frames:v",
                    "1",
                    "-an",
                    "-sn",
                    "-dn",
                    "-vf",
                    "scale=w='min(1280,iw)':h='min(900,ih)':force_original_aspect_ratio=decrease",
                    "-c:v",
                    "mjpeg",
                    "-q:v",
                    "3",
                    "-f",
                    "image2pipe",
                    "pipe:1",
                ],
                15,
            )
        except MediaError:
            continue
        if image.startswith(b"\xff\xd8") and len(image) <= 2_000_000:
            samples.append(
                {
                    "seconds": seconds,
                    "image": "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii"),
                }
            )
    if not samples:
        raise MediaError("无法提取画面，请用播放器查看这个视频。")
    return samples


def discard_invalid(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink()
