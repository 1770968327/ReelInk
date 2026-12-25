"""Check released files and install all add-ons into a fresh temporary data root."""

import hashlib
import json
import tempfile
import zipfile
from pathlib import Path

from client import Client
from verify_native import wait
from verify_package import ROOT


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def measure(root):
    files = [f for f in root.rglob("*") if f.is_file()]
    return sum(p.stat().st_size for p in files)


def verify():
    version = json.loads((ROOT / "package.json").read_text("utf-8"))["version"]
    dest = ROOT / "release" / version
    portable = dest / "portable/LiteSave"
    license_text = (ROOT / "LICENSE").read_bytes()
    assert license_text.startswith(b"MIT License")
    assert (portable / "LICENSE").read_bytes() == license_text
    for record in (dest / "SHA256SUMS.txt").read_text("ascii").splitlines():
        digest, name = record.split("  ", 1)
        path = (dest / name).resolve()
        assert path.is_relative_to(dest) and checksum(path) == digest, name
    print("Checksums passed")
    with zipfile.ZipFile(dest / "source" / f"LiteSave-{version}-source.zip") as source:
        assert source.testzip() is None
        assert source.read(f"LiteSave-{version}-source/LICENSE") == license_text
        paths = [Path(n) for n in source.namelist()]
        for rel in paths:
            assert not (
                {".build", "target", "data", "downloads", "node_modules", "runtime", "__pycache__"}
                & set(rel.parts)
            )
            assert ".sqlite" not in rel.name
            assert rel.suffix.lower() not in {".apk", ".jks", ".p12", ".keystore", ".dpapi", ".pfx", ".key"}
        for component in (
            "src-tauri/src/phone/mod.rs",
            "src-tauri/src/phone/identity.rs",
            "backend/phone_notes.py",
            "android/app/src/main/AndroidManifest.xml",
            "android/app/src/main/java/app/reelink/mobile/NoteSync.java",
            "android/build.py",
            "android/web/remoteAI.tsx",
            "tools/qa/verify_phone.py",
        ):
            assert source.read(f"LiteSave-{version}-source/{component}") == (ROOT / component).read_bytes()
        assert any("components.json" == p.name and "resources" in p.parts for p in paths)
        # A new machine must be able to rebuild the wizard without target/ or the test toolchain.
        wizard = {p.name for p in paths if p.parent.name == "installer" and p.parent.parent.name == "src-tauri"}
        expected = {"Cargo.toml", "Cargo.lock", "lib.rs", "paint.rs", "wizard.nsh", "art.mjs", "build.mjs"}
        assert expected <= wizard, expected - wizard
        print("Sources", len(paths))
    with zipfile.ZipFile(dest / "packages" / f"LiteSave-{version}-x64-portable.zip") as archive:
        assert archive.read("LiteSave/LICENSE") == license_text
        raw = 0
        for entry in archive.infolist():
            rel = Path(entry.filename)
            assert rel.parts[0] == "LiteSave" and not {"data", "downloads", "offline"} & set(rel.parts)
            local = portable.parent / rel
            with archive.open(entry) as stream:
                assert hashlib.file_digest(stream, "sha256").hexdigest() == checksum(local)
            raw += entry.file_size
        print("Portable bytes", raw)
    specs = json.loads((ROOT / "src-tauri/resources/components.json").read_text("utf-8"))
    with tempfile.TemporaryDirectory(prefix="LiteSave-offline-") as tmp:
        root = Path(tmp)
        data = root / "test"
        offline = root / "offline"
        offline.mkdir()
        with zipfile.ZipFile(dest / "offline" / f"LiteSave-{version}-x64-components.zip") as bundle:
            assert bundle.testzip() is None
            assert bundle.read("offline/LICENSE") == license_text
            for spec in specs:
                for asset in spec["assets"]:
                    assert Path(asset["name"]).name == asset["name"]
                    bundle.extract("offline/" + asset["name"], root)
        with Client(portable / "runtime", data) as rpc:
            rpc.ready()
            for spec in specs:
                key = spec["id"]
                rpc("component.install", id=key, folder=str(offline))
                result = wait(rpc, key)
                assert result["installed"] and not result["error"], result
                print(key, result["size"], "bytes")
        actual = measure(data / "components")
        assert actual == sum(f["size"] for s in specs for a in s["assets"] for f in a["files"])
        print("Fully installed bytes", raw + actual)
    print("PASS distribution")


if __name__ == "__main__":
    verify()
