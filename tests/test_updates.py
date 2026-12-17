"""Offline tests of the engine update trust boundary and switch-over semantics."""

import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from backend import updates


def distribution(name, version, *, extras=None, python=">=3.11", requires=None):
    module = name.replace("-", "_")
    filename = f"{module}-{version}-py3-none-any.whl"
    directory = f"{module}-{version}.dist-info"
    requirement = "yt-dlp-ejs==0.9.0 ; extra == 'default'"
    if requires is None:
        requires = [requirement] if name == "yt-dlp" else []
    metadata = f"Name: {name}\nVersion: {version}\nRequires-Python: {python}\n"
    metadata += "".join("Requires-Dist: " + req + "\n" for req in requires)
    files = {
        f"{module}/__init__.py": "raise RuntimeError('must not be imported at installation')",
        f"{directory}/METADATA": metadata,
        f"{directory}/WHEEL": "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    if name == "yt-dlp":
        files.update(
            {
                "yt_dlp/version.py": f"__version__ = {version!r}",
                "yt_dlp/YoutubeDL.py": "class YoutubeDL: pass",
                "yt_dlp/extractor/__init__.py": "# test",
                f"{module}-{version}.data/data/share/doc/yt_dlp/README.txt": "test",
            }
        )
    else:
        files.update(
            {
                "yt_dlp_ejs/_version.py": f"__version__ = {version!r}",
                "yt_dlp_ejs/yt/solver/__init__.py": "# test",
                "yt_dlp_ejs/yt/solver/core.min.js": "test",
                "yt_dlp_ejs/yt/solver/lib.min.js": "test",
            }
        )
    files.update(extras or {})
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, content in files.items():
            archive.writestr(path, content)
    body = data.getvalue()
    # ZipFile.writestr normalizes backslashes on Windows, so use the raw
    # bytes for fixtures exercising the spelling of an original member name.
    for path in extras or {}:
        if isinstance(path, str) and "\\" in path:
            body = body.replace(path.replace("\\", "/").encode(), path.encode())
    url = f"https://files.pythonhosted.org/packages/ff/dd/aa/{filename}"
    info = {"name": name, "version": version, "requires_python": python, "requires_dist": requires}
    asset = {
        "filename": filename,
        "packagetype": "bdist_wheel",
        "url": url,
        "size": len(body),
        "yanked": False,
        "digests": {"sha256": hashlib.sha256(body).hexdigest()},
    }
    return {"info": info, "urls": [asset]}, body


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory())) / "测试更新"
        self.enterContext(patch.object(updates, "_bundled", return_value=("2026.01.31", "0.8.0")))
        self.index = {}
        self.asset = {}
        self.engine()
        self.ejs()
        self.fetch = self.enterContext(patch.object(updates, "_fetch", side_effect=self.read))

    def engine(self, version="2026.10.1", **options):
        self.index["yt-dlp"], self.asset["yt-dlp"] = distribution("yt-dlp", version, **options)

    def ejs(self, **options):
        self.index["yt-dlp-ejs"], self.asset["yt-dlp-ejs"] = distribution("yt-dlp-ejs", "0.9.0", **options)

    def read(self, url, limit):
        if url == "https://pypi.org/pypi/yt-dlp/json":
            return json.dumps(self.index["yt-dlp"]).encode()
        if url == "https://pypi.org/pypi/yt-dlp-ejs/0.9.0/json":
            return json.dumps(self.index["yt-dlp-ejs"]).encode()
        for name, data in self.index.items():
            if data["urls"][0]["url"] == url:
                return self.asset[name]
        raise AssertionError(f"unexpected network call to {url}")

    def install(self):
        return updates.install(self.data, self.index["yt-dlp"]["info"]["version"])

    def test_status_and_reset_are_strictly_offline(self):
        status = updates.status(self.data)
        self.assertFalse(status["external"])
        self.assertEqual(updates.activate(self.data), status)
        self.assertEqual(updates.reset(self.data), status)
        self.fetch.assert_not_called()
        self.assertFalse(self.data.exists())

    def test_check_does_not_install_or_write(self):
        check = updates.check(self.data)
        self.assertEqual(check["latest"], "2026.10.1")
        self.assertTrue(check["available"])
        self.assertFalse(self.data.exists())
        self.assertEqual(self.fetch.call_count, 1)
        self.engine("2026.1.31")
        self.assertFalse(updates.check(self.data)["available"])
        with self.assertRaisesRegex(ValueError, "无需更新"):
            self.install()

    def test_atomic_pair_survives_reset_in_running_worker(self):
        self.assertTrue(self.install()["external"])
        self.fetch.reset_mock()
        with patch.object(sys, "path", sys.path[:]):
            active = updates.activate(self.data)
            self.assertEqual((active["current"], active["ejs"]), ("2026.10.1", "0.9.0"))
            paths = [Path(path) for path in sys.path[:2]]
            self.assertEqual([p.read_bytes() for p in paths], list(self.asset.values()))
            self.assertEqual(len(list((self.data / "engines").glob("*"))), 3)
            self.assertFalse(updates.reset(self.data)["external"])
            self.assertTrue(all(p.is_file() for p in paths))
        self.fetch.assert_not_called()

    def test_reject_url_input_and_unapproved_versions(self):
        for value in ("https://example.org/", "1/../2", "2026.2.2rc1", "../../", [], None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                updates.install(self.data, value)
        self.fetch.assert_not_called()
        with self.assertRaisesRegex(ValueError, "已变化"):
            updates.install(self.data, "2026.9.1")
        self.assertFalse(self.data.exists())

    def test_reject_user_supplied_or_redirected_hosts(self):
        for url in (
            "http://files.pythonhosted.org",
            "https://files.pythonhosted.org@invalid.test",
            "https://files.pythonhosted.org.invalid.test",
            "https://127.0.0.1",
        ):
            item = self.index["yt-dlp"]["urls"][0]
            item["url"] = url + "/packages/ff/dd/aa/" + item["filename"]
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.install()
        with self.assertRaises(ValueError):
            updates._NoRedirect().redirect_request()
        self.assertEqual(self.fetch.call_count, 4)

    def test_incompatible_python_runtime_or_new_dependency(self):
        for mismatch in (
            {"python": ">=4.0"},
            {"requires": []},
            {"requires": ["yt-dlp-ejs>=1"]},
            {"requires": ["yt-dlp-ejs==0.9.0", "videodw-extra-native-package>=20"]},
            {"requires": ["yt-dlp-ejs @ https://invalid.test/"]},
        ):
            self.engine(**mismatch)
            with self.subTest(mismatch=mismatch), self.assertRaisesRegex(ValueError, "不兼容"):
                self.install()
        self.assertFalse(self.data.exists())

    def test_reject_unsafe_and_incomplete_files(self):
        symlink = zipfile.ZipInfo("yt_dlp/linked.py")
        symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        for file in (
            "yt_dlp/../evil.py",
            "yt_dlp/entry.pth",
            "yt_dlp/malicious.pyd",
            "yt_dlp/../../a.py",
            "yt_dlp\\nested\\s.py",
            "os.py",
            "yt_dlp/foo.py:bar.py",
            "yt_dlp/invalid.py",
            "yt_dlp/__INIT__.PY",
            symlink,
        ):
            self.engine(extras={file: "if (" if file == "yt_dlp/invalid.py" else "pass"})
            with self.subTest(file=file), self.assertRaises(ValueError):
                self.install()
        self.assertFalse(updates.status(self.data)["external"])
        self.assertFalse((self.data / "evil.py").exists())

    def test_size_withdrawal_integrity_and_metadata_validation(self):
        for key, bad in (
            ("size", updates._MAX + 1),
            ("size", 12),
            ("digests", {"sha256": "0" * 64}),
            ("yanked", True),
            ("packagetype", "sdist"),
        ):
            self.engine()
            self.index["yt-dlp"]["urls"][0][key] = bad
            with self.subTest(field=key), self.assertRaises(ValueError):
                self.install()
        self.ejs(extras={"yt_dlp_ejs-0.9.0.dist-info/METADATA": "Name: bad-package\n"})
        self.engine()
        with self.assertRaises(ValueError):
            self.install()
        self.assertFalse(updates.status(self.data)["external"])

    def test_failed_second_verified_archive_preserves_selection(self):
        first = self.install()
        self.engine("2026.12.01")
        self.asset["yt-dlp-ejs"] += b"incomplete"
        with self.assertRaisesRegex(ValueError, "校验失败"):
            self.install()
        self.assertEqual(updates.status(self.data), first)

    def test_failure_before_final_replace_keeps_pointer_and_cleans_temp(self):
        first = self.install()
        folder = self.data / "engines"
        self.engine("2026.12.01")
        replace = os.replace

        def interrupted(src, dst):
            if dst.name == "current.json":
                raise PermissionError
            replace(src, dst)

        with (
            patch.object(os, "replace", side_effect=interrupted),
            self.assertRaisesRegex(ValueError, "无法保存"),
        ):
            self.install()
        self.assertEqual(updates.status(self.data), first)
        self.assertFalse(list(folder.glob("tmp*")))

    def test_open_ejs_archive_is_not_replaced(self):
        self.install()
        self.engine("2026.12.01")
        ejs = self.index["yt-dlp-ejs"]["urls"][0]["digests"]["sha256"]
        with (self.data / "engines" / (ejs + ".whl")).open("rb"):
            self.assertEqual(self.install()["current"], "2026.12.01")

    def test_tampering_falls_back_to_builtin_without_inserting_paths(self):
        self.install()
        folder = self.data / "engines"
        first = next(folder.glob("*.whl"))
        first.write_bytes(b"Broken")
        paths = sys.path[:]
        self.assertIn("warning", updates.activate(self.data))
        self.assertEqual(paths, sys.path)
        (folder / "current.json").write_text('{"yt-dlp":{"sha256":"../app","version":"2077.1.1"}}')
        self.assertFalse(updates.status(self.data)["external"])
        self.assertNotIn("warning", updates.reset(self.data))

    def test_newer_bundled_release_takes_priority(self):
        self.install()
        with patch.object(updates, "_bundled", return_value=("2027.1.1", "1.0.0")):
            self.assertEqual(updates.status(self.data)["current"], "2027.1.1")
            self.assertFalse(updates.status(self.data)["external"])

    def test_mismatched_pair_and_changed_runtime_revert_to_bundled(self):
        self.install()
        pointer = self.data / "engines" / "current.json"
        state = json.loads(pointer.read_bytes())
        state["yt-dlp-ejs"]["version"] = "0.8.0"
        pointer.write_text(json.dumps(state), encoding="ascii")
        self.assertIn("warning", updates.status(self.data))
        state["yt-dlp-ejs"]["version"] = "0.9.0"
        pointer.write_text(json.dumps(state), encoding="ascii")
        updates._validate_local.cache_clear()
        with patch.object(updates, "_PY", "3.10.0"):
            self.assertFalse(updates.status(self.data)["external"])
        self.assertTrue(updates.status(self.data)["external"])

    def test_in_flight_mutations_are_exclusive(self):
        with updates._WRITE:
            with self.assertRaisesRegex(ValueError, "稍后"):
                self.install()
            with self.assertRaisesRegex(ValueError, "稍后"):
                updates.reset(self.data)
        self.fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
