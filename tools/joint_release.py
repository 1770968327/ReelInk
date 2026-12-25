# /// script
# requires-python = ">=3.12"
# dependencies = ["Markdown==3.8.2"]
# ///
"""Build the optional Windows + Android bundle and a flat GitHub Release checksum list."""

import base64
import hashlib
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from markdown import markdown

ROOT = Path(__file__).resolve().parents[1]
WIN = json.loads((ROOT / "package.json").read_text("utf-8"))["version"]
ANDROID = (ROOT / "android/VERSION").read_text("ascii").strip()
DESKTOP = ROOT / "release" / WIN
MOBILE = ROOT / "release/android" / ANDROID
OUT = DESKTOP / "joint"
NAME = f"LiteSave-Windows-{WIN}-Android-{ANDROID}.zip"
GUIDE = "安装与配对.html"
STYLE = """
* {box-sizing:border-box}
body {max-width:880px; margin:auto; padding:clamp(16px,4vw,44px); color:#14294c; font:16px/1.8
      "Segoe UI","Microsoft YaHei",sans-serif; overflow-wrap:anywhere}
h1 {font-size:clamp(25px,5vw,38px); margin:0 0 8px; letter-spacing:.02em}
h2 {font-size:22px; margin:2em 0 .6em; padding-top:1em; border-top:1px solid #d5dfee}
a {color:#154acc; text-underline-offset:4px}
table {width:100%; font-size:.94em; border-collapse:collapse; margin:1.4em 0}
th,td {padding:.65em; vertical-align:top; text-align:left; border-bottom:1px solid #d5dfee}
th {background:#f0f5ff}
td:first-child {width:26%}
li {margin:.5em 0}
ul,ol {padding-left:1.4em}
li::marker {color:#2459e0; font-weight:600}
code {background:#eff4fa; padding:.15em .3em; border-radius:4px}
p[align] {margin:24px 0; padding:12px 2px; background:#f6f8fc; border-radius:14px}
img {vertical-align:middle; border-radius:9px; border:1px solid #dae3f2; max-width:100%}
@media(max-width:600px){
  p[align] img {display:block; margin:12px auto; width:min(90%,360px)}
  table {font-size:14px}
}
@media print {h2 {break-after:avoid} p[align],tr {break-inside:avoid}}
"""


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified(folder, rel):
    file = folder / rel
    entries = (folder / "SHA256SUMS.txt").read_text("ascii").splitlines()
    if file.resolve() != file or f"{digest(file)}  {rel}" not in entries:
        raise ValueError(f"Not a verified distribution file: {rel}")
    return file


def offline_guide():
    source = (ROOT / "docs/Pairing.md").read_text("utf-8")

    def embed(match):
        path = ROOT / "docs/screenshots" / match[1]
        if path.resolve() != path:
            raise ValueError("Unexpected screenshot path")
        return 'src="data:image/png;base64,' + base64.b64encode(path.read_bytes()).decode("ascii") + '"'

    body = markdown(source, extensions=["tables"])
    body = re.sub(r'src="screenshots/([a-z0-9-]+\.png)"', embed, body)
    if 'src="screenshots/' in body or f"Android {ANDROID}" not in body or f"Windows {WIN}" not in body:
        raise ValueError("Update the illustrated guide before packaging")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>轻存 · 安装与配对</title><style>{STYLE}</style></head>
<body><main>{body}</main></body></html>""".encode()


def build():
    installer = verified(DESKTOP, f"packages/LiteSave-{WIN}-x64-setup.exe")
    apk = verified(MOBILE, f"LiteSave-Android-{ANDROID}-arm64-v8a.apk")
    cert = verified(MOBILE, "signer.txt")
    assets = [
        installer,
        verified(DESKTOP, f"packages/LiteSave-{WIN}-x64-portable.zip"),
        verified(DESKTOP, f"offline/LiteSave-{WIN}-x64-components.zip"),
        verified(DESKTOP, f"source/LiteSave-{WIN}-source.zip"),
        apk,
        verified(MOBILE, f"LiteSave-Android-{ANDROID}-x86_64.apk"),
        verified(MOBILE, f"LiteSave-Android-{ANDROID}-source.zip"),
        cert,
    ]
    files = {GUIDE: offline_guide(), "LICENSE": (ROOT / "LICENSE").read_bytes()}
    for path in (apk, installer, cert):
        files[path.name] = path.read_bytes()
    files["SHA256SUMS.txt"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()
    ).encode("utf-8")
    if OUT.resolve() != OUT:
        raise ValueError("Unexpected destination")
    OUT.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=OUT) as tmp:
        bundle = Path(tmp) / NAME
        with ZipFile(bundle, "w") as archive:
            for name, data in files.items():
                archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED, compresslevel=6)
        with ZipFile(bundle) as archive:
            if archive.namelist() != list(files) or any(archive.read(k) != v for k, v in files.items()):
                raise ValueError("Invalid bundle contents")
        sums = Path(tmp) / "SHA256SUMS.txt"
        sums.write_text(
            "".join(f"{digest(p)}  {p.name}\n" for p in [*assets, bundle]), encoding="ascii", newline="\n"
        )
        bundle.replace(OUT / NAME)
        sums.replace(OUT / sums.name)
    print(f"Verified {len(assets) + 1} assets. Joint bundle and SHA256SUMS.txt in {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    build()
