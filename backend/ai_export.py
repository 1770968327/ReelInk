"""Offline note exports. Only trusted local JPEG bytes can become illustrations."""

from __future__ import annotations

import io
import os
import re
import tempfile
import threading
from collections.abc import Iterator
from contextlib import ExitStack, suppress
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import NamedTuple

from .links import normalize_url
from .media_files import output_name, publish
from .media_policy import MediaError, number

_SITES = {
    "youtube": ("YouTube", "https://www.youtube.com/watch?v="),
    "x": ("X", "https://x.com/i/status/"),
    "bilibili": ("哔哩哔哩", "https://www.bilibili.com/video/"),
    "douyin": ("抖音", "https://www.douyin.com/video/"),
    "web": ("网络视频", ""),
    "local": ("本地素材", ""),
}
_FRAME = re.compile(r"frame-(?:0[1-9]|1[0-9]|20)\.jpg")
_CONTROL = re.compile(r"[\0-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")
_PRIVATE = re.compile(r"^(?:[A-Za-z]:[\\/]|[\\/])")
_PDF_LOCK = threading.Lock()


class _Block(NamedTuple):
    kind: str
    text: str = ""
    label: str = ""


class _Frame(NamedTuple):
    name: str
    time: str
    caption: str
    data: bytes
    width: int
    height: int


