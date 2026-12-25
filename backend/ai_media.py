"""Prepare only the requested local text, audio chunks and representative frames for notes."""

from __future__ import annotations

import html
import json
import math
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

from .local import _INPUT, _TEXT, SUBTITLES, _read_text, local_source
from .media_files import tool
from .media_policy import MediaError, number

_CHUNK = 300
_MAX_DURATION = 12 * 3600
_MAX_TEXT = 2_000_000
_TIMESTAMP = r"(?:\d{1,4}:)?[0-5]?\d:[0-5]\d[.,]\d{1,3}"
_CLOCK = re.compile(rf"^({_TIMESTAMP})[ \t]+-->[ \t]+({_TIMESTAMP})(?:[ \t]|$)")
_MARKUP = re.compile(
    rf"<(?:{_TIMESTAMP}|/?(?:b|i|u|c|v|font|ruby|rt|lang)(?:[. \t][^<>\n]*)?)>|\{{\\[^{{}}]*\}}",
    re.IGNORECASE,
)
_TYPES = SUBTITLES | {"txt"}
_INPUT_OPTIONS = [*_INPUT, "-max_streams", "128"]
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(tool_name: str, args: list[str], timeout: float, error: str) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(
            [tool(tool_name), "-v", "error", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            creationflags=_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        raise MediaError("读取素材超时，请先截取较短的片段。") from None
    if result.returncode:
        if b"No space left" in result.stderr:
            raise MediaError("磁盘空间不足，请清理临时目录后重试。")
        raise MediaError(error)
    return result


def _ffmpeg(source: Path, args: list[str], error: str, *, before=(), timeout=30):
    # Reuse the local demuxer allowlist. No playlist, external input URL,
    # inherited chapters or tags (including title, author and original path).
    return _run(
        "ffmpeg",
        [
            "-nostdin",
            "-n",
            "-xerror",
            "-filter_threads",
            "1",
            "-threads",
            "2",
            *before,
            *_INPUT_OPTIONS,
            "-i",
            str(source),
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-bitexact",
            "-threads",
            "1",
            *args,
        ],
        timeout,
        error,
    )


def _probe(source: Path) -> dict:
    result = _run(
        "ffprobe",
        [
            *_INPUT_OPTIONS,
            "-show_entries",
            "stream=index,codec_type,codec_name,avg_frame_rate,duration,start_time:"
            "stream_tags=language:stream_disposition=attached_pic,default,forced:format=duration,start_time",
            "-of",
            "json",
            str(source),
        ],
        45,
        "无法读取素材，请选择本机可播放的音视频文件。",
    )
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    duration = number(data.get("format", {}).get("duration")) or max(
        (number(s.get("duration")) for s in streams), default=0
    )
    if duration > _MAX_DURATION:
        raise MediaError("单个音视频最长支持 12 小时，请先拆分文件。")

    def rank(stream):
        flags = stream.get("disposition") or {}
        language = str((stream.get("tags") or {}).get("language", "")).lower()
        return (
            not flags.get("forced"),
            language.startswith(("zh", "chi", "cmn", "yue")),
            flags.get("default", 0),
        )

    ordered = sorted(streams, key=rank, reverse=True)
    return {
        "duration": duration,
        "video": next(
            (
                s
                for s in streams
                if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
            ),
            {},
        ),
        "audio": next((s for s in ordered if s.get("codec_type") == "audio"), {}),
        "subtitles": [s for s in ordered if s.get("codec_type") == "subtitle" and s.get("codec_name") in _TEXT],
    }


def _local(path: Path, *, text_only=False) -> Path:
    path = Path(path)
    if not path.is_absolute() or str(path).startswith(("\\\\", "//")) or ":" in str(path)[len(path.drive) :]:
        raise MediaError("请选择本机的素材文件。")
    path = path.resolve()
    if str(path).startswith(("\\\\", "//")) or not path.is_file():
        raise MediaError("素材不存在或不在本机，请重新选择。")
    if text_only and path.suffix.lower()[1:] not in _TYPES:
        raise MediaError("请选择 SRT、VTT、ASS、SSA 字幕或 TXT 文本。")
    return path if path.suffix.lower() == ".txt" else local_source(str(path))


def _seconds(value: str) -> float:
    parts = value.replace(",", ".").split(":")
    return round(sum(float(t) * (60**n) for n, t in enumerate(reversed(parts))), 3)


def _timed(text: str) -> list[dict]:
    # Native VTT parsing retains cues with shortened timestamps, positioning
    # settings, named speakers and rolling auto-captions without treating VTT
    # metadata, STYLE or NOTE sections as dialogue.
    segments = []
    previous_line = ""
    for block in re.split(r"\n[ \t]*\n+", text.replace("\r\n", "\n").replace("\r", "\n")):
        lines = block.strip().split("\n")
        if not lines or re.match(r"^(?:NOTE|STYLE|REGION)(?:\s|$)", lines[0]):
            continue
        for index, line in enumerate(lines[:2]):
            match = _CLOCK.match(line.strip())
            if match:
                body = [html.unescape(_MARKUP.sub("", row)).strip() for row in lines[index + 1 :]]
                break
        else:
            continue
        start, end = map(_seconds, match.groups())
        if end <= start:
            continue
        body = [row for row in body if row]
        if not body:
            continue
        if segments and segments[-1]["start"] <= start <= segments[-1]["end"] + 0.08:
            if len(body) > 1 and body[0] == previous_line:
                body.pop(0)
            if "\n".join(body) == segments[-1]["text"]:
                segments[-1]["end"] = max(segments[-1]["end"], end)
                continue
        previous_line = body[-1]
        segments.append({"start": start, "end": end, "text": "\n".join(body)})
        if len(segments) > 100_000:
            raise MediaError("字幕条目过多，请拆分后重试。")
    if not segments:
        raise MediaError("没有读到有效字幕，请检查文件编码和时间轴。")
    segments.sort(key=lambda row: row["start"])
    return segments


def _read_subtitles(source: Path, scratch: Path, index: int) -> list[dict]:
    path = scratch / f"sub-{index}.srt"
    _ffmpeg(
        source,
        ["-map", f"0:{index}", "-c:s", "srt", "-fs", "16777216", str(path)],
        "无法提取内嵌文字字幕，请选择单独的字幕文件。",
        timeout=120,
    )
    if not path.is_file() or path.stat().st_size >= 16 * 1024 * 1024:
        raise MediaError("字幕为空或超过 16 MB，请选择较小的字幕文件。")
    return _timed(_read_text(path))


def _text_file(source: Path, scratch: Path) -> tuple[str, list[dict]]:
    text = _read_text(source).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise MediaError("文本或字幕为空，请重新选择。")
    if source.suffix.lower() == ".txt":
        if len(text) > _MAX_TEXT:
            raise MediaError("文本超过 200 万字，请拆分后重试。")
        # No synthetic timestamps for plain text. Keep paragraphs together
        # while bounding long lines for downstream chunking.
        rows = []
        pos = 0
        while pos < len(text):
            end = pos + 1600
            if end < len(text):
                boundary = text.rfind("\n", pos + 800, end)
                if boundary >= 0:
                    end = boundary + 1
            rows.append({"start": 0.0, "end": 0.0, "text": text[pos:end]})
            pos = end
        return "text", rows
    if source.suffix.lower() in (".ass", ".ssa"):
        path = scratch / "captions.ass"
        path.write_text(text + "\n", encoding="utf-8")
        return "subtitle", _read_subtitles(path, scratch, 0)
    return "subtitle", _timed(text)


def _audio(source: Path, audio: dict, duration: float, speech: dict, scratch: Path, emit, end_progress):
    from . import local_speech
    from .ai_providers import transcribe

    if not duration:
        raise MediaError("无法确定音频时长，请先将文件转换为 MP3。")
    # Materialize only one short, metadata-free file at a time. The caller's
    # source and original basename never reach the speech provider.
    count = math.ceil(duration / _CHUNK)
    local = speech.get("kind") == local_speech.PROFILE
    path = scratch / ("audio.wav" if local else "audio.mp3")
    codec = (
        ["-c:a", "pcm_s16le"]
        if local
        else [
            "-c:a",
            "libmp3lame",
            "-b:a",
            "48k",
            "-id3v2_version",
            "0",
            "-write_id3v1",
            "0",
            "-write_xing",
            "0",
        ]
    )
    segments, coarse, size = [], False, 0
    for i in range(count):
        offset = i * _CHUNK
        length = min(_CHUNK, duration - offset)
        progress = 8 + (end_progress - 8) * i / count
        emit({"stage": f"提取音频 {i + 1}/{count}", "progress": int(progress)})
        # Restore a late audio track's original delay and gaps before encoding.
        # Otherwise the ASR timestamps would be early by the offset of the track.
        _ffmpeg(
            source,
            [
                "-t",
                str(length),
                "-map",
                f"0:{audio['index']}",
                "-vn",
                "-sn",
                "-dn",
                "-af",
                "aresample=16000:async=1:first_pts=0",
                "-ac",
                "1",
                "-ar",
                "16000",
                *codec,
                str(path),
            ],
            "无法提取音频，请检查源文件或先转换为 MP3。",
            before=["-ss", str(offset)],
            timeout=120,
        )
        if not path.is_file() or not path.stat().st_size:
            break
        if path.stat().st_size > (11 if local else 3) * 1024 * 1024:
            raise MediaError("音频分段过大，请先将文件转换为 MP3。")
        step = "本机转写" if local else "在线转写"
        emit({"stage": f"{step} {i + 1}/{count}", "progress": int(progress)})
        try:
            records = local_speech.transcribe(path) if local else transcribe(speech, path, timeout=120)
        finally:
            path.unlink(missing_ok=True)
        if not isinstance(records, list):
            raise MediaError("语音服务没有返回有效的文字结果。")
        for record in records:
            if not isinstance(record, dict) or not isinstance(record.get("text"), str):
                continue
            text = record["text"].strip()
            if not text:
                continue
            size += len(text)
            if size > _MAX_TEXT or len(segments) >= 100_000:
                raise MediaError("转写内容过长，请拆分后重试。")
            start = number(record.get("start"))
            end = min(number(record.get("end")), length)
            if start >= end:
                coarse = True
                start, end = 0.0, length
            segments.append({"start": round(offset + start, 3), "end": round(offset + end, 3), "text": text})
    segments.sort(key=lambda row: row["start"])
    return segments, coarse


def _stats(data: bytes) -> list[dict]:
    rows = []
    for line in data.decode("ascii", errors="ignore").splitlines():
        if line.startswith("frame:") and "pts_time:" in line:
            rows.append({"time": number(line.split("pts_time:", 1)[1].strip())})
        elif rows and line.startswith(("lavfi.signalstats.", "lavfi.scd.")):
            name, _, value = line.partition("=")
            rows[-1][name.rsplit(".", 1)[-1]] = number(value)
    return rows


def _visible(row: dict) -> bool:
    # Limited-range black is Y=16. Keep dark slides with small bright text.
    return row.get("YAVG", 0) > 22 or (row.get("YAVG", 0) > 16.5 and row.get("YMAX", 0) > 70)


def _positions(source: Path, index: int, duration: float, count: int) -> list[float]:
    # Sample low-resolution pictures for scene detection, never full-sized RGB
    # buffers in Python. For longer recordings inspect only decoder keyframes.
    rate = min(384.0 / duration, max(2, 5 * count / duration))
    graph = (
        f"fps={rate:.7f}:round=up:eof_action=pass,scale=96:54:flags=area,format=yuv420p,"
        r"metadata=mode=delete,scdet=t=2,signalstats,metadata=mode=print:file='pipe\:1'"
    )
    try:
        scan = _ffmpeg(
            source,
            ["-map", f"0:{index}", "-an", "-sn", "-dn", "-vf", graph, "-frames:v", "384", "-f", "null", "-"],
            "无法检测场景变化。",
            before=["-skip_frame", "nokey"] if duration > 480 else [],
            timeout=60,
        )
        rows = _stats(scan.stdout)
    except MediaError:
        rows = []  # Uniform sampling is still useful for unusual frame rates.

    valid = [(i, row) for i, row in enumerate(rows) if _visible(row) and row["time"] < duration]
    picks = []
    if valid:
        first = valid[0][1]["time"]
        last = min(duration, valid[-1][1]["time"] + 1 / rate)
        step = (last - first) / count
        for slot in range(count):
            begin = first + step * slot
            options = []
            for i, row in valid:
                when = row["time"]
                if not begin <= when < begin + step:
                    continue
                # Prefer a real slide change followed by a stable image over
                # a transient in a fade or a frame in the middle of a pan.
                delta = max(
                    row.get("score", 0) * 3, row.get("YDIF", 0) + (row.get("UDIF", 0) + row.get("VDIF", 0)) / 3
                )
                following = rows[min(len(rows) - 1, i + 1)].get("YDIF", 0)
                score = min(20, delta) - min(15, following) - 5 * abs((when - begin) / step - 0.5)
                options.append((score, when))
            if options:
                picks.append(max(options)[1])
        # If many intervals are entirely black, prefer additional usable
        # pictures from the parts that still have content.
        for i in range(count):
            picks.append(valid[min(len(valid) - 1, int((i + 0.5) * len(valid) / count))][1]["time"])
    for shift in (0.5, 0.2, 0.8):
        picks.extend(duration * (i + shift) / count for i in range(count))
    return list(dict.fromkeys(round(t, 4) for t in [*picks, 0.0]))


def _frame(source: Path, index: int, when: float) -> tuple[float, bytes] | None:
    graph = (
        "scale=w='if(gte(dar,1),960,768)':h=1536:force_original_aspect_ratio=decrease:"
        "force_divisible_by=2:reset_sar=1:flags=lanczos,format=yuv420p,"
        r"metadata=mode=delete,signalstats,metadata=mode=print:file='pipe\:2',metadata=mode=delete"
    )
    if os.environ.get("REELINK_ANDROID_BIN"):
        graph = graph.replace(":reset_sar=1", "")
    image = _ffmpeg(
        source,
        [
            "-map",
            f"0:{index}",
            "-frames:v",
            "1",
            "-an",
            "-sn",
            "-dn",
            "-vf",
            graph,
            "-c:v",
            "mjpeg",
            "-q:v",
            "3",
            "-pix_fmt",
            "yuvj420p",
            "-f",
            "image2pipe",
            "pipe:1",
        ],
        "读取视频帧失败。",
        before=["-ss", str(when)],
        timeout=12,
    )
    stats = _stats(image.stderr)
    data = image.stdout
    if (
        not data.startswith(b"\xff\xd8")
        or not data.endswith(b"\xff\xd9")
        or len(data) > 1_500_000
        or not stats
        or not _visible(stats[0])
    ):
        return None
    # Accurate seek may land a fraction of a second after the target.
    return round(when + stats[0]["time"], 3), data


def _frames(source: Path, video: dict, duration: float, folder: Path, emit, initial: int) -> list[dict]:
    duration = min(number(video.get("duration")) or duration, duration)
    if duration <= 0:
        raise MediaError("无法确定视频时长，请先转换为 MP4。")
    count = min(20, 6 + int(3 * math.log2(1 + duration / 30)))
    emit({"stage": "检测画面变化", "progress": initial})
    candidates = _positions(source, video["index"], duration, count)
    images = {}
    limit = time.monotonic() + 150
    for position in candidates[: count * 3]:
        if len(images) >= count or time.monotonic() >= limit:
            break
        try:
            result = _frame(source, video["index"], position)
        except MediaError:
            continue
        if not result or result[0] in images:
            continue
        when, data = result
        images[when] = data
        emit(
            {
                "stage": f"提取画面 {len(images)}/{count}",
                "progress": initial + 1 + int((48 - initial) * len(images) / count),
            }
        )
    if not images:
        raise MediaError("没有提取到清晰画面，视频可能全黑、损坏或无法解码。")

    frames = []
    with ExitStack() as rollback:
        for n, (when, data) in enumerate(sorted(images.items()), start=1):
            name = f"frame-{n:02}.jpg"
            # The caller owns a fresh private directory. A collision or write
            # error rolls back only this operation's newly created pictures.
            target = folder / name
            with target.open("xb") as handle:
                rollback.callback(target.unlink, missing_ok=True)
                handle.write(data)
            frames.append({"start": when, "file": name})
        rollback.pop_all()
    return frames


def _prepare(
    source: Path,
    subtitle: Path | None,
    speech: dict | None,
    vision: bool,
    mode: str,
    folder: Path,
    scratch: Path,
    emit,
) -> dict:
    if mode not in ("auto", "speech", "subtitle", "visual"):
        raise MediaError("请选择字幕、语音或画面分析。")
    emit({"stage": "读取素材", "progress": 1})
    source = _local(source)
    text = source.suffix.lower()[1:] in _TYPES
    info = {} if text else _probe(source)
    duration = info.get("duration", 0.0)
    vision = vision or mode == "visual"
    warnings, segments, frames = [], [], []
    kind, timing = "visual", "none"
    used_speech = False
    if mode in ("auto", "subtitle"):
        emit({"stage": "查找文字字幕", "progress": 4})
        if text or subtitle is not None:
            # An explicitly selected, malformed subtitle should elicit an
            # error rather than a surprise audio upload. Never scan siblings.
            captions = source if text else _local(subtitle, text_only=True)
            kind, segments = _text_file(captions, scratch)
        else:
            for candidate in info["subtitles"][:6]:
                try:
                    segments = _read_subtitles(source, scratch, candidate["index"])
                    kind = "subtitle"
                    break
                except MediaError:
                    continue
        if segments and kind == "subtitle":
            timing = "exact"
            duration = duration or max(row["end"] for row in segments)
        if not segments and mode == "subtitle":
            raise MediaError("未找到文字字幕，请选择字幕文件或改用语音识别。")

    if not segments and mode != "visual":
        if not info.get("audio"):
            reason = "素材没有可识别的音轨。"
        elif not speech:
            reason = "未配置语音识别服务。"
        else:
            used_speech = True
            segments, coarse = _audio(
                source, info["audio"], duration, speech, scratch, emit, 34 if vision else 48
            )
            if segments:
                kind, timing = "speech", "chunk" if coarse else "exact"
                if coarse:
                    warnings.append("部分语音没有逐句时间，已使用对应音频片段的起止时间。")
            reason = "未识别到有效语音。"
        if not segments:
            if not vision or not info.get("video"):
                if not speech and info.get("audio"):
                    raise MediaError(reason + "请在“AI 设置 → 模型分配”选择本机转写，或添加字幕。")
                raise MediaError(reason + "请提供字幕或选择“仅分析画面”。")
            warnings.append(reason + "本次仅分析画面。")
    if sum(len(row["text"]) for row in segments) > _MAX_TEXT:
        raise MediaError("素材文字超过 200 万字，请分段处理。")
    if vision:
        try:
            if not info.get("video"):
                raise MediaError("素材没有可提取的视频画面。")
            frames = _frames(source, info["video"], duration, folder, emit, 35 if used_speech else 9)
            if len(frames) < 6:
                warnings.append(f"可用画面较少，仅提取到 {len(frames)} 张。")
        except MediaError as error:
            if not segments:
                raise
            warnings.append(str(error) + "本次仅分析文字。")
    emit({"stage": "素材准备完成", "progress": 50})
    return {
        "duration": duration,
        "segments": segments,
        "frames": frames,
        "timing": timing,
        "source": kind,
        "warning": "".join(warnings),
    }


def prepare(
    source: Path,
    *,
    subtitle: Path | None,
    speech: dict | None,
    vision: bool,
    mode: str,
    folder: Path,
    emit: Callable[[dict], None],
) -> dict:
    """Return a timestamped transcript and/or JPEG names relative to folder."""
    try:
        folder = Path(folder)
        if (
            not folder.is_absolute()
            or str(folder).startswith(("\\\\", "//"))
            or str(folder.resolve()).startswith(("\\\\", "//"))
            or folder.is_symlink()
            or folder.is_junction()
        ):
            raise MediaError("请选择本机的临时工作目录。")
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="material-", dir=folder) as scratch:
            return _prepare(source, subtitle, speech, vision, mode, folder, Path(scratch), emit)
    except MediaError:
        raise
    except FileExistsError:
        raise MediaError("工作目录已有同名文件，请重新创建任务。") from None
    except OSError as error:
        if error.errno == 28:
            raise MediaError("磁盘空间不足，请更换保存位置。") from None
        raise MediaError("无法读取素材或写入临时文件，请检查文件权限。") from None
    except Exception:
        raise MediaError("无法处理素材，请检查音视频、字幕格式及语音服务。") from None
