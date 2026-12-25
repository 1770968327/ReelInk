"""Build a signed LiteSave APK with JDK 17 and Google's official Android SDK tools.

The staging tree is generated in .build/android. No developer files, account
data, desktop runtime or private signing keys are scanned for packaging.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import marshal
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import speech
from native import ABI, BUILD, JDK, ROOT, SDK, build_native, dependency, digest, tool

SRC = ROOT / "android"
MAIN = SRC / "app/src/main"
TOOLS = SDK / "build-tools/35.0.0"
PLATFORM = SDK / "platforms/android-35/android.jar"
JAVA = JDK / "bin"
VERSION = (SRC / "VERSION").read_text().strip()
MAJOR, MINOR, PATCH = map(int, VERSION.split("."))
CODE = MAJOR * 10000 + MINOR * 100 + PATCH
MODULES = """
__init__ demand douyin engine links media_assets media_bilibili media_files media_policy
service translator web_client web_source local ai_cli ai_http ai_media ai_notes ai_providers ai_worker local_speech
""".split()
PACKAGES = [
    "yt_dlp",
    "yt_dlp_ejs",
    "certifi",
    "requests",
    "urllib3",
    "idna",
    "charset_normalizer",
    "websockets",
]
NOTICES = """
975Yuan-OFL Nunito-OFL Lucide-ISC React-MIT ReactDOM-MIT Scheduler-MIT GPL-3.0
Python UI-components Tauri-Apache-2.0 Whisper-cpp-MIT Whisper-MIT Silero-VAD-MIT
""".split()


def run(*args, env=None):
    subprocess.run(list(map(str, args)), check=True, cwd=ROOT, env=env)


def file_index(archive: Path) -> bytes:
    """Record the exact installed sizes and symlink targets in an APK-signed asset."""
    with zipfile.ZipFile(archive) as z:
        entries = {f.filename: f.file_size for f in z.infolist() if not f.is_dir()}
        links = json.loads(z.read("links.json")) if "links.json" in entries else {}
        if not entries or entries.keys() & links.keys():
            raise ValueError("Invalid Android runtime manifest")
        for path in (*entries, *links):
            if path.startswith("/") or ".." in path.split("/") or "\\" in path:
                raise ValueError("Bad asset path")
        return json.dumps({**entries, **links}, separators=(",", ":"), sort_keys=True).encode()


def pack_worker(target, qa=False):
    """Include only pure Python/JS/data. Windows extensions cannot run on ART."""
    if (
        importlib.metadata.version("yt-dlp") != "2026.12.12"
        or importlib.metadata.version("yt-dlp-ejs") != "0.9.0"
    ):
        raise ValueError("Install pinned requirements from requirements.lock")
    packages = Path(importlib.metadata.distribution("yt-dlp").locate_file("")).resolve()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.write(SRC / "worker.py", "worker.py")
        z.write(SRC / "analysis.py", "analysis.py")
        if qa:
            z.write(SRC / "qa/sitecustomize.py", "sitecustomize.py")
            z.write(BUILD / "qa/ink.mp4", "ink.mp4")
        for module in MODULES:
            name = f"backend/{module}.py"
            z.write(ROOT / name, name)
        for package in PACKAGES:
            if not (packages / package).is_dir():
                raise FileNotFoundError(package)
            for f in sorted((packages / package).rglob("*")):
                if f.suffix in {".py", ".js", ".pem", ".json", ".txt"} and f.is_file() and not f.is_symlink():
                    rel = f.relative_to(packages).as_posix()
                    if sys.version_info[:2] == (3, 12) and f.suffix == ".py":
                        # CPython 3.12 cache, compiled with a portable, relative filename.
                        code = compile(f.read_bytes(), rel, "exec", dont_inherit=True)
                        z.writestr(rel + "c", importlib.util.MAGIC_NUMBER + bytes(12) + marshal.dumps(code))
                    else:
                        z.write(f, rel)


def key():
    password = os.environ.get("REELINK_STOREPASS")
    external = os.environ.get("REELINK_KEYSTORE")
    if external or password or os.name != "nt":
        if not password or not external:
            raise ValueError("Set REELINK_KEYSTORE and REELINK_STOREPASS")
        return Path(external).resolve(), password, os.environ.get("REELINK_KEY_ALIAS", "reelink")
    sys.path.insert(0, str(ROOT))
    from backend.ai_providers import protect, unprotect

    # Never rotate an existing identity as a side effect of an upgrade.
    directory = ROOT / ".toolchain/android-signing"
    directory.mkdir(parents=True, exist_ok=True)
    private = directory / "reelink.p12"
    sealed = directory / "password.dpapi"
    if not sealed.exists() and not private.exists():
        code = secrets.token_urlsafe(40)
        with sealed.open("x", encoding="ascii") as f:
            f.write(protect(code))
        run(
            tool(JAVA, "keytool"),
            "-genkeypair",
            "-alias",
            "reelink",
            "-keyalg",
            "RSA",
            "-keysize",
            "3072",
            "-validity",
            "12500",
            "-dname",
            "CN=ReelInk Android, O=ReelInk",
            "-storetype",
            "PKCS12",
            "-keystore",
            private,
            "-storepass:env",
            "REELINK_STOREPASS",
            "-noprompt",
            env={**os.environ, "REELINK_STOREPASS": code},
        )
    if not private.is_file() or not sealed.is_file():
        raise RuntimeError("Restore the matching signing files, do not replace the release key.")
    return private, unprotect(sealed.read_text(encoding="ascii")), "reelink"


def sign(assembled, apk):
    private, password, alias = key()
    signer = [tool(JAVA, "java"), "-jar", TOOLS / "lib/apksigner.jar"]
    run(
        *signer,
        "sign",
        "--ks",
        private,
        "--ks-key-alias",
        alias,
        "--ks-pass",
        "env:REELINK_STOREPASS",
        "--v4-signing-enabled",
        "false",
        "--out",
        apk,
        assembled,
        env={**os.environ, "REELINK_STOREPASS": password},
    )
    run(*signer, "verify", "--verbose", "--print-certs", apk)


def classes(stage, qa):
    gen = stage / "generated"
    obj = stage / "classes"
    dex = stage / "dex"
    for path in (gen, obj, dex):
        path.mkdir()
    aapt = tool(TOOLS, "aapt2")
    resources = stage / "res.zip"
    base = stage / "base.apk"
    run(aapt, "compile", "--dir", MAIN / "res", "-o", resources)
    manifest = MAIN / "AndroidManifest.xml"
    if qa:
        extra = '<instrumentation android:name=".Probe" android:targetPackage="app.reelink.mobile" />'
        template = manifest.read_text(encoding="utf-8")
        manifest = stage / "AndroidManifest.xml"
        manifest.write_text(template.replace("</manifest>", extra + "</manifest>"), encoding="utf-8")
    run(
        aapt,
        "link",
        "--manifest",
        manifest,
        "-I",
        PLATFORM,
        "--java",
        gen,
        "--version-name",
        VERSION,
        "--version-code",
        CODE,
        "--min-sdk-version",
        29,
        "--target-sdk-version",
        35,
        *(["--debug-mode"] if qa else []),
        "-o",
        base,
        resources,
    )
    (gen / "BuildInfo.java").write_text(
        f'package app.reelink.mobile;\nfinal class BuildInfo {{ static final String VERSION = "{VERSION}"; '
        f"static final boolean QA = {str(qa).lower()}; }}\n"
    )
    sources = [*sorted(gen.rglob("*.java")), *sorted((MAIN / "java").rglob("*.java"))]
    if qa:
        sources.extend(sorted((SRC / "qa/java").rglob("*.java")))
    qr = dependency(
        "zxing.jar",
        "https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.3/core-3.5.3.jar",
        "8d8064c1636fdaef7189dd9055c7d59950a8940a12f2293956446ec3c109fd82",
    )
    run(
        tool(JAVA, "javac"),
        "-encoding",
        "UTF-8",
        "-g:none",
        "-source",
        "17",
        "-target",
        "17",
        "-classpath",
        os.pathsep.join((str(PLATFORM), str(qr))),
        "-d",
        obj,
        *sources,
    )
    jar = stage / "app.jar"
    run(tool(JAVA, "jar"), "--create", "--file", jar, "-C", obj, ".")
    run(
        tool(JAVA, "java"),
        "-cp",
        TOOLS / "lib/d8.jar",
        "com.android.tools.r8.D8",
        "--release",
        "--min-api",
        29,
        "--lib",
        PLATFORM,
        "--output",
        dex,
        jar,
        qr,
    )
    return base, dex


def build(archs, qa=False, web=True):
    BUILD.mkdir(parents=True, exist_ok=True)
    if web:
        run(
            tool(Path(shutil.which("node")).parent, "node"),
            "node_modules/typescript/bin/tsc",
            "-p",
            "android/tsconfig.json",
        )
        run(
            tool(Path(shutil.which("node")).parent, "node"),
            "node_modules/vite/bin/vite.js",
            "build",
            "--config",
            "android/vite.config.ts",
        )
    ui = BUILD / "ui"
    if not (ui / "index.html").exists():
        raise ValueError("Build the mobile interface first")
    dest = BUILD / "qa" if qa else ROOT / "release/android" / VERSION
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        stage = Path(work)
        base, dex = classes(stage, qa)
        worker = stage / "worker.zip"
        if qa:
            ffmpeg = tool(ROOT / "tools/bin", "ffmpeg")
            run(
                ffmpeg,
                "-v",
                "error",
                "-nostdin",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=320x180:r=12:d=1.5",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=channel_layout=mono:sample_rate=16000",
                "-shortest",
                "-t",
                "1.5",
                "-c:v",
                "mpeg4",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                dest / "ink.mp4",
            )
        pack_worker(worker, qa)
        for abi in archs:
            native = build_native(abi)
            app = stage / f"{abi}.apk"
            shutil.copyfile(base, app)
            with zipfile.ZipFile(app, "a", zipfile.ZIP_DEFLATED, compresslevel=7) as z:
                for item in dex.glob("classes*.dex"):
                    z.write(item, item.name)
                for f in sorted(ui.rglob("*")):
                    if f.is_file() and f.suffix in {".css", ".js", ".html", ".woff2", ".svg", ".png"}:
                        z.write(f, "assets/ui/" + f.relative_to(ui).as_posix())
                for f in ("libpython.so", "libffmpeg.so", "libffprobe.so", "libqjs.so"):
                    z.write(native / f, f"lib/{abi}/{f}")
                z.write(speech.cli(abi), f"lib/{abi}/libwhisper.so")
                weights = speech.models()
                z.writestr("assets/models.json", json.dumps(weights))
                vad = weights["ggml-silero-v6.2.0.bin"]
                z.write(dependency(vad["name"], vad["url"], vad["sha256"]), "assets/" + vad["name"])
                z.write(native / "runtime.zip", "assets/runtime.zip", compress_type=zipfile.ZIP_STORED)
                z.write(worker, "assets/worker.zip", compress_type=zipfile.ZIP_STORED)
                z.writestr("assets/runtime.files.json", file_index(native / "runtime.zip"))
                z.writestr("assets/worker.files.json", file_index(worker))
                z.writestr(
                    "assets/catalog.json",
                    json.dumps(
                        {
                            "runtime": digest(native / "runtime.zip"),
                            "worker": digest(worker),
                            "arch": abi,
                            "version": VERSION,
                            "engine": importlib.metadata.version("yt-dlp"),
                        }
                    ),
                )
                z.write(ROOT / "LICENSE", "assets/licenses/LICENSE.txt")
                for notice in NOTICES:
                    z.write(ROOT / "licenses" / f"{notice}.txt", f"assets/licenses/{notice}.txt")
                z.write(SRC / "NOTICE.md", "assets/licenses/Android.txt")
                z.write(BUILD / "libwebp-1.6.0/COPYING", "assets/licenses/WebP.txt")
                z.write(BUILD / "libwebp-1.6.0/PATENTS", "assets/licenses/WebP-Patents.txt")
                for package in PACKAGES:
                    dist = importlib.metadata.distribution(package)
                    for part in dist.files or []:
                        if ".dist-info" in str(part) and part.name.lower().startswith(
                            ("licen", "copying", "notice")
                        ):
                            z.write(dist.locate_file(part), f"assets/licenses/{package}-{part.name}.txt")
            aligned = stage / "aligned.apk"
            run(tool(TOOLS, "zipalign"), "-f", "-P", "16", "4", app, aligned)
            apk = stage / f"LiteSave-Android-{VERSION}-{abi}{'-QA' if qa else ''}.apk"
            sign(aligned, apk)
            run(tool(TOOLS, "zipalign"), "-c", "-P", "16", "4", apk)
            final = dest / apk.name
            apk.replace(final)
            print(f"{final} ({final.stat().st_size / 2**20:.2f} MiB)")
    outputs = sorted(dest.glob(f"LiteSave-Android-{VERSION}-*.apk"))
    (dest / "SHA256SUMS.txt").write_text("".join(f"{digest(f)}  {f.name}\n" for f in outputs), encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--abi", choices=(*ABI, "both"), default="arm64-v8a")
    parser.add_argument(
        "--qa", action="store_true", help="Build a debuggable test-only artifact outside release/"
    )
    parser.add_argument("--reuse-ui", action="store_true")
    opts = parser.parse_args()
    build(ABI if opts.abi == "both" else [opts.abi], opts.qa, not opts.reuse_ui)
