"""Check the complete signed Android 1.0–1.3 upgrade path without installing apps."""

import hashlib
import io
import json
import os
import re
import subprocess
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".toolchain/android"
TOOLS = Path(os.environ.get("ANDROID_HOME", LOCAL / "sdk")) / "build-tools/35.0.0"
JAVA = Path(os.environ.get("JAVA_HOME", LOCAL / "jdk")) / "bin"
EXT = ".exe" if os.name == "nt" else ""
MOBILE = ROOT / "release/android"
ABIS = ("arm64-v8a", "x86_64")
RELEASES = ("1.0.0", "1.1.0", "1.2.0", "1.3.0", "1.3.1")
PRIVATE = {".p12", ".jks", ".keystore", ".dpapi", ".pfx", ".key", ".apk", ".sqlite", ".db", ".log"}


def output(*args):
    return subprocess.check_output(args, encoding="utf-8", errors="replace")


def verify_manifest(folder, expected):
    listed = {}
    for line in (folder / "SHA256SUMS.txt").read_text("ascii").splitlines():
        digest, filename = line.split("  ", 1)
        assert filename in expected and filename not in listed, filename
        with (folder / filename).open("rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == digest, filename
        listed[filename] = digest
    assert set(listed) == expected


def verify_source(path, version):
    base = path.stem + "/"
    with ZipFile(path) as src:
        assert src.testzip() is None
        for entry in src.namelist():
            rel = PurePosixPath(entry)
            assert entry.startswith(base) and ".." not in rel.parts and "\\" not in entry, entry
            assert rel.suffix.lower() not in PRIVATE and not rel.name.startswith(".env"), entry
            assert not set(rel.parts).intersection({".toolchain", ".build", "node_modules", "data"})
        assert src.read(base + "android/VERSION").decode().strip() == version
        package = base + "android/app/src/main/java/app/reelink/mobile/"
        assert b"releaseSlot(" in src.read(package + "Ink.java")
        assert b"app.reelink.mobile" in src.read(base + "android/app/src/main/AndroidManifest.xml")
        assert b"mediaProxy(" in src.read(package + "Engine.java")
        assert b"cursor.getString(0)" in src.read(package + "Media.java")
        return {
            "worker.py": src.read(base + "android/worker.py"),
            "backend/web_source.py": src.read(base + "backend/web_source.py"),
        }


def verify_apk(apk, abi, version, code, signer, worker):
    cert = output(
        JAVA / ("java" + EXT), "-jar", TOOLS / "lib/apksigner.jar", "verify", "-v", "--print-certs", apk
    )
    assert "Verified using v3 scheme (APK Signature Scheme v3): true" in cert
    assert re.findall(r"certificate SHA-256 digest: ([0-9a-f]{64})", cert) == [signer]
    output(TOOLS / ("zipalign" + EXT), "-c", "-P", "16", "4", apk)
    info = output(TOOLS / ("aapt" + EXT), "dump", "badging", apk)
    assert f"name='app.reelink.mobile' versionCode='{code}' versionName='{version}'" in info
    assert "sdkVersion:'29'" in info and "targetSdkVersion:'35'" in info
    assert f"native-code: '{abi}'" in info and "application-debuggable" not in info
    assert "MANAGE_EXTERNAL_STORAGE" not in info and "RECORD_AUDIO" not in info
    with ZipFile(apk) as z:
        assert z.testzip() is None
        assert b"app/reelink/mobile/StartupPanel;" in z.read("classes.dex")
        assert b"onRenderProcessGone" in z.read("classes.dex")
        speech = f"lib/{abi}/libwhisper.so"
        if version != "1.0.0":
            executable = z.read(speech)
            assert b"whisper.cpp/ggml/src/" in executable
            assert b".build/android/whisper" not in executable.replace(b"\\", b"/")
        else:
            assert speech not in z.namelist()
        assert len(z.namelist()) == len(set(z.namelist()))
        for name in z.namelist():
            assert PurePosixPath(name).suffix.lower() not in PRIVATE, name
            if name.endswith(".dex"):
                code_bytes = z.read(name)
                assert b"developer.mozilla.org/shared-assets/videos/flower.mp4" not in code_bytes
                for probe in ("Probe", "CheckAI", "CheckPC", "CheckRenderer", "CheckCache"):
                    assert f"app/reelink/mobile/{probe};".encode() not in code_bytes
        catalog = json.loads(z.read("assets/catalog.json"))
        assert catalog["version"] == version and catalog["arch"] == abi
        for component in ("worker", "runtime"):
            data = z.read(f"assets/{component}.zip")
            assert hashlib.sha256(data).hexdigest() == catalog[component]
            with ZipFile(io.BytesIO(data)) as inner:
                inventory = {x.filename: x.file_size for x in inner.infolist() if not x.is_dir()}
                if "links.json" in inventory:
                    inventory.update(json.loads(inner.read("links.json")))
                index = z.read(f"assets/{component}.files.json")
                assert len(index) <= 1048576 and json.loads(index) == inventory
                if component == "worker":
                    for rel, content in worker.items():
                        assert inner.read(rel) == content, rel
                    assert not {"sitecustomize.py", "ink.mp4"}.intersection(inner.namelist())
        return {n: hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist() if n.startswith("assets/ui/")}


def main():
    signers = set()
    previous = -1
    for version in RELEASES:
        major, minor, patch = map(int, version.split("."))
        code = major * 10000 + minor * 100 + patch
        assert code > previous
        previous = code
        folder = MOBILE / version
        # Earlier releases retain the original filenames in their signed build archives.
        manifest = (folder / "SHA256SUMS.txt").read_text("ascii")
        product = "LiteSave" if f"  LiteSave-Android-{version}-" in manifest else "ReelInk"
        prefix = f"{product}-Android-{version}-"
        source = folder / (prefix + "source.zip")
        names = {prefix + abi + ".apk" for abi in ABIS}
        verify_manifest(folder, {"signer.txt", source.name, *names})
        worker = verify_source(source, version)
        signer = (folder / "signer.txt").read_text("ascii").strip()
        signers.add(signer)
        ui = []
        for abi in ABIS:
            apk = folder / (prefix + abi + ".apk")
            ui.append(verify_apk(apk, abi, version, code, signer, worker))
            print(f"PASS {apk.name}  {apk.stat().st_size / 2**20:.2f} MiB  versionCode={code}")
        assert ui[0] and ui[0] == ui[1]
    assert len(signers) == 1
    print(f"PASS {len(RELEASES)} versions, one signing identity, version and architecture checks")


if __name__ == "__main__":
    main()
