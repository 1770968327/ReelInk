"""Collect notices for the exact locked frontend and Rust runtime dependencies."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from build_runtime import ROOT

DEST = ROOT / "licenses"


def collect_ui_licenses():
    """Include locked runtime package licenses and the Tailwind stylesheet license."""
    packages = json.loads((ROOT / "package-lock.json").read_text("utf-8"))["packages"]
    rows = ["LiteSave web interface", ""]
    texts = {}
    for path, package in sorted(packages.items()):
        if not path or (package.get("dev") and path != "node_modules/tailwindcss"):
            continue
        name = path.split("node_modules/")[-1]
        if name.startswith(("@types/", "@tauri-apps/", "@fontsource-variable/")) or name in {
            "csstype",
            "react",
            "react-dom",
            "scheduler",
        }:
            continue
        root = ROOT / path
        if root.resolve() != root or not root.is_relative_to(ROOT / "node_modules"):
            raise ValueError(f"Unexpected license source for {name}")
        files = sorted(
            f
            for f in root.iterdir()
            if f.name.lower().startswith(("license", "licence", "notice")) and f.is_file()
        )
        if not files:
            raise ValueError(f"Missing license for {name}")
        refs = []
        for f in files:
            notice = f.read_text(encoding="utf-8-sig").strip()
            refs.append(str(texts.setdefault(notice, len(texts) + 1)))
        rows.append(f"{name}  {package['version']}  {package.get('license', '')}  [{', '.join(refs)}]")
    for notice, i in texts.items():
        rows += ["", f"--------- {i} ---------", notice]
    (DEST / "UI-components.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")


def collect():
    files = {
        "node_modules/react/LICENSE": "React-MIT.txt",
        "node_modules/react-dom/LICENSE": "ReactDOM-MIT.txt",
        "node_modules/scheduler/LICENSE": "Scheduler-MIT.txt",
        "node_modules/@fontsource-variable/geist/LICENSE": "Geist-OFL.txt",
        "node_modules/@fontsource-variable/geist-mono/LICENSE": "Geist-Mono-OFL.txt",
        "node_modules/@tauri-apps/api/LICENSE-MIT": "Tauri-MIT.txt",
        "node_modules/@tauri-apps/api/LICENSE-APACHE-2.0": "Tauri-Apache-2.0.txt",
        "node_modules/@tauri-apps/plugin-dialog/LICENSE.spdx": "Tauri-dialog.spdx",
        "node_modules/@tauri-apps/plugin-clipboard-manager/LICENSE.spdx": "Tauri-clipboard.spdx",
        "public/reelink/assets/icons/icons-credits.json": "Brand-icons.json",
        "public/reelink/wallpapers/sources.md": "Wallpapers-Unsplash.md",
        "node_modules/lucide-react/LICENSE": "Lucide-ISC.txt",
        "src-tauri/runtime/LICENSE.txt": "Python.txt",
    }
    DEST.mkdir(exist_ok=True)
    collect_ui_licenses()
    for path, name in files.items():
        shutil.copyfile(ROOT / path, DEST / name)

    # Include the license notices packed with each crate. Never include build
    # cache locations, developer home directories or registry credentials.
    raw = subprocess.check_output(
        [
            "cargo",
            "metadata",
            "--locked",
            "--offline",
            "--format-version",
            "1",
            "--filter-platform",
            "x86_64-pc-windows-msvc",
            "--manifest-path",
            str(ROOT / "src-tauri" / "Cargo.toml"),
        ]
    )
    crates = json.loads(raw)["packages"]
    table = ["Rust components for Windows x64", ""]
    texts = {}
    for pkg in sorted(crates, key=lambda x: x["name"]):
        if pkg["name"] == "reelink":
            continue
        name = pkg["name"] + " " + pkg["version"]
        root = Path(pkg["manifest_path"]).parent
        paths = [
            f
            for f in root.iterdir()
            if f.name.lower().startswith(("license", "licence", "notice", "copying", "copyright"))
        ]
        if pkg.get("license_file"):
            paths.append(root / pkg["license_file"])
        refs = []
        for path in sorted(set(paths)):
            candidates = path.rglob("*") if path.is_dir() else [path]
            for f in candidates:
                if (
                    not f.is_file()
                    or not f.resolve().is_relative_to(root.resolve())
                    or f.stat().st_size > 500_000
                ):
                    continue
                notice = f.read_text(encoding="utf-8-sig", errors="replace").strip()
                if notice and "\0" not in notice:
                    refs.append(str(texts.setdefault(notice, len(texts) + 1)))
        table.append(
            f"{name}   {pkg.get('license', '')}   https://crates.io/crates/{pkg['name']}/{pkg['version']}   {', '.join(refs)}"
        )
    for notice, i in texts.items():
        table += ["", f"--------- {i} ---------", notice]
    # Keep generated tables stable across Windows and Unix checkouts.
    lines = (line.rstrip() for line in "\n".join(table).splitlines())
    (DEST / "Rust-components.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    ffmpeg = subprocess.check_output([ROOT / "tools/bin/ffmpeg.exe", "-version"], text=True, encoding="utf-8")
    (DEST / "FFmpeg-build.txt").write_text(ffmpeg, encoding="utf-8")
    print(
        "Included",
        len(crates) - 1,
        "crate notices and",
        len(files),
        "frontend, artwork and runtime license files",
    )


if __name__ == "__main__":
    collect()