def _text(value) -> str:
    if not isinstance(value, str):
        return ""
    return _CONTROL.sub("", value.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _line(value) -> str:
    return " ".join(_text(value).split())


def _title(value) -> str:
    name = _line(value)
    if re.search(r"(?i)\b(?:https?|file)://", name):
        return ""
    return PureWindowsPath(name).name if _PRIVATE.match(name) else name


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _clock(value) -> str:
    hours, seconds = divmod(min(359999, int(number(value))), 3600)
    minutes, seconds = divmod(seconds, 60)
    return (f"{hours:02}:" if hours else "") + f"{minutes:02}:{seconds:02}"


def _source(note: dict) -> tuple[str, str]:
    site, prefix = _SITES.get(_line(note.get("platform")), _SITES["local"])
    if prefix:
        with suppress(ValueError):
            # normalize_url only parses. Do not resolve short links, carry
            # playlist IDs across or emit a URL for a generic web/local file.
            url = normalize_url(note.get("sourceUrl")).split("&list=", 1)[0]
            if url.startswith(prefix):
                return site, url
    return site, ""


def _jpeg(data) -> tuple[bytes, int, int]:
    if isinstance(data, bytes) and len(data) <= 1_572_864 and data.startswith(b"\xff\xd8"):
        from PIL import Image

        # Never pass strings to an image loader. Re-encoding removes EXIF,
        # thumbnails, comments and trailing data from untrusted attachments.
        try:
            with Image.open(io.BytesIO(data), formats=("JPEG",)) as image:
                w, h = image.size
                if max(w, h) <= 2048 and w * h <= 2_000_000:
                    target = io.BytesIO()
                    pixels = image.convert("RGB")
                    pixels.info.clear()
                    pixels.save(target, "JPEG", quality=94, subsampling=0)
                    return target.getvalue(), w, h
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
    return b"", 0, 0


def _frames(note: dict, pictures: dict) -> list[_Frame]:
    frames = []
    seen = set()
    for row in _list(note.get("frames"))[:20]:
        name = row.get("file") if isinstance(row, dict) else None
        if not isinstance(name, str) or not _FRAME.fullmatch(name) or name in seen:
            continue
        seen.add(name)
        data, w, h = _jpeg(pictures.get(name))
        caption = _line(row.get("caption"))[:400]
        if caption or data:
            frames.append(_Frame(name, _clock(row.get("start")), caption, data, w, h))
    return frames


def _blocks(note: dict, frames: list[_Frame], transcript: bool) -> Iterator[_Block]:
    title = _title(note.get("title")) or "视频笔记"
    yield _Block("title", title)
    site, url = _source(note)
    info = [site]
    if duration := number(note.get("duration")):
        info.append(_clock(duration))
    if timestamp := number(note.get("createdAt")):
        with suppress(OSError, ValueError, OverflowError):
            info.append(datetime.fromtimestamp(timestamp).strftime("%Y.%m.%d"))
    if source := _title(note.get("sourceTitle")):
        if source != title:
            info.append(source)
    yield _Block("info", "   /   ".join(info))
    if url:
        yield _Block("link", url)
    if tags := [tag for item in _list(note.get("tags")) if (tag := _line(item))]:
        yield _Block("tags", "   ·   ".join(tags))
    if summary := _text(note.get("summary")):
        yield _Block("section", "内容摘要")
        yield _Block("summary", summary)
    if points := [point for item in _list(note.get("points")) if (point := _text(item))]:
        yield _Block("section", "核心要点")
        for n, point in enumerate(points, 1):
            yield _Block("point", point, f"{n:02}")

    timing = note.get("timing", "exact")
    approx = "约 " if timing == "chunk" else ""
    chapters = [row for row in _list(note.get("chapters")) if isinstance(row, dict)]
    if chapters:
        yield _Block("section", "章节速览")
        for n, row in enumerate(chapters, 1):
            label = approx + _clock(row.get("start")) if timing != "none" or frames else ""
            yield _Block("chapter", _line(row.get("title")) or f"第 {n} 节", label)
            if body := _text(row.get("body")):
                yield _Block("body", body, label)
    if frames:
        yield _Block("frames")
    branches = [r for r in _list(note.get("mindmap")) if isinstance(r, dict) and _line(r.get("title"))]
    if branches:
        yield _Block("section", "思维导图")
        for branch in branches:
            yield _Block("branch", _line(branch["title"]))
            for child in _list(branch.get("children")):
                if text := _line(child):
                    yield _Block("child", text)
    if actions := [action for item in _list(note.get("actions")) if (action := _text(item))]:
        yield _Block("section", "行动清单")
        for action in actions:
            yield _Block("action", action)
    if memo := _text(note.get("memo")):
        yield _Block("section", "我的笔记")
        yield _Block("memo", memo)
    if warning := _text(note.get("warning")):
        yield _Block("warning", warning)
    if transcript:
        first = True
        for row in _list(note.get("segments")):
            if isinstance(row, dict) and (text := _text(row.get("text"))):
                if first:
                    yield _Block("section", "完整原文")
                    first = False
                label = approx + _clock(row.get("start")) if timing != "none" else ""
                yield _Block("transcript", text, label)


# These are literal text nodes even in renderers that parse raw HTML,
# reference-style images, fenced directives, math or inline links.
_ENTITIES = {ord(c): f"&#{ord(c)};" for c in "\\&<>*_~![](){}|#$^=+:"}
_ENTITIES[96] = "&#96;"


def _escape(value: str) -> str:
    value = value.translate(_ENTITIES)
    value = re.sub(r"(?im)^( *)-", r"\1&#45;", value)
    value = re.sub(r"(?m)^(\s*\d+)\.(?=\s)", r"\1&#46;", value)
    return re.sub(r"(?i)\bwww\.", "www&#46;", value)


def _write_text(path: Path, blocks, frames: list[_Frame], assets: Path | None, md: bool) -> None:
    def clean(value):
        return _escape(value).replace("\n", "  \n") if md else value

    with path.open("x", encoding="utf-8", newline="\n") as out:
        for kind, text, label in blocks:
            value = text if kind == "link" else clean(text)
            prefix = f"{label}  " if label else ""
            if kind == "title":
                line = ("# " if md else "") + value
            elif kind == "section":
                line = "\n" + ("## " if md else "") + value
            elif kind == "frames":
                out.write("\n" + ("## " if md else "") + "关键画面\n\n")
                for frame in frames:
                    if frame.data and assets:
                        out.write(f"![画面 {frame.time}]({assets.name}/{frame.name})\n\n")
                    out.write(f"{frame.time}  {clean(frame.caption)}".rstrip() + "\n\n")
                continue
            elif kind == "point":
                line = f"{int(label)}. {value}"
            elif kind == "chapter":
                line = ("### " if md else "") + prefix + value
            elif kind == "action":
                line = "- [ ] " + value
            elif kind == "branch":
                line = "- " + value
            elif kind == "child":
                line = "  - " + value
            elif kind == "transcript":
                line = prefix + value
            elif kind == "warning":
                line = ("> " if md else "") + "说明  " + value
            else:
                line = value
            out.write(line + ("\n" if kind in {"point", "action", "branch", "child"} else "\n\n"))


_INK, _BODY, _MUTED, _RULE = "#141f32", "#2c3545", "#576580", "#d8e0ed"
_LEFT = 48
_BOTTOM = 62


def _fonts() -> tuple[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont

    root = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts"
    choices = (
        (root / "msyh.ttc", root / "msyhbd.ttc"),
        (root / "Deng.ttf", root / "Dengb.ttf"),
        (root / "simsun.ttc", root / "simhei.ttf"),
        (Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"), None),
        (Path("/System/Library/Fonts/PingFang.ttc"), None),
    )
    regular, bold = "ReelInkBody", "ReelInkBold"
    if {regular, bold}.issubset(pdfmetrics.getRegisteredFontNames()):
        return regular, bold
    for primary, heavy in choices:
        if primary.is_absolute() and not str(primary).startswith("\\\\") and primary.is_file():
            try:
                font = TTFont(regular, str(primary), subfontIndex=0)
                strong = TTFont(bold, str(heavy if heavy and heavy.is_file() else primary), subfontIndex=0)
                pdfmetrics.registerFont(font)
                pdfmetrics.registerFont(strong)
                return regular, bold
            except Exception:
                continue
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    return "STSong-Light", "STSong-Light"


_OPEN = "（【《「『“‘〔("
_CLOSE = "，。；？！：、）》】」』”’〕…,.!?;:)"
_TOKENS = re.compile(r"[A-Za-z0-9_]{1,20}|[ \t]+|.")


class _PDF:
    """Render text with Canvas only. No paragraph markup, URLs or file-based images."""

    def __init__(self, path: Path, title: str, *, typeface: str, theme: str):
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen.canvas import Canvas

        self.regular, self.bold = _fonts()
        # Use only packaged resources, never a path from a transcript or AI response.
        graphite = theme == "graphite"
        mark = "graphite.png" if graphite else "mist.png"
        self.mark = ImageReader(io.BytesIO(Path(__file__).with_name(mark).read_bytes()))
        self.accent = "#484fa8" if graphite else "#2556c7"
        self.display = self.bold
        if typeface in ("rounded", "classic"):
            self.display, filename = (
                ("ReelInkRound", "rounded-heading.ttf")
                if typeface == "rounded"
                else ("ReelInkDisplay", "display.ttf")
            )
            if self.display not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(self.display, str(Path(__file__).with_name(filename))))
        self.measure = pdfmetrics.stringWidth
        self.glyphs = {
            font: getattr(pdfmetrics.getFont(font).face, "charWidths", {})
            for font in (self.regular, self.bold, self.display)
        }
        self.pdf = Canvas(str(path), pagesize=A4, pageCompression=1, initialFontName=self.regular)
        self.pdf.setAuthor("LiteSave")
        self.pdf.setCreator("LiteSave · 轻存")
        self.pdf.setTitle(title[:180])
        self.width = A4[0] - 2 * _LEFT
        self.top = A4[1] - 72
        self.title = title
        self.page = 0
        self.new_page()

    def heading(self, text):
        # Fall back for the entire heading if a user title needs characters not in the subset.
        return self.display if all(ord(c) in self.glyphs[self.display] for c in text) else self.bold

    def lines(self, text, width, font, size):
        glyphs = self.glyphs[font]
        if glyphs:
            # ReportLab's embedded TrueType subsets use BMP glyphs. Keep
            # unsupported characters readable in the original MD/TXT export.
            text = "".join(c for c in text if c in "\n\t" or ord(c) <= 65535 and ord(c) in glyphs)
        for para in text.splitlines():
            line = ""
            used = 0
            for match in _TOKENS.finditer(para.strip()):
                token = match[0].expandtabs(2)
                length = self.measure(token, font, size)
                if line and used + length > width:
                    carry = ""
                    if token in _CLOSE or line[-1] in _OPEN:
                        line, carry = line[:-1], line[-1]
                    if line.strip():
                        yield line.rstrip()
                    line, used = carry, self.measure(carry, font, size)
                if not line and token.isspace():
                    continue
                # A large Western word can exceed the full line in a title.
                if used + length > width and not token.isspace():
                    for ch in token:
                        length = self.measure(ch, font, size)
                        if used + length > width:
                            yield line
                            line, used = "", 0
                        line += ch
                        used += length
                else:
                    line += token
                    used += length
            if line.strip():
                yield line.rstrip()

    def draw(self, x, y, text, font, size, color):
        self.pdf.setFillColor(color)
        self.pdf.setFont(font, size)
        self.pdf.drawString(x, y, text)

    def new_page(self):
        c = self.pdf
        if self.page:
            c.showPage()
        self.page += 1
        self.y = self.top
        right = _LEFT + self.width
        # A small play mark and running title keep loose printed pages identifiable.
        y = self.top + 32
        c.drawImage(self.mark, _LEFT - 1, y - 6, 20, 20, mask="auto")
        self.draw(_LEFT + 24, y, "轻存", self.heading("轻存"), 12, _INK)
        self.draw(_LEFT + 54, y + 1, "LiteSave", self.bold, 10, _INK)
        self.draw(right - 38, y, "视频笔记", self.regular, 9.5, _MUTED)
        c.setStrokeColor(_RULE)
        c.setLineWidth(0.55)
        for level in (self.top + 16, 48):
            c.line(_LEFT, level, right, level)
        running = next(self.lines(self.title[:120], self.width - 75, self.regular, 8.5), "")
        if len(running) < len(self.title):
            running += "…"
        self.draw(_LEFT, 29, running, self.regular, 8.5, _MUTED)
        c.setFillColor(self.accent)
        c.setFont(self.bold, 9.5)
        c.drawRightString(right, 29, f"{self.page:02}")

    def reserve(self, height):
        if self.y - height < _BOTTOM and self.y < self.top:
            self.new_page()

    def section(self, name, keep=48, *, continued=False):
        self.reserve(47 + keep)
        if self.y < self.top:
            self.y -= 13
        if not continued:
            key = "section-" + str(self.section_number)
            self.section_number += 1
            self.pdf.bookmarkPage(key)
            self.pdf.addOutlineEntry(name, key, level=0)
        self.pdf.setFillColor(self.accent)
        self.pdf.roundRect(_LEFT, self.y - 16, 3, 14, 1.5, fill=1, stroke=0)
        self.draw(_LEFT + 11, self.y - 15, name, self.heading(name), 14.5, _INK)
        self.y -= 29

    def gallery(self, frames: list[_Frame]):
        from reportlab.lib.utils import ImageReader

        gap = 16
        width = self.width if len(frames) == 1 else (self.width - gap) / 2
        for offset in range(0, len(frames), 2):
            group = []
            for frame in frames[offset : offset + 2]:
                scale = min(width / frame.width, 226 / frame.height) if frame.data else 0
                captions = list(self.lines(frame.caption, width, self.regular, 9.5))
                group.append((frame, frame.width * scale, frame.height * scale, captions))
            height = max(item[2] for item in group)
            needed = height + 27 + 15 * max(len(item[3]) for item in group) + 13
            if not offset:
                self.section("关键画面", needed)
            elif self.y - needed < _BOTTOM:
                self.new_page()
                self.section("关键画面（续）", needed, continued=True)
            for i, (frame, w, h, captions) in enumerate(group):
                x = _LEFT + i * (width + gap)
                if frame.data:
                    image = ImageReader(io.BytesIO(frame.data))
                    self.pdf.drawImage(image, x + (width - w) / 2, self.y - (height + h) / 2, w, h)
                y = self.y - height - 15
                self.draw(x, y, frame.time, self.bold, 9.5, self.accent)
                for line in captions:
                    y -= 15
                    self.draw(x, y, line, self.regular, 9.5, _BODY)
            self.y -= needed

    def render(self, blocks, frames):
        self.section_number = 0
        # Each entry gives size, line height, space below, foreground and emphasis.
        styles = {
            "title": (24, 34, 6, _INK, True),
            "info": (9.5, 15, 1, _MUTED, False),
            "link": (9, 15, 2, _MUTED, False),
            "tags": (10, 17, 4, self.accent, True),
            "summary": (11.5, 20, 6, _BODY, False),
            "point": (11, 18.5, 5, _BODY, False),
            "chapter": (12, 20, 1, _INK, True),
            "body": (10.5, 18, 9, _BODY, False),
            "branch": (11, 19, 2, _INK, True),
            "child": (10.5, 17.5, 3, _BODY, False),
            "action": (11, 19, 4, _BODY, False),
            "memo": (11, 19, 6, _BODY, False),
            "warning": (9.5, 16, 5, _MUTED, False),
            "transcript": (10.5, 17.5, 5, _BODY, False),
        }
        section = ""
        for kind, text, label in blocks:
            if kind == "section":
                section = text
                self.section(text, keep=135 if text in {"完整原文", "思维导图"} else 48)
                continue
            if kind == "frames":
                section = ""
                self.gallery(frames)
                continue
            size, leading, after, color, strong = styles[kind]
            font = self.bold if strong else self.regular
            if kind == "title":
                font = self.heading(text)
            indent = {"point": 26, "child": 22, "action": 20}.get(kind, 69 if label else 0)
            for n, line in enumerate(self.lines(text, self.width - indent, font, size)):
                page = self.page
                self.reserve(leading * (2 if not n and kind in {"chapter", "branch"} else 1))
                if self.page != page and section and kind != "warning":
                    self.section(section + "（续）", continued=True)
                y = self.y - size
                if not n:
                    if label and kind != "body":
                        self.draw(_LEFT, y, label, self.bold, 9.5, self.accent)
                    if kind == "child":
                        self.pdf.setFillColor(self.accent)
                        self.pdf.circle(_LEFT + 9, y + 3.5, 1.75, fill=1, stroke=0)
                    if kind == "action":
                        self.pdf.setLineWidth(0.9)
                        self.pdf.setStrokeColor(self.accent)
                        self.pdf.roundRect(_LEFT + 1, y, 9, 9, 1.5, fill=0)
                self.draw(_LEFT + indent, y, line, font, size, color)
                self.y -= leading
            self.y -= after
        self.pdf.save()


def export_note(
    note: dict,
    *,
    directory: Path,
    kind: str,
    pictures: dict[str, bytes],
    transcript: bool = False,
    typeface: str = "rounded",
    theme: str = "mist",
) -> Path:
    """Atomically export one note under the selected local directory, without overwriting."""
    if kind not in ("pdf", "md", "txt"):
        raise MediaError("请选择 PDF、Markdown 或 TXT 格式。")
    try:
        directory = Path(directory)
        if (
            not directory.is_absolute()
            or str(directory).startswith(("\\\\", "//"))
            or ":" in str(directory)[len(directory.drive) :]
            or any(p.is_symlink() or p.is_junction() for p in (directory, *directory.parents))
        ):
            raise MediaError("请选择本机的导出目录。")
        directory.mkdir(parents=True, exist_ok=True)
        directory = directory.resolve(strict=True)
        title = _title(note.get("title")) or "视频笔记"
        stem = output_name(title, directory)
        frames = _frames(note, pictures if kind != "txt" else {})
        blocks = _blocks(note, frames, transcript)
        with tempfile.TemporaryDirectory(dir=directory, prefix=".vd-note-") as temp, ExitStack() as rollback:
            work = Path(temp)
            path = work / f"note.{kind}"
            assets = None
            if kind == "pdf":
                # TTFont subsets are global to reportlab. Avoid concurrent
                # mutation of the same font during different note exports.
                with _PDF_LOCK:
                    _PDF(path, title, typeface=typeface, theme=theme).render(blocks, frames)
            else:
                if kind == "md" and any(frame.data for frame in frames):
                    # mkdtemp creates a new directory exclusively even when two
                    # exports have the same title. Undo only files we created.
                    assets = Path(tempfile.mkdtemp(prefix="reelink-frames-", dir=directory))
                    rollback.callback(assets.rmdir)
                    for frame in frames:
                        if frame.data:
                            target = assets / frame.name
                            with target.open("xb") as handle:
                                rollback.callback(target.unlink, missing_ok=True)
                                handle.write(frame.data)
                _write_text(path, blocks, frames, assets, kind == "md")
            result = publish(path, directory, stem)
            rollback.pop_all()
            return result
    except MediaError:
        raise
    except OSError as exc:
        if exc.errno == 28:
            raise MediaError("磁盘空间不足，请更换保存位置。") from None
        raise MediaError("无法写入笔记，请检查保存目录和文件权限。") from None
    except Exception:
        raise MediaError("笔记导出失败，请检查内容或选择其他格式。") from None
