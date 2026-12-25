"""Build the two Android runtimes from pinned components, outside the source tree."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import stat
import struct
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build/android"
CACHE = BUILD / "downloads"
SDK = Path(os.environ.get("ANDROID_HOME", ROOT / ".toolchain/android/sdk")).resolve()
JDK = Path(os.environ.get("JAVA_HOME", ROOT / ".toolchain/android/jdk")).resolve()
MAVEN = "https://repo.maven.apache.org/maven2"
LIB = f"{MAVEN}/io/github/junkfood02/youtubedl-android"
ABI = ("arm64-v8a", "x86_64")
NATIVE = {
    "library.aar": (
        f"{LIB}/library/0.18.1/library-0.18.1.aar",
        "579b5fb480892b1abc2b218c2089699d52759cc8d7ba256bf876453f0365faef",
    ),
    "ffmpeg.aar": (
        f"{LIB}/ffmpeg/0.18.1/ffmpeg-0.18.1.aar",
        "0a87ffa6cf912b0fe76c1a99b9107f543ee2f247935fae2c71f0822eb7bc5f49",
    ),
    "libwebp-1.6.0.tar.gz": (
        "https://storage.googleapis.com/downloads.webmproject.org/releases/webp/libwebp-1.6.0.tar.gz",
        "e4ab7009bf0629fd11982d4c2aa83964cf244cffba7347ecd39019a9e38c4564",
    ),
}


def digest(p):
    with Path(p).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dependency(name, url, expected):
    CACHE.mkdir(parents=True, exist_ok=True)
    target = CACHE / name
    if not target.is_file():
        print(f"Fetching {name}", flush=True)
        temp = target.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=180) as response, temp.open("wb") as f:
            shutil.copyfileobj(response, f)
        if digest(temp) != expected:
            raise ValueError(f"Hash mismatch for {name}")
        temp.replace(target)
    if digest(target) != expected:
        raise ValueError(f"Hash mismatch for {name}")
    return target


def tool(path, name):
    return str(path / (name + (".exe" if os.name == "nt" else "")))


def webp(abi, tar):
    """The upstream WebP objects in the FFmpeg pack use only 4K PT_LOAD alignment."""
    src = BUILD / "libwebp-1.6.0"
    if not (src / "CMakeLists.txt").exists():
        with tarfile.open(tar) as archive:
            archive.extractall(BUILD, filter="data")
    work = BUILD / "webp" / abi
    ndk = SDK / "ndk" / "27.2.12479018"
    cm = SDK / "cmake/3.22.1/bin"
    cmake = tool(cm, "cmake")
    targets = ("webp", "webpmux", "webpdemux", "webpdecoder", "sharpyuv")
    if not all((work / f"lib{target}.so").is_file() for target in targets):
        options = (
            "ANIM_UTILS",
            "CWEBP",
            "DWEBP",
            "GIF2WEBP",
            "IMG2WEBP",
            "VWEBP",
            "WEBPINFO",
            "WEBPMUX",
            "EXTRAS",
        )
        subprocess.run(
            [
                cmake,
                "-G",
                "Ninja",
                "-S",
                src,
                "-B",
                work,
                f"-DCMAKE_MAKE_PROGRAM={tool(cm, 'ninja')}",
                f"-DCMAKE_TOOLCHAIN_FILE={ndk / 'build/cmake/android.toolchain.cmake'}",
                f"-DANDROID_ABI={abi}",
                "-DANDROID_PLATFORM=android-29",
                "-DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON",
                "-DCMAKE_SHARED_LINKER_FLAGS=-Wl,-z,max-page-size=16384 -Wl,-s",
                "-DBUILD_SHARED_LIBS=ON",
                "-DCMAKE_BUILD_TYPE=Release",
                "-DWEBP_BUILD_LIBWEBPMUX=ON",
                *[f"-DWEBP_BUILD_{x}=OFF" for x in options],
            ],
            check=True,
        )
        subprocess.run([cmake, "--build", work, "-j", "5"], check=True)
    return {f"lib{x}.so": (work / f"lib{x}.so").read_bytes() for x in targets}


def check_elf(name, data, abi):
    if not data.startswith(b"\x7fELF"):
        return 0
    if data[4:6] != b"\2\1" or struct.unpack_from("<H", data, 18)[0] != (183 if abi == "arm64-v8a" else 62):
        raise ValueError(f"ABI mismatch {name}")
    off = struct.unpack_from("<Q", data, 32)[0]
    stride, count = struct.unpack_from("<HH", data, 54)
    for start in range(off, off + stride * count, stride):
        if struct.unpack_from("<I", data, start)[0] == 1:
            load, virt = struct.unpack_from("<QQ", data, start + 8)
            if struct.unpack_from("<Q", data, start + 48)[0] < 16384 or (load - virt) % 16384:
                raise ValueError(f"Requires a 16K build: {name}")
    return 1


def build_native(abi):
    out = BUILD / "runtime" / abi
    out.mkdir(parents=True, exist_ok=True)
    meta = out / "manifest.json"
    if meta.is_file() and json.loads(meta.read_text())["script"] == digest(__file__):
        info = json.loads(meta.read_text())
        if all((out / k).is_file() and digest(out / k) == v for k, v in info["files"].items()):
            return out
    packs = {k: dependency(k, *v) for k, v in NATIVE.items()}
    patches = webp(abi, packs["libwebp-1.6.0.tar.gz"])
    symlinks = {}
    executables = []
    count = 0
    with zipfile.ZipFile(out / "runtime.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as runtime:
        for name, prefix in (("library.aar", "py"), ("ffmpeg.aar", "ff")):
            with zipfile.ZipFile(packs[name]) as aar:
                for entry in aar.infolist():
                    if entry.is_dir() or not entry.filename.startswith("jni/" + abi + "/"):
                        continue
                    filename = PurePosixPath(entry.filename).name
                    data = aar.read(entry)
                    if not filename.endswith(".zip.so"):
                        count += check_elf(filename, data, abi)
                        (out / filename).write_bytes(data)
                        executables.append(filename)
                        continue
                    with zipfile.ZipFile(io.BytesIO(data)) as archive:
                        for item in archive.infolist():
                            if item.is_dir():
                                continue
                            path = PurePosixPath(item.filename)
                            if path.is_absolute() or ".." in path.parts:
                                raise ValueError(path)
                            dest = f"{prefix}/{path}"
                            # Unused Linux camera, Cairo and DANE add-ons in the upstream
                            # distribution refer to optional libraries not shipped on Android.
                            if dest.startswith("ff/usr/lib/libv4l") or dest in {
                                "ff/usr/lib/v4l1compat.so",
                                "ff/usr/lib/v4l2convert.so",
                                "ff/usr/lib/libharfbuzz-cairo.so",
                                "ff/usr/lib/libgnutls-dane.so",
                            }:
                                continue
                            body = archive.read(item)
                            if stat.S_ISLNK(item.external_attr >> 16):
                                target = PurePosixPath(body.decode())
                                if target.is_absolute() or ".." in target.parts:
                                    raise ValueError(target)
                                symlinks[dest] = str(target)
                                continue
                            if prefix == "ff" and path.name in patches:
                                body = patches.pop(path.name)
                            count += check_elf(dest, body, abi)
                            runtime.writestr(dest, body)
        runtime.writestr("links.json", json.dumps(symlinks))
    if patches or set(executables) != {"libpython.so", "libffmpeg.so", "libffprobe.so", "libqjs.so"}:
        raise ValueError("Unexpected native layout")
    hashes = {k: digest(out / k) for k in executables + ["runtime.zip"]}
    meta.write_text(json.dumps({"script": digest(__file__), "files": hashes, "elf": count}, indent=2))
    print(f"{abi} • checked 16 KiB alignment of {count} ELF objects")
    return out


if __name__ == "__main__":
    for arch in ABI:
        build_native(arch)
