"""Bundle the isolated Python adapter. Optional tools are for offline packs and testing."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import marshal
import os
import shutil
import sys
import zipfile
from importlib.metadata import distribution
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "src-tauri" / "runtime"
CACHE = ROOT / ".build" / "downloads"
BIN = ROOT / "tools" / "bin"
SPEECH = BIN / "speech"
SPEECH_ASSETS = (
    (
        "whisper-b5907-win-x64.zip",
        "https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip",
        "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b",
    ),
    (
        "ggml-small-q5_1.bin",
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-small-q5_1.bin",
        "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb",
    ),
    (
        "ggml-silero-v6.2.0.bin",
        "https://huggingface.co/ggml-org/whisper-vad/resolve/9ffd54a1e1ee413ddf265af9913beaf518d1639b/ggml-silero-v6.2.0.bin",
        "2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987",
    ),
)
PACKAGES = """
brotli certifi cffi charset-normalizer curl-cffi idna mutagen packaging pycparser
pycryptodomex requests urllib3 websockets yt-dlp yt-dlp-ejs reportlab pillow
""".split()
ARTIFACTS = [
    (
        "https://github.com/denoland/deno/releases/download/v2.9.9/deno-x86_64-pc-windows-msvc.zip",
        "efdeb5d780faba02b4af2dddaaae6b360c188f97f0e43774df56e0240b7aeade",
    ),
    (
        "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-12-15-12-47/ffmpeg-n9.1-36-g6a99270c64-win64-lgpl-shared-9.1.zip",
        "4a4ab99b0c347f704b1fbe8da31b162f58c336dfd19e4b1a496f63496cad70a0",
    ),
]


def digest(path: Path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def copy(src: Path, dest: Path):
    dest.parent.mkdir(exist_ok=True, parents=True)
    if not dest.is_file() or digest(src) != digest(dest):
        shutil.copy2(src, dest)


def cached_asset(name, url, expected):
    """Use the current offline release before fetching a missing build input."""
    archive = CACHE / name
    if archive.resolve() != archive:
        raise RuntimeError("Unexpected media cache location")
    if archive.exists():
        if digest(archive) != expected:
            raise RuntimeError(f"SHA-256 mismatch for {name}")
        return archive
    version = json.loads((ROOT / "package.json").read_text("utf8"))["version"]
    pack = ROOT / "release" / version / "offline" / f"LiteSave-{version}-x64-components.zip"
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=CACHE) as work:
        partial = Path(work) / name
        member = "offline/" + name
        if pack.is_file():
            with zipfile.ZipFile(pack) as z:
                if member in z.namelist():
                    with z.open(member) as src, partial.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    if digest(partial) == expected:
                        partial.replace(archive)
                        return archive
        with urlopen(url, timeout=240) as src, partial.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        if digest(partial) != expected:
            raise RuntimeError(f"SHA-256 mismatch for {name}")
        partial.replace(archive)
    return archive


def speech_binaries():
    if SPEECH.resolve() != SPEECH:
        raise RuntimeError("Unexpected speech toolchain link")
    SPEECH.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    names = []
    for name, url, expected in SPEECH_ASSETS:
        archive = cached_asset(name, url, expected)
        if name.endswith(".bin"):
            names.append(name)
            if (SPEECH / name).resolve() != SPEECH / name:
                raise RuntimeError("Unexpected speech model link")
            copy(archive, SPEECH / name)
            continue
        with zipfile.ZipFile(archive) as z:
            for member in z.namelist():
                filename = Path(member).name
                if filename in ("whisper-cli.exe", "whisper.dll") or (
                    filename.startswith("ggml") and filename.endswith(".dll")
                ):
                    dest = SPEECH / filename
                    if dest.resolve() != dest:
                        raise RuntimeError("Unexpected speech binary link")
                    names.append(filename)
                    data = z.read(member)
                    if not dest.is_file() or digest(dest) != hashlib.sha256(data).hexdigest():
                        dest.write_bytes(data)
    return names


def binaries():
    BIN.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    for url, expected in ARTIFACTS:
        archive = cached_asset(url.rsplit("/", 1)[-1], url, expected)
        with zipfile.ZipFile(archive) as z:
            for member in z.namelist():
                name = Path(member).name
                if name == "LICENSE.txt":
                    (ROOT / "licenses" / "FFmpeg-LGPL-3.txt").write_bytes(z.read(member))
                if name.lower().endswith((".exe", ".dll")) and name != "ffplay.exe":
                    target = BIN / name
                    if target.resolve() != target:
                        raise RuntimeError("Unexpected link in media toolchain")
                    if target.is_file():
                        with z.open(member) as src:
                            if digest(target) == hashlib.file_digest(src, "sha256").hexdigest():
                                continue
                    with z.open(member) as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst)


def bundle(*, fresh=False):
    if os.name != "nt" or sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
        raise SystemExit("Build with 64-bit CPython 3.12 on Windows")
    base = Path(sys.base_prefix)
    dest = DEST
    if dest.resolve() != ROOT / "src-tauri" / "runtime" or dest.is_junction() or dest.is_symlink():
        raise RuntimeError("Invalid staging directory")
    if fresh and dest.exists():
        if not (dest / "versions.json").exists() or not (dest / "python312._pth").is_file():
            raise RuntimeError("Refusing to clean a folder not generated by build_runtime.py")
        shutil.rmtree(dest)
    dest.mkdir(exist_ok=True, parents=True)
    for name in [
        "python.exe",
        "python312.dll",
        "python3.dll",
        "vcruntime140.dll",
        "vcruntime140_1.dll",
        "LICENSE.txt",
    ]:
        copy(base / name, dest / name)
    for f in (base / "DLLs").iterdir():
        if f.suffix.lower() in (".dll", ".pyd") and not f.name.startswith(("_test", "_tkinter", "tk8", "tcl")):
            copy(f, dest / "DLLs" / f.name)
    with zipfile.ZipFile(dest / "python312.zip", "w", zipfile.ZIP_DEFLATED) as stdlib:
        for f in (base / "Lib").rglob("*.py"):
            rel = f.relative_to(base / "Lib")
            if set(rel.parts) & {
                "site-packages",
                "__pycache__",
                "test",
                "tests",
                "turtledemo",
                "idlelib",
                "ensurepip",
                "tkinter",
            }:
                continue
            # Standalone zipimport cannot cache compiled sources. Ship portable,
            # deterministic timestamp bytecode with a relative filename instead.
            code = compile(f.read_bytes(), rel.as_posix(), "exec", dont_inherit=True)
            bytecode = importlib.util.MAGIC_NUMBER + bytes(12) + marshal.dumps(code)
            stdlib.writestr(rel.with_suffix(".pyc").as_posix(), bytecode)
    (dest / "python312._pth").write_text("python312.zip\nDLLs\npackages\n.\n", encoding="ascii")
    packages = {}
    for p in PACKAGES:
        info = distribution(p)
        packages[p] = info.version
        for rel in info.files or []:
            if (
                rel.is_absolute()
                or ".." in rel.parts
                or rel.suffix == ".pyc"
                or set(rel.parts) & {"__pycache__", "SelfTest", "tests"}
            ):
                continue
            src = Path(info.locate_file(rel))
            if src.is_file():
                copy(src, dest / "packages" / rel)
    (dest / "versions.json").write_text(json.dumps(packages, indent=2), encoding="utf-8")
    for src in (ROOT / "backend").glob("*.py"):
        copy(src, dest / "backend" / src.name)
    for name in ("mist.png", "graphite.png", "display.ttf", "rounded-heading.ttf"):
        copy(ROOT / "backend" / name, dest / "backend" / name)
    print("Runtime staged", dest, packages)


if __name__ == "__main__":
    if "--tools-only" in sys.argv:
        binaries()
        speech_binaries()
    else:
        bundle(fresh="--fresh" in sys.argv)
