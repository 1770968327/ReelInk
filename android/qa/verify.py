"""Verify both release APKs, exclude QA code and archive a buildable source snapshot."""

from __future__ import annotations

import hashlib
import io
import json
import re
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build import ABI, CODE, JAVA, MODULES, ROOT, TOOLS, VERSION, digest, tool
from native import check_elf

DEST = ROOT / "release/android" / VERSION


def libraries(data):
    """Return ELF64 DT_NEEDED names without executing a target binary on the build host."""
    if not data.startswith(b"\x7fELF"):
        return set()
    (offset,) = struct.unpack_from("<Q", data, 32)
    stride, count = struct.unpack_from("<HH", data, 54)
    loads, entries = [], []
    for pos in range(offset, offset + stride * count, stride):
        kind, _, base, addr, _, size = struct.unpack_from("<IIQQQQ", data, pos)
        if kind == 1:
            loads.append((addr, addr + size, base))
        if kind == 2:
            for row in range(base, base + size, 16):
                ident, value = struct.unpack_from("<QQ", data, row)
                if not ident:
                    break
                entries.append((ident, value))
    names = [n for k, n in entries if k == 1]
    if not names:
        return set()
    table = next(v for k, v in entries if k == 5)
    begin = next(base + (table - off) for off, end, base in loads if off <= table < end)
    return {data[begin + n : data.index(b"\0", begin + n)].decode("ascii") for n in names}


def verify_runtime(archive, abi):
    """Simulate the three LD_LIBRARY_PATH directories declared in Engine.java."""
    needed = set()
    available = set()
    for name in archive.namelist():
        if name.startswith(f"lib/{abi}/"):
            available.add(Path(name).name)
            needed.update(libraries(archive.read(name)))
    with zipfile.ZipFile(io.BytesIO(archive.read("assets/runtime.zip"))) as runtime:
        links = json.loads(runtime.read("links.json"))
        for name in [*runtime.namelist(), *links]:
            if name.rsplit("/", 1)[0] in ("py/usr/lib", "ff/usr/lib"):
                available.add(Path(name).name)
            if name in links:
                assert (
                    name.rsplit("/", 1)[0] + "/" + links[name] in runtime.namelist()
                    or name.rsplit("/", 1)[0] + "/" + links[name] in links
                )
            else:
                needed.update(libraries(runtime.read(name)))
    # Android platform libraries. Require the media stack and all Python
    # extensions to have no unresolved, non-platform DT_NEEDED entries.
    for base in ("libpython3.12.so", "libavformat.so", "libavcodec.so", "libavutil.so"):
        assert any(file == base or file.startswith(base + ".") for file in available), base
    missing = needed - available - {"libc.so", "libdl.so", "libm.so"}
    assert not missing, (abi, sorted(missing))


