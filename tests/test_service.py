"""Exercise the same RPC boundary as the release process, including real subprocesses."""

import concurrent.futures
import json
import os
import sqlite3
import subprocess
import time
from pathlib import Path

import pytest

from backend.service import new_item, path_string
from backend.storage import signature
from tests.native_fixture import NativeApp
from tools.qa.client import ROOT, RPC

URL = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
SRT = "1\n00:00:00,000 --> 00:00:01,500\n第一行\n\n2\n00:00:02,000 --> 00:00:03,000\nsecond line\n"


@pytest.fixture()
def app(tmp_path):
    instance = NativeApp(tmp_path / "数据", tmp_path / "保存 目录")
    try:
        yield instance
    finally:
        instance.close()


def wait_for(app, status, seconds=25):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        item = app.handle("state", {})["items"][0]
        if item["status"] == status:
            return item
        if item["status"] == "failed":
            pytest.fail(item["error"])
        time.sleep(0.04)
    pytest.fail(f"Timed out waiting for {status}")


def test_real_subtitle_probe_queue_retry_and_clear(tmp_path, app):
    src = tmp_path / "片段 01.srt"
    src.write_text(SRT, encoding="utf-8")
    rows = app.handle("inspect", {"file": str(src), "key": "srt-first"})
    assert len(rows) == 1 and rows[0]["availableFormats"] == ["srt"]
    one = dict(rows[0], format="srt")
    reply = app.handle("add", {"items": [one, one]})
    assert len(reply["added"]) == len(reply["duplicates"]) == 1
    key = reply["added"][0]
    item = wait_for(app, "completed")
    file = Path(item["path"])
    assert item["total"] == file.stat().st_size > 0
    assert "第一行" in file.read_text(encoding="utf-8-sig")
    assert app.handle("exists", {"id": key})
    file.rename(tmp_path / "moved.srt")
    assert not app.handle("exists", {"id": key})
    app.handle("action", {"op": "retry", "id": key})
    again = wait_for(app, "completed")
    assert Path(again["path"]).is_file()
    app.handle("clear", {})
    assert app.handle("state", {})["items"] == []
    assert Path(again["path"]).is_file()
    assert src.read_text(encoding="utf-8") == SRT


def test_scoped_settings_persistence_and_no_session_files(tmp_path, app):
    cred = tmp_path / "temporary-session.cookies"
    cred.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    settings = app.handle(
        "configure",
        {
            "format": "srt",
            "concurrency": 3,
            "clipboard": True,
            "unknown": "x",
            "cookies": str(cred),
        },
    )
    assert settings["concurrency"] == 3 and "unknown" not in settings and "cookies" not in settings
    src = tmp_path / "test.srt"
    src.write_text(SRT, encoding="utf-8")
    app.handle("add", {"items": [dict(url=str(src), platform="local", format="srt", cookies=str(cred))]})
    row = wait_for(app, "completed")
    assert row["url"] == str(src) and "cookies" not in row
    app.handle("configure", {"concurrency": 2})
    app.handle("configure", {"cookies": ""})
    app.close()
    with sqlite3.connect(tmp_path / "数据" / "videodw.sqlite3") as db:
        assert cred.name not in "\n".join(db.iterdump())
    db.close()
    resumed = NativeApp(tmp_path / "数据", tmp_path)
    try:
        assert "cookies" not in resumed.handle("bootstrap", {})["settings"]
        assert resumed.handle("bootstrap", {})["settings"]["format"] == "srt"
        assert resumed.handle("bootstrap", {})["settings"]["clipboard"] is True
    finally:
        resumed.close()


def test_new_item_rejects_metadata_commands_and_duplicate_translation(tmp_path):
    cooked = new_item(
        dict(
            url=URL,
            title="短片",
            cookies="C:\\ignored.txt",
            thumbnail="javascript:bad",
            path=str(tmp_path / "bad"),
            status="completed",
            id="injected",
            platform="x",
        )
    )
    assert cooked == {"url": URL, "platform": "youtube", "title": "短片", "watermark": "unknown"}
    task = dict(
        url=URL, format="srt", directory=str(tmp_path), index=None, cover=False, subtitles=False, quality="best"
    )
    translated = dict(task, translation={"model": "local-v1", "language": "en", "bilingual": True})
    assert signature(task) != signature(translated)
    assert new_item(translated)["translation"] == translated["translation"]


@pytest.mark.parametrize(
    "path", ["../foo", "", None, "//files/other", "\\\\server\\share\\file", "C:\\f\x00ile"]
)
def test_reject_untrusted_local_path(path):
    with pytest.raises(ValueError):
        path_string(path)


@pytest.mark.skipif(os.name != "nt", reason="Windows dialog paths")
def test_verbatim_local_drive_paths_are_normalized_but_unc_still_rejected():
    assert path_string(r"\\?\F:\资料\视频 01.mp4") == r"F:\资料\视频 01.mp4"
    with pytest.raises(ValueError):
        path_string(r"\\?\UNC\server\share\track.mp4")


@pytest.mark.parametrize(
    ("action", "params"),
    [
        ("inspect", {"key": "in valid", "url": URL}),
        ("inspect", {"key": "k", "url": "https://unsupported.invalid/file.mp4"}),
        ("configure", {"concurrency": 0}),
        ("configure", {"concurrency": True}),
        ("configure", {"format": "exe"}),
        ("configure", {"cookies": "C:\\not-present.txt"}),
        ("add", {"items": []}),
        ("add", {"items": [{"url": URL}] * 201}),
        ("action", {"op": "remove", "id": "../invalid"}),
        ("open", {"id": "not-here", "mode": "file"}),
        ("unknown", {}),
    ],
)
def test_reject_invalid_rpc_calls(app, action, params):
    with pytest.raises(ValueError):
        app.handle(action, params)
    assert app.handle("state", {})["items"] == []


def test_ipc_multiplex_and_clean_eof(tmp_path):
    args = [RPC, ROOT, tmp_path, tmp_path]
    proc = subprocess.Popen(
        args,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    try:
        requests = [
            ("links", {"text": URL + " " + URL + " BV1Fb4111732"}),
            ("state", {}),
            ("stop", {"key": "no-running-probe"}),
            ("configure", {"subtitles": True}),
            ("links", {"text": "分享文字"}),
            ("invalid", {}),
        ]
        for n, (op, data) in enumerate(requests):
            wire = json.dumps({"id": n, "action": op, "payload": data}, ensure_ascii=False)
            proc.stdin.write((wire + "\n").encode("utf-8"))
        proc.stdin.flush()

        def replies():
            return [json.loads(proc.stdout.readline()) for _ in requests]

        with concurrent.futures.ThreadPoolExecutor(1) as executor:
            try:
                answers = executor.submit(replies).result(20)
            except TimeoutError:
                proc.kill()
                raise
        result = {row["id"]: row for row in answers}
        assert len(result) == len(requests)
        assert len(result[0]["result"]) == 2
        assert result[1]["result"]["engine"]
        assert result[2]["result"] is None
        assert result[3]["result"]["subtitles"]
        assert result[4]["result"] == []
        assert "error" in result[5]
        proc.stdin.close()
        assert proc.wait(timeout=10) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            pipe.close()
