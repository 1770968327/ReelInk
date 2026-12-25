"""Local media conversion. File inputs never enter the web download path."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from . import translator
from .media_files import clear_partial, output_name, prefix, publish, tool, validate, workspace
from .media_policy import MediaError, number, resolution

SUBTITLES = {"srt", "vtt", "ass", "ssa"}
SUPPORTED = SUBTITLES | set(
    """
    mp4 m4v mov mkv webm avi flv ts mts m2ts mpg mpeg wmv 3gp gif
    mp3 m4a aac wav flac ogg oga opus wma
""".split()
)
_TEXT = {"subrip", "srt", "ass", "ssa", "text", "mov_text", "webvtt", "microdvd", "sami"}
# Exclude HLS, playlists, concat scripts and other multi-source demuxers, even
# when someone renames a playlist to a video extension.
_INPUT = [
    "-protocol_whitelist",
    "file",
    "-format_whitelist",
    "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,flv,mpegts,mpeg,mpegvideo,m4v,"
    "asf,gif,mp3,aac,wav,flac,ogg,srt,webvtt,ass",
]
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def local_source(path: str) -> Path:
    if not isinstance(path, str) or "\0" in path or path.startswith(("\\\\", "//")):
        raise MediaError("请从本机选择音视频或字幕文件。")
    source = Path(path)
    if (
        not source.is_absolute()
        or ":" in str(source)[len(source.drive) :]
        or source.suffix.lower()[1:] not in SUPPORTED
    ):
        raise MediaError("不支持此文件，请选择常用音视频格式或 SRT、VTT、ASS、SSA 字幕。")
    source = source.resolve()
    if str(source).startswith(("\\\\", "//")) or source.suffix.lower()[1:] not in SUPPORTED:
        raise MediaError("请选择保存在本机的媒体文件。")
    if not source.is_file() or not source.stat().st_size:
        raise MediaError("源文件不存在或为空，请重新选择。")
    return source


def _read_text(source: Path) -> str:
    if source.stat().st_size > 16 * 1024 * 1024:
        raise MediaError("字幕文件过大，请选择不超过 16 MB 的字幕。")
    data = source.read_bytes()
    encodings = ("utf-16",) if data.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig", "gb18030")
    for encoding in encodings:
        try:
            decoded = data.decode(encoding)
            if "\0" not in decoded:
                return decoded
        except UnicodeDecodeError:
            continue
    raise MediaError("无法读取字幕，请使用 UTF-8 或 GB18030 编码。")


def _inspect(path: Path) -> dict:
    try:
        completed = subprocess.run(
            [
                tool("ffprobe"),
                "-v",
                "error",
                *_INPUT,
                "-show_entries",
                "stream=index,codec_type,codec_name,width,height,channels:stream_disposition=attached_pic:"
                "format=duration",
                "-of",
                "json",
                str(path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=45,
            creationflags=_NO_WINDOW,
            check=True,
        )
        data = json.loads(completed.stdout)
    except (ValueError, subprocess.SubprocessError):
        raise MediaError("无法读取此文件，请检查格式或文件是否损坏。") from None
    streams = data.get("streams", [])
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        {},
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    subtitle = next(
        (s for s in streams if s.get("codec_type") == "subtitle" and s.get("codec_name") in _TEXT), {}
    )
    return {
        "video": video,
        "audio": audio,
        "subtitle": subtitle,
        "duration": number(data.get("format", {}).get("duration")),
    }


def _prepare(source: Path, base: Path) -> tuple[Path, dict]:
    if source.suffix[1:].lower() in SUBTITLES:
        # FFmpeg can read a wide range of subtitle containers, but expects UTF-8.
        text = _read_text(source)
        source = base.with_suffix(".input" + source.suffix.lower())
        source.write_text(text, encoding="utf-8", newline="")
        if source.suffix == ".srt":
            translator.cues(source)
    return source, _inspect(source)


def _formats(info: dict) -> list[str]:
    return [
        mode
        for mode, stream in (("mp4", "video"), ("mp3", "audio"), ("cover", "video"), ("srt", "subtitle"))
        if info[stream]
    ]


def probe_file(path: str) -> dict:
    source = local_source(path)
    if source.suffix[1:].lower() in SUBTITLES:
        with tempfile.TemporaryDirectory(prefix="videodw-probe-") as folder:
            _, info = _prepare(source, Path(folder) / "source")
    else:
        info = _inspect(source)
    modes = _formats(info)
    if not modes:
        raise MediaError("未找到可以导出的画面、音频或文字字幕。")
    result = {
        "platform": "local",
        "url": str(source),
        "title": source.stem,
        "author": source.suffix[1:].upper(),
        "duration": info["duration"],
        "thumbnail": "",
        "qualities": [],
        "filesize": source.stat().st_size,
        "availableFormats": modes,
    }
    if (video := info["video"]) and video.get("width") and video.get("height"):
        result["resolution"] = f"{video['width']}×{video['height']}"
    return result


def _transcode(
    source: Path,
    output: Path,
    args: list[str],
    duration: float,
    progress: Callable[[float], None] | None,
    *,
    seek: float = 0,
) -> bool:
    cmd = [
        tool("ffmpeg"),
        "-nostdin",
        "-y",
        "-v",
        "error",
        "-xerror",
        "-nostats",
        "-progress",
        "pipe:1",
        *_INPUT,
        *(["-ss", str(seek)] if seek else []),
        "-i",
        str(source),
        *args,
        str(output),
    ]
    # A retried cover seek that yields no frame must not reuse an old image.
    output.unlink(missing_ok=True)
    with (
        tempfile.TemporaryFile() as errors,
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=errors,
            creationflags=_NO_WINDOW,
        ) as process,
    ):
        try:
            for line in process.stdout:
                if duration and progress and line.startswith(b"out_time_us="):
                    progress(min(1, number(line.partition(b"=")[2]) / 1e6 / duration))
            result = process.wait()
        except BaseException:
            process.kill()
            raise
        if result:
            errors.seek(0)
            if b"No space left" in errors.read(16384):
                raise MediaError("磁盘空间不足，请更换保存位置。")
        return result == 0 and output.is_file() and output.stat().st_size > 0


def _mp4(source: Path, output: Path, info: dict, emit) -> str:
    video, audio = info["video"], info["audio"]
    streams = ["-map", f"0:{video['index']}"]
    if audio:
        streams += ["-map", f"0:{audio['index']}"]
    # Prefer a bit-for-bit remux. If only the soundtrack is incompatible,
    # convert that track alone instead of unnecessarily encoding the picture.
    plans = [("封装 MP4", ["-c", "copy"], "")]
    aac = ["-c:a", "aac", "-b:a", "192k"] if audio else []
    if audio:
        plans.append(("转换音轨", ["-c:v", "copy", *aac], "原音轨不兼容 MP4，已转换为 AAC。"))
    bitrate = max(750_000, min(50_000_000, video.get("width", 0) * video.get("height", 0) * 5))
    plans.append(
        (
            "重新编码视频",
            [
                "-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                "-c:v",
                "libx264" if os.environ.get("REELINK_ANDROID_BIN") else "libopenh264",
                "-pix_fmt",
                "yuv420p",
                "-b:v",
                str(bitrate),
                *aac,
            ],
            "无法直接封装，视频已重新编码为 H.264。",
        )
    )
    for stage, codecs, note in plans:
        emit(stage, 2)
        if _transcode(
            source,
            output,
            [*streams, *codecs, "-movflags", "+faststart"],
            info["duration"],
            lambda ratio, name=stage: emit(name, 2 + ratio * 94),
        ):
            return note
    raise MediaError("无法转换为 MP4，请检查视频编码和保存位置。")


def convert_file(task: dict, emit: Callable[[dict], None]) -> dict:
    source = local_source(task["url"])
    directory, folder = workspace(task)
    mode = task.get("format")
    base = folder / prefix({"id": str(source), "format_id": mode, "filesize": source.stat().st_size})
    title = source.stem
    result = {"title": title, "author": source.suffix[1:].upper()}

    started = time.monotonic()

    def report(stage, value):
        elapsed = time.monotonic() - started
        eta = round(elapsed * (100 - value) / value) if elapsed > 1 and 5 < value < 98 else None
        emit({"stage": stage, "progress": round(value, 2), "eta": eta})

    report("读取本地文件", 0)
    path, info = _prepare(source, base)
    if mode not in _formats(info):
        raise MediaError(
            {
                "mp3": "源文件没有可提取的音轨。",
                "cover": "源文件没有可提取的画面。",
                "srt": "没有可提取的文字字幕，暂不支持图片字幕和语音识别。",
                "mp4": "源文件没有视频画面。",
            }.get(mode, "请选择有效格式。")
        )
    result["duration"] = info["duration"]
    output = base.with_suffix(".jpg" if mode == "cover" else "." + mode)
    if mode == "mp4":
        warning = _mp4(path, output, info, report)
        if warning:
            result["warning"] = warning
    elif mode == "mp3":
        report("提取音频", 2)
        codecs = (
            ["-c:a", "copy"] if info["audio"]["codec_name"] == "mp3" else ["-c:a", "libmp3lame", "-q:a", "2"]
        )
        if info["audio"].get("channels", 0) > 2:
            codecs += ["-ac", "2"]
        if not _transcode(
            path,
            output,
            ["-map", "0:a:0", "-vn", *codecs],
            info["duration"],
            lambda ratio: report("提取音频", 2 + ratio * 94),
        ):
            raise MediaError("无法提取音频，请检查音轨是否正常。")
    elif mode == "cover":
        report("提取封面", 10)
        args = [
            "-map",
            f"0:{info['video']['index']}",
            "-frames:v",
            "1",
            "-c:v",
            "mjpeg",
            "-q:v",
            "2",
            "-update",
            "1",
        ]
        # Seek past a typical fade from black. A short clip may have no later frame.
        if not any(
            _transcode(path, output, args, 0, None, seek=offset)
            for offset in dict.fromkeys((min(10, info["duration"] / 10), 0))
        ):
            raise MediaError("无法提取视频画面，请检查源文件。")
        with output.open("rb") as file:
            if file.read(2) != b"\xff\xd8":
                raise MediaError("封面校验失败。")
    elif mode == "srt":
        report("提取字幕", 2)
        if path.suffix.lower() == ".srt":
            shutil.copyfile(path, output)
        else:
            args = ["-map", f"0:{info['subtitle']['index']}", "-c:s", "srt"]
            if not _transcode(path, output, args, 0, None):
                raise MediaError("无法提取文字字幕，请检查字幕格式。")
        translator.cues(output)
        if task.get("translation"):
            settings = translator.options(task["translation"])
            translated = base.with_suffix(".translated.srt")
            report("正在翻译字幕", 5)
            translator.translate(
                output,
                translated,
                settings,
                lambda done, total: report(f"翻译字幕 {done}/{total}", 5 + done / total * 91),
            )
            output = translated
            title += "." + settings["language"]
            translator.cues(output)

    report("校验文件", 98)
    if mode in ("mp4", "mp3"):
        stream = validate(output, mode, expect_audio=bool(info["audio"]))
        if mode == "mp4":
            result.update(
                quality=resolution(stream),
                height=stream["height"],
                resolution=f"{stream['width']}×{stream['height']}",
            )
    result["path"] = str(publish(output, directory, output_name(title, directory)))
    clear_partial(task)
    report("已完成", 100)
    return result