def verify(apk, abi):
    report = subprocess.check_output(
        [tool(JAVA, "java"), "-jar", TOOLS / "lib/apksigner.jar", "verify", "--print-certs", apk],
        text=True,
        encoding="utf-8",
    )
    cert = re.search(r"certificate SHA-256 digest: ([0-9a-f]{64})", report)[1]
    subprocess.run([tool(TOOLS, "zipalign"), "-c", "-P", "16", "4", apk], check=True)
    pkg = subprocess.check_output([tool(TOOLS, "aapt"), "dump", "badging", apk]).decode("utf-8")
    assert f"name='app.reelink.mobile' versionCode='{CODE}' versionName='{VERSION}'" in pkg, pkg[:100]
    assert "application-label:'轻存'" in pkg and "application-label-en:'LiteSave'" in pkg
    assert "sdkVersion:'29'" in pkg and "targetSdkVersion:'35'" in pkg
    assert f"native-code: '{abi}'" in pkg
    assert "application-debuggable" not in pkg and "MANAGE_EXTERNAL_STORAGE" not in pkg
    with zipfile.ZipFile(apk) as z:
        assert z.testzip() is None
        assert len(z.namelist()) == len(set(z.namelist()))
        for dex in (n for n in z.namelist() if n.endswith(".dex")):
            assert b"app/reelink/mobile/Probe;" not in z.read(dex)
            assert b"test-mobile-fixture" not in z.read(dex)
        assert "assets/models.json" in z.namelist() and f"lib/{abi}/libwhisper.so" in z.namelist()
        speech = z.read(f"lib/{abi}/libwhisper.so").replace(b"\\", b"/")
        assert b"whisper.cpp/ggml/src/" in speech and b".build/android/whisper" not in speech
        assert not any("ggml-small" in s for s in z.namelist())
        for component in ("ScanActivity", "NoteSync", "Computer", "Notebook", "Wire", "StartupPanel"):
            assert ("app/reelink/mobile/" + component + ";").encode() in z.read("classes.dex")
        js = b"".join(
            z.read(x) for x in z.namelist() if x.startswith("assets/ui/assets/") and x.endswith(".js")
        )
        for op in (b"pc.ai.start", b"pc.ai.note", b"pc.publish", b"pc.cache", b"pc.change"):
            assert op in js, "Missing mobile interface action " + op.decode()
        assert b"app/reelink/mobile/CheckPC;" not in z.read("classes.dex")
        assert b"app/reelink/mobile/CheckCache;" not in z.read("classes.dex")
        assert b"app/reelink/mobile/CheckRenderer;" not in z.read("classes.dex")
        assert b"onRenderProcessGone" in z.read("classes.dex")
        assert b'type="module"' in z.read("assets/ui/index.html")
        cat = json.loads(z.read("assets/catalog.json"))
        assert cat["version"] == VERSION and cat["arch"] == abi
        elf = 0
        for name in z.namelist():
            assert not name.endswith((".p12", ".jks", ".keystore", ".dpapi", ".exe", ".sqlite3"))
            if name.startswith("lib/"):
                elf += check_elf(name, z.read(name), abi)
        for asset in ("runtime", "worker"):
            buf = z.read(f"assets/{asset}.zip")
            assert hashlib.sha256(buf).hexdigest() == cat[asset]
            with zipfile.ZipFile(io.BytesIO(buf)) as inner:
                assert inner.testzip() is None
                expected = {x.filename: x.file_size for x in inner.infolist() if not x.is_dir()}
                if "links.json" in expected:
                    expected.update(json.loads(inner.read("links.json")))
                index = z.read(f"assets/{asset}.files.json")
                assert len(index) <= 1048576 and json.loads(index) == expected
                assert "sitecustomize.py" not in inner.namelist() and "ink.mp4" not in inner.namelist()
                if asset == "worker":
                    assert "worker.py" in inner.namelist()
                    assert not any(p.endswith((".dll", ".exe", ".pyd")) for p in inner.namelist())
                for name in inner.namelist():
                    elf += check_elf(name, inner.read(name), abi)
        verify_runtime(z, abi)
        # All native objects from the pinned media AARs and rebuilt WebP
        # libraries must be present, plus the separately built Whisper CLI.
        manifest = ROOT / ".build/android/runtime" / abi / "manifest.json"
        assert elf == json.loads(manifest.read_text(encoding="utf8"))["elf"] + 1
    print(f"PASS v{VERSION} / {abi} / {elf} native objects / {apk.stat().st_size:,} bytes")
    return cert


def archive():
    files = {
        ROOT / x
        for x in (
            ".gitignore",
            "LICENSE",
            "package.json",
            "package-lock.json",
            "tsconfig.json",
            "src/model.ts",
            "src/ai.ts",
            "src-tauri/resources/components.json",
            "android/VERSION",
            "android/requirements.txt",
            "backend/ai_providers.py",
            "backend/ai_http.py",
            "backend/ai_cli.py",
        )
    }
    files.update(ROOT / "backend" / (module + ".py") for module in MODULES)
    for glob in (
        "android/*.py",
        "android/*.md",
        "android/*.ts",
        "android/*.json",
        "android/app/src/main/**/*.xml",
        "android/app/src/main/**/*.java",
        "android/web/*.html",
        "android/web/*.ts",
        "android/web/*.tsx",
        "android/web/*.css",
        "android/qa/*.py",
        "android/qa/*.mjs",
        "android/qa/java/**/*.java",
        "licenses/*.txt",
        "licenses/Brand-icons.json",
        "public/reelink/assets/icons/*",
        "public/reelink/brand/*.svg",
        "public/reelink/fonts/rounded-*.woff2",
    ):
        files.update(ROOT.glob(glob))
    target = DEST / f"LiteSave-Android-{VERSION}-source.zip"
    temp = target.with_suffix(".part")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=8) as out:
        for f in sorted(files):
            if f.resolve() != f.absolute() or not f.is_file() or f.name.startswith(".env"):
                raise ValueError(f)
            out.write(f, target.stem + "/" + f.relative_to(ROOT).as_posix())
    temp.replace(target)
    return target


if __name__ == "__main__":
    apks = [DEST / f"LiteSave-Android-{VERSION}-{abi}.apk" for abi in ABI]
    certs = {verify(apk, abi) for apk, abi in zip(apks, ABI, strict=True)}
    assert len(certs) == 1
    for path in DEST.parent.glob("*/signer.txt"):
        assert path.read_text(encoding="ascii").strip() in certs, "Signing key changed across releases"
    signer = DEST / "signer.txt"
    signer.write_text(next(iter(certs)) + "\n", encoding="ascii")
    outputs = [*apks, signer, archive()]
    (DEST / "SHA256SUMS.txt").write_text("".join(f"{digest(f)}  {f.name}\n" for f in outputs), encoding="ascii")
    print("PASS consistent signer, checksums and sanitized source snapshot")
