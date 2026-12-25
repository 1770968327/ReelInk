"""Build and verify the two Windows x64 packages and source archive."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from build_runtime import CACHE, ROOT, copy, digest
from notices import collect
from qa.verify_package import verify

CONFIG = json.loads((ROOT / "src-tauri/tauri.conf.json").read_text("utf-8"))
VERSION = CONFIG["version"]
TARGET = ROOT / "src-tauri/target/release"
OUT = ROOT / "release" / VERSION
PORTABLE = OUT / "portable" / "LiteSave"
SETUP = OUT / "packages" / f"LiteSave-{VERSION}-x64-setup.exe"
ARCHIVE = OUT / "packages" / f"LiteSave-{VERSION}-x64-portable.zip"
SOURCE = OUT / "source" / f"LiteSave-{VERSION}-source.zip"
OFFLINE = OUT / "offline" / f"LiteSave-{VERSION}-x64-components.zip"


def build():
    subprocess.run(
        [sys.executable, "-X", "utf8", "tools/build_runtime.py", "--tools-only"], cwd=ROOT, check=True
    )
    subprocess.run(
        [
            "cargo",
            "build",
            "--locked",
            "--release",
            "--manifest-path",
            "src-tauri/Cargo.toml",
            "--example",
            "reelink_rpc",
        ],
        cwd=ROOT,
        check=True,
    )
    subprocess.run([sys.executable, "-X", "utf8", "tools/build_runtime.py", "--fresh"], cwd=ROOT, check=True)
    collect()
    subprocess.run(
        ["node", "node_modules/@tauri-apps/cli/tauri.js", "build", "--ci", "--bundles", "nsis"],
        cwd=ROOT,
        check=True,
    )


def source_archive(staging: Path):
    """Collect only project sources. Never recurse into runtime, output or user data."""
    paths = set()
    for pattern in (
        ".gitignore",
        ".prettierrc.json",
        "components.json",
        "README.md",
        "LICENSE",
        "index.html",
        "package.json",
        "package-lock.json",
        "tsconfig.json",
        "vite.config.ts",
        "pyproject.toml",
        "pytest.ini",
        "requirements.lock",
        "requirements.txt",
        "requirements-dev.txt",
        "src/**/*.tsx",
        "src/**/*.ts",
        "src/**/*.css",
        "android/VERSION",
        "android/requirements.txt",
        "android/*.ts",
        "android/*.py",
        "android/*.md",
        "android/*.json",
        "android/app/src/main/**/*.xml",
        "android/app/src/main/**/*.java",
        "android/web/*.html",
        "android/web/*.css",
        "android/web/*.tsx",
        "android/web/*.ts",
        "android/qa/*.py",
        "android/qa/*.mjs",
        "android/qa/java/**/*.java",
        "backend/mist.png",
        "backend/graphite.png",
        "backend/display.ttf",
        "backend/rounded-heading.ttf",
        "backend/*.py",
        "tests/*.py",
        "tools/*.py",
        "tools/qa/*.py",
        "tools/qa/*.mjs",
        "tools/qa/*.ps1",
        "src-tauri/resources/components.json",
        "src-tauri/examples/*.rs",
        "src-tauri/installer/*.rs",
        "src-tauri/installer/*.nsh",
        "src-tauri/installer/*.mjs",
        "src-tauri/installer/Cargo.toml",
        "src-tauri/installer/Cargo.lock",
        "release/README.md",
        "src-tauri/build.rs",
        "src-tauri/Cargo.toml",
        "src-tauri/Cargo.lock",
        "src-tauri/tauri.conf.json",
        "src-tauri/capabilities/*.json",
        "src-tauri/src/*.rs",
        "src-tauri/src/phone/*.rs",
        "src-tauri/icons/*.ico",
        "src-tauri/icons/*.png",
        "src-tauri/icons/*.icns",
        "public/reelink/brand/*.svg",
        "public/reelink/brand/*.png",
        "public/reelink/fonts/*.woff2",
        "public/reelink/wallpapers/*.webp",
        "public/reelink/wallpapers/*.md",
        "public/reelink/assets/icons/*.svg",
        "public/reelink/assets/icons/icons-credits.json",
        "licenses/*.txt",
        "licenses/*.json",
        "licenses/*.spdx",
        "licenses/Wallpapers-Unsplash.md",
        "docs/使用说明.txt",
        "docs/*.md",
        "docs/screenshots/*.png",
        "docs/benchmarks/*.json",
        "docs/design/*.md",
        "docs/examples/*.pdf",
        "docs/brand/品牌素材.md",
    ):
        paths.update(ROOT.glob(pattern))
    temporary = staging / SOURCE.name
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for file in sorted(paths):
            if not file.is_file() or file.resolve() != file:
                raise RuntimeError(f"Unexpected source path: {file}")
            archive.write(file, f"{SOURCE.stem}/{file.relative_to(ROOT).as_posix()}")
    with zipfile.ZipFile(temporary) as archive:
        assert archive.testzip() is None
    temporary.replace(SOURCE)


def offline_archive(staging: Path):
    manifest = ROOT / "src-tauri/resources/components.json"
    file = staging / OFFLINE.name
    with zipfile.ZipFile(file, "w", zipfile.ZIP_STORED) as archive:
        for component in json.loads(manifest.read_text("utf-8")):
            for asset in component["assets"]:
                source = CACHE / asset["name"]
                if source.stat().st_size != asset["size"] or digest(source) != asset["sha256"]:
                    raise ValueError(f"Component hash mismatch: {source.name}")
                archive.write(source, "offline/" + source.name)
        archive.write(manifest, "offline/components.json")
        archive.write(ROOT / "LICENSE", "offline/LICENSE")
        for license_file in (ROOT / "licenses").glob("*.txt"):
            archive.write(license_file, "offline/licenses/" + license_file.name)
    with zipfile.ZipFile(file) as archive:
        assert archive.testzip() is None
    file.replace(OFFLINE)


def hashes():
    products = [SETUP, ARCHIVE, PORTABLE / "LiteSave.exe", SOURCE, OFFLINE]
    (OUT / "SHA256SUMS.txt").write_text(
        "".join(f"{digest(p)}  {p.relative_to(OUT).as_posix()}\n" for p in products), encoding="ascii"
    )
    for p in products:
        print(p.relative_to(OUT), round(p.stat().st_size / 1048576, 2), "MiB")


def package(source_only=False):
    for path in (OUT, PORTABLE, SETUP, ARCHIVE, SOURCE, OFFLINE):
        if path.resolve() != path or not path.is_relative_to(ROOT / "release"):
            raise RuntimeError("Unexpected output location")
        path.parent.mkdir(exist_ok=True, parents=True)
    if source_only:
        with tempfile.TemporaryDirectory(dir=OUT) as temp:
            source_archive(Path(temp))
        hashes()
        return
    # The staging directory contains only build outputs, never an existing
    # portable user's preferences, credentials, downloaded media or queue.
    with tempfile.TemporaryDirectory(dir=OUT, prefix="staging-") as temp:
        staging = Path(temp) / "LiteSave"
        staging.mkdir()
        copy(TARGET / "LiteSave.exe", staging / "LiteSave.exe")
        copy(ROOT / "LICENSE", staging / "LICENSE")
        copy(ROOT / "docs/使用说明.txt", staging / "使用说明.txt")
        (staging / "portable.flag").write_text("LiteSave portable mode\n", encoding="ascii")
        for src in (ROOT / "src-tauri/runtime", ROOT / "licenses"):
            shutil.copytree(src, staging / src.name)
        verify(staging)
        # Exercise the packaged worker with a temporary loopback fixture before
        # exposing a release. No real model, credentials or user data are needed.
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                "tools/qa/verify_ai.py",
                "--runtime",
                str(staging / "runtime"),
            ],
            cwd=ROOT,
            check=True,
        )
        bundle = TARGET / "bundle/nsis" / f"LiteSave_{VERSION}_x64-setup.exe"
        assert bundle.stat().st_size > 12_000_000
        copy(bundle, SETUP)
        temporary = Path(temp) / ARCHIVE.name
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for file in sorted(staging.rglob("*")):
                if file.is_file():
                    archive.write(file, file.relative_to(staging.parent).as_posix())
        with zipfile.ZipFile(temporary) as archive:
            assert archive.testzip() is None
        temporary.replace(ARCHIVE)
        source_archive(Path(temp))
        offline_archive(Path(temp))
        for source in staging.rglob("*"):
            if source.is_file():
                target = PORTABLE / source.relative_to(staging)
                if target.resolve() != target:
                    raise RuntimeError(f"Unexpected link in output folder: {target.name}")
                copy(source, target)
    hashes()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--package-only",
        action="store_true",
        help="Package a clean Tauri release built from this same checkout",
    )
    parser.add_argument(
        "--source-only", action="store_true", help="Refresh documents, source archive and checksums"
    )
    args = parser.parse_args()
    if not (args.package_only or args.source_only):
        build()
    package(args.source_only)
