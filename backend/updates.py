"""Opt-in, per-worker updates of the two pure Python download components.

Keep each PyPI wheel intact. The SHA-named archives (never their parent folder)
are zipimport paths. An atomic pointer commits the pair; an old worker retains
its paths until it finishes. No installer, .pth processing or startup network.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import threading
import zipfile
import zlib
from email.parser import BytesParser
from functools import lru_cache
from http.client import HTTPException
from importlib import metadata
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

_ENGINE = "yt-dlp"
_EJS = "yt-dlp-ejs"
_MAX = 16 * 1024 * 1024
_VERSION = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}")
_SHA = re.compile(r"[0-9a-f]{64}")
_PY = ".".join(map(str, sys.version_info[:3]))
_WRITE = threading.Lock()
_UNSUPPORTED = "新版引擎与本机组件不兼容，请随轻存 LiteSave 一起更新。"
_CORRUPT = "引擎文件校验失败，保留原版本。"
_NETWORK = "无法连接 PyPI 更新服务，请检查网络后重试。"


def _require(ok, message=_CORRUPT):
    if not ok:
        raise ValueError(message)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("更新服务返回意外的跳转地址。")


def _fetch(url: str, limit: int) -> bytes:
    request = Request(url, headers={"User-Agent": "LiteSave/2.0 (manual engine update)"})
    try:
        with build_opener(_NoRedirect).open(request, timeout=20) as response:
            _require(response.status == 200 and response.url == url, _NETWORK)
            data = response.read(limit + 1)
    except (OSError, HTTPException):
        raise ValueError(_NETWORK) from None
    _require(0 < len(data) <= limit)
    return data


def _dependencies(package: str, requires_python, dependencies) -> str | None:
    """Only the two pinned archives can change. All native deps stay bundled."""
    ejs = None
    try:
        if not requires_python or not SpecifierSet(requires_python).contains(_PY):
            raise ValueError
        for item in dependencies or ():
            req = Requirement(item)
            if req.marker and not any(
                req.marker.evaluate({"extra": extra}) for extra in ("", "default", "curl-cffi")
            ):
                continue
            if req.url:
                raise ValueError
            if canonicalize_name(req.name) == _EJS and package == _ENGINE:
                (pin,) = req.specifier
                if pin.operator != "==" or not _VERSION.fullmatch(pin.version):
                    raise ValueError
                ejs = pin.version
            elif not req.specifier.contains(metadata.version(req.name)):
                raise ValueError
        if package == _ENGINE and not ejs:
            raise ValueError
    except (ValueError, TypeError, metadata.PackageNotFoundError):
        raise ValueError(_UNSUPPORTED) from None
    return ejs


def _release(package: str, pin: str | None = None) -> dict:
    _require(package in (_ENGINE, _EJS) and (not pin or _VERSION.fullmatch(pin)))
    address = f"https://pypi.org/pypi/{package}/" + (f"{pin}/" if pin else "") + "json"
    try:
        release = json.loads(_fetch(address, 5 * 1024 * 1024))
        info = release["info"]
        version = info["version"]
        _require(info["name"] == package and _VERSION.fullmatch(version) and (not pin or version == pin))
        filename = f"{package.replace('-', '_')}-{version}-py3-none-any.whl"
        asset = next(
            x
            for x in release["urls"]
            if x["filename"] == filename and not x["yanked"] and x["packagetype"] == "bdist_wheel"
        )
        sha = asset["digests"]["sha256"]
        url = asset["url"]
        _require(
            re.fullmatch(
                r"https://files\.pythonhosted\.org/packages/(?:[a-f0-9]+/){3}" + re.escape(filename), url
            )
        )
        _require(_SHA.fullmatch(sha) and type(asset["size"]) is int and 0 < asset["size"] <= _MAX)
        ejs = _dependencies(package, info["requires_python"], info.get("requires_dist"))
        return {"version": version, "sha256": sha, "url": url, "size": asset["size"], "ejs": ejs}
    except (StopIteration, KeyError, TypeError, AttributeError, json.JSONDecodeError, UnicodeError):
        raise ValueError("官方更新信息不完整，请稍后重试。") from None


def _verify(package: str, release: dict, body: bytes):
    """Check contents locally without extracting, importing, or running scripts."""
    _require(len(body) == release["size"] and hashlib.sha256(body).hexdigest() == release["sha256"])
    module = package.replace("-", "_")
    version = release["version"]
    prefix = f"{module}-{version}"
    info = f"{prefix}.dist-info"
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        entries = archive.infolist()
        _require(0 < len(entries) < 4096 and sum(m.file_size for m in entries) <= 64 * 1024 * 1024)
        seen = set()
        for entry in entries:
            name = entry.filename
            parts = name.split("/")
            _require(
                name == entry.orig_filename
                and len(parts) >= 2
                and len(name) <= 300
                and all(re.fullmatch(r"[\w.-]+", p, re.ASCII) and p not in (".", "..") for p in parts)
                and name.lower() not in seen
                and entry.file_size < 4 * 1024 * 1024
                and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG)
                and entry.compress_type in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
            )
            seen.add(name.lower())
            source = archive.read(entry)  # also checks CRC, encrypted and overlapping entries
            if parts[0] == module:
                _require(name.endswith((".py", ".js")))
                if name.endswith(".py"):
                    compile(source, name, "exec", dont_inherit=True)
            else:
                # yt-dlp ships docs & shell completions alongside the importable package.
                _require(parts[0] == info or name.startswith(f"{prefix}.data/data/share/"))
                _require(not name.lower().endswith((".py", ".pyc", ".pth", ".pyd", ".exe", ".dll")))
        wheel = BytesParser().parsebytes(archive.read(f"{info}/WHEEL"))
        meta = BytesParser().parsebytes(archive.read(f"{info}/METADATA"))
        _require(
            wheel["Tag"] == "py3-none-any"
            and wheel["Root-Is-Purelib"] == "true"
            and meta["Name"] == package
            and meta["Version"] == version
        )
        _require(
            _dependencies(package, meta["Requires-Python"], meta.get_all("Requires-Dist")) == release["ejs"]
        )
        required = (
            ("__init__.py", "version.py", "YoutubeDL.py", "extractor/__init__.py")
            if package == _ENGINE
            else (
                "__init__.py",
                "_version.py",
                "yt/solver/__init__.py",
                "yt/solver/core.min.js",
                "yt/solver/lib.min.js",
            )
        )
        for path in required:
            _require(archive.getinfo(f"{module}/{path}").file_size, _UNSUPPORTED)


@lru_cache(maxsize=1)
def _bundled() -> tuple[str, str]:
    return metadata.version(_ENGINE), metadata.version(_EJS)


@lru_cache(maxsize=8)
def _validate_local(path: Path, package: str, version: str, size: int, modified_ns: int) -> str | None:
    # status() runs on each poll. Each new worker performs its own fresh hash.
    with path.open("rb") as stream:
        _require(hashlib.file_digest(stream, "sha256").hexdigest() == path.stem)
    module = package.replace("-", "_")
    prefix = f"{module}-{version}"
    with zipfile.ZipFile(path) as archive:
        # A local pointer must not turn another module into a Python search path.
        _require(
            all(
                name.startswith((f"{module}/", f"{prefix}.dist-info/", f"{prefix}.data/data/share/"))
                for name in archive.namelist()
            )
        )
        _require(archive.getinfo(f"{module}/__init__.py").file_size)
        record = archive.getinfo(f"{prefix}.dist-info/METADATA")
        _require(0 < record.file_size < 4 * 1024 * 1024)
        meta = BytesParser().parsebytes(archive.read(record))
        _require(meta["Name"] == package and meta["Version"] == version)
        # App upgrades can change bundled dependencies or Python itself.
        return _dependencies(package, meta["Requires-Python"], meta.get_all("Requires-Dist"))


def _plain(path: Path):
    _require(not path.is_symlink() and not path.is_junction())


def _selection(data: Path):
    base, ejs = _bundled()
    builtin = dict(current=base, ejs=ejs, bundled=base, external=False)
    folder = data / "engines"
    pointer = folder / "current.json"
    try:
        _plain(folder)
        if not pointer.exists():
            return builtin, []
        _plain(pointer)
        _require(pointer.is_file() and pointer.stat().st_size <= 1024)
        state = json.loads(pointer.read_bytes())
        paths = []
        for package in (_ENGINE, _EJS):
            wheel = state[package]
            digest = wheel["sha256"]
            _require(_SHA.fullmatch(digest) and _VERSION.fullmatch(wheel["version"]))
            path = folder / f"{digest}.whl"
            _plain(path)
            attr = path.stat()
            _require(path.is_file() and 0 < attr.st_size <= _MAX)
            ejs_pin = _validate_local(path, package, wheel["version"], attr.st_size, attr.st_mtime_ns)
            if package == _ENGINE:
                _require(state[_EJS]["version"] == ejs_pin)
            paths.append(str(path))
        version = state[_ENGINE]["version"]
        if Version(version) <= Version(base):
            return builtin, []
        return dict(current=version, ejs=state[_EJS]["version"], bundled=base, external=True), paths
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error):
        builtin["warning"] = "本地更新文件异常，已使用内置版本。"
        return builtin, []


def status(data: Path) -> dict:
    return _selection(data)[0]


def activate(data: Path) -> dict:
    """Call only in a fresh probe/worker, before the first yt_dlp import."""
    info, paths = _selection(data)
    if paths and sys.path[: len(paths)] != paths:
        sys.path[:0] = paths
    return info


def check(data: Path) -> dict:
    latest = _release(_ENGINE)["version"]
    local = status(data)
    return dict(local, latest=latest, available=Version(latest) > Version(local["current"]))


def _atomic(target: Path, data: bytes):
    _plain(target)
    temp = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    try:
        with temp:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(temp.name, target)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def install(data: Path, version: str) -> dict:
    _require(isinstance(version, str) and _VERSION.fullmatch(version), "请先检查引擎版本。")
    _require(_WRITE.acquire(False), "正在更新引擎，请稍后再试。")
    try:
        engine = _release(_ENGINE)
        _require(engine["version"] == version, "可用版本已变化，请重新检查。")
        _require(Version(version) > Version(status(data)["current"]), "当前引擎无需更新。")
        releases = {_ENGINE: engine, _EJS: _release(_EJS, engine["ejs"])}
        folder = data / "engines"
        _plain(folder)
        folder.mkdir(parents=True, exist_ok=True)
        pointer = {}
        for package, release in releases.items():
            body = _fetch(release["url"], release["size"])
            try:
                _verify(package, release, body)
            except (KeyError, TypeError, SyntaxError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error):
                raise ValueError(_CORRUPT) from None
            digest = release["sha256"]
            path = folder / f"{digest}.whl"
            _plain(path)
            # A running worker may have the same EJS archive open on Windows.
            if not (path.is_file() and path.stat().st_size == len(body) and path.read_bytes() == body):
                _atomic(path, body)
            attr = path.stat()
            _validate_local(path, package, release["version"], attr.st_size, attr.st_mtime_ns)
            pointer[package] = {"version": release["version"], "sha256": digest}
        _atomic(folder / "current.json", json.dumps(pointer).encode("ascii"))
        return status(data)
    except OSError:
        raise ValueError("无法保存引擎文件，请检查磁盘空间与目录权限。") from None
    finally:
        _WRITE.release()


def reset(data: Path) -> dict:
    _require(_WRITE.acquire(False), "正在更新引擎，请稍后再试。")
    try:
        folder = data / "engines"
        _plain(folder)
        (folder / "current.json").unlink(missing_ok=True)
        return status(data)
    except OSError:
        raise ValueError("无法恢复内置版本，请检查目录权限。") from None
    finally:
        _WRITE.release()
