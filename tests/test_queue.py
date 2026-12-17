"""Real subprocess tests. No account, network download or media engine needed."""

from __future__ import annotations

import concurrent.futures
import json
import os
import socket
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

from backend.process_tree import ProcessTree
from tests.native_fixture import FixtureQueue

# A synthetic JSON-lines worker that leaves observable partial/finished files.
# Touch <task id>.go to complete a waiting download.
WORKER = r"""
import json, pathlib, subprocess, sys, time
msg = json.loads(sys.stdin.buffer.readline())
item = msg["data"] if sys.argv[1]=="warm" else msg
item["mode"], _, flag = item.get("videoId", "wait").partition("|")
item["child"]=flag=="1"
def emit(**event):
    print(json.dumps(event, ensure_ascii=False), flush=True)
root = pathlib.Path(item["directory"])
root.mkdir(parents=True, exist_ok=True)
base = root / item["id"]
if item.get("child"):
    # The nested process holds an ephemeral, unconnected localhost port.
    # The parent test can check its release without killing PIDs by name.
    code = '''
import pathlib, socket, sys, time
s = socket.socket()
s.bind(("127.0.0.1", 0))
pathlib.Path(sys.argv[1]).write_text(str(s.getsockname()[1]))
time.sleep(12)
'''
    child = subprocess.Popen([sys.executable, "-c", code, str(base.with_suffix(".port"))])
    while not base.with_suffix(".port").exists():
        time.sleep(0.005)
mode = item.get("mode")
if mode == "crash":
    sys.exit(6)
if mode in {"badfile", "emptyfile"}:
    if mode == "emptyfile":
        base.touch()
    emit(type="done", path=str(base))
    sys.exit(0)
if mode == "escape":
    file = root.parent / "other.txt"
    file.write_bytes(b"outside")
    emit(type="done", path=str(file))
    sys.exit(0)
if mode == "retry" and not base.with_suffix(".attempt").exists():
    base.with_suffix(".attempt").touch()
    emit(type="error", error="模拟的下载错误")
    sys.exit(2)
print("a diagnostic that is not JSON")
emit(type="progress", stage="保存视频", progress=36.5, total=1024, downloaded=374,
     speed=100, eta=7, author="测试作者", id="wrong", status="completed")
if mode == "wait":
    deadline = time.monotonic() + 20
    while not base.with_suffix(".go").exists():
        if time.monotonic() >= deadline:
            sys.exit(8)
        time.sleep(0.005)
path = base.with_suffix("." + item["format"])
path.write_bytes(b"media")
extra = base.with_suffix(".srt")
extra.write_bytes(b"subtitle")
emit(type="done", path=str(path), title=item["title"] + " 完成", height=720,
     quality=720, warning="没有封面", extras=[str(extra), "../missing", None],
     watermark="unknown")
"""


def sample(key="one", **fields):
    return {
        "url": "https://example.org/v/" + key,
        "title": "样例 " + key,
        "platform": "YouTube",
        "videoId": fields.get("mode", "normal") + "|" + str(int(fields.get("child", False))),
        **fields,
    }


def until(read, condition, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = read()
        if condition(value):
            return value
        time.sleep(0.015)
    raise AssertionError(f"Timed out, last value: {value!r}")


def port_available(port: int) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


class ProcessTreeTest(unittest.TestCase):
    def test_request_reply_and_idempotent_finish(self):
        tree = ProcessTree()
        self.addCleanup(tree.finish)
        cmd = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"]
        proc = tree.start(cmd)
        self.assertIs(tree.proc, proc)
        data = "解析单条视频".encode()
        out, err = proc.communicate(input=data, timeout=5)
        self.assertEqual(out, data)
        self.assertIsNone(err)
        tree.finish()
        self.assertFalse(tree.stopped)
        self.assertIsNone(tree.job)
        with self.assertRaises(RuntimeError):
            tree.start(cmd)

    def test_cancellation_before_and_during_request(self):
        cmd = [sys.executable, "-u", "-c", "import time; print('ready'); time.sleep(15)"]
        early = ProcessTree()
        early.terminate()
        self.assertTrue(early.stopped)
        with self.assertRaises(InterruptedError):
            early.start(cmd)
        early.finish()
        tree = ProcessTree()
        self.addCleanup(tree.finish)
        proc = tree.start(cmd)
        self.assertEqual(proc.stdout.readline().strip(), b"ready")
        with concurrent.futures.ThreadPoolExecutor() as pool:
            result = pool.submit(proc.communicate, b"video", 5)
            for _ in range(2):
                tree.terminate()
            result.result(timeout=3)
        tree.finish()
        self.assertTrue(tree.stopped)
        self.assertIsNotNone(proc.returncode)
        self.assertTrue(proc.stdout.closed)


class QueueTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.directory = self.home / "测试 目录"
        self.db = self.home / "db" / "videodw.sqlite3"
        self.open_queue()

    def open_queue(self):
        self.q = FixtureQueue(self.db.parent, self.directory, WORKER)
        self.addCleanup(self.q.close)
        self.q.settings()

    def task(self, task_id):
        return next(row for row in self.q.list() if row["id"] == task_id)

    def test_batch_history_only_never_deletes_media_and_rejects_stale_selections(self):
        a, b, live = self.q.add([sample("a"), sample("b"), sample("live", mode="wait")])["added"]
        done = self.wait_state(a["id"], "completed")
        other = self.wait_state(b["id"], "completed")
        for selection in ([], [1], [a["id"], "unknown"], [a["id"], a["id"]], [a["id"], live["id"]]):
            with self.assertRaises(ValueError):
                self.q.call("removeTasks", ids=selection, deleteFiles=True)
        with self.assertRaises(ValueError):
            self.q.call("removeTasks", ids=[a["id"]], deleteFiles="false")
        self.q.action(live["id"], "pause")
        with self.assertRaises(ValueError):
            self.q.call("removeTasks", ids=[live["id"]], deleteFiles=True)
        result = self.q.call("removeTasks", ids=[a["id"], b["id"]], deleteFiles=False)
        self.assertEqual((result["removed"], result["files"]), (2, 0))
        self.assertTrue(all(Path(p).exists() for t in [done, other] for p in [t["path"], *t["extras"]]))
        self.q.close()
        self.open_queue()
        self.assertEqual([t["id"] for t in self.q.list()], [live["id"]])

    def test_batch_recycle_only_owned_outputs_and_preserve_local_source(self):
        a, b, other = self.q.add([sample("a"), sample("b", platform="local"), sample("c")])["added"]
        self.release(b["id"])
        first, second, kept = (self.wait_state(t["id"], "completed") for t in (a, b, other))
        source = Path(second["url"])
        result = self.q.call("removeTasks", ids=[a["id"], b["id"]], deleteFiles=True, path=str(source))
        self.assertEqual((result["removed"], result["files"], result["failed"]), (2, 4, 0), result)
        self.assertFalse(any(Path(p).exists() for t in [first, second] for p in [t["path"], *t["extras"]]))
        self.assertTrue(source.is_file())
        self.assertTrue(Path(kept["path"]).is_file())
        self.assertEqual([t["id"] for t in self.q.list()], [other["id"]])

    def test_batch_keeps_replaced_file_and_record_while_forgetting_missing_outputs(self):
        first, second = self.q.add([sample("one"), sample("two")])["added"]
        changed, gone = (self.wait_state(t["id"], "completed") for t in (first, second))
        Path(changed["path"]).write_bytes(b"replacement")
        for p in [gone["path"], *gone["extras"]]:
            Path(p).unlink()
        result = self.q.call("removeTasks", ids=[first["id"], second["id"]], deleteFiles=True)
        self.assertEqual((result["removed"], result["failed"], result["missing"]), (1, 1, 2))
        self.assertTrue(result["reason"])
        self.assertEqual(Path(changed["path"]).read_bytes(), b"replacement")
        self.assertTrue(Path(changed["extras"][0]).exists())
        self.assertEqual([t["id"] for t in self.q.list()], [first["id"]])

    def test_batch_legacy_records_protect_external_and_shared_files(self):
        added = self.q.add([sample(str(n)) for n in range(4)])["added"]
        legacy, outside, shared, other = (self.wait_state(t["id"], "completed") for t in added)
        self.q.close()
        external = self.home / "unrelated.mp4"
        external.write_bytes(b"media")
        outside["path"] = str(external)
        other["path"] = shared["path"]
        with sqlite3.connect(self.db) as db:
            for row in (legacy, outside, shared, other):
                row.pop("outputMarks", None)
                db.execute("UPDATE tasks SET data=? WHERE id=?", (json.dumps(row), row["id"]))
        db.close()
        self.open_queue()
        ids = [t["id"] for t in (legacy, outside, shared)]
        result = self.q.call("removeTasks", ids=ids, deleteFiles=True)
        self.assertEqual((result["removed"], result["files"], result["failed"]), (1, 2, 2), result)
        self.assertFalse(Path(legacy["path"]).exists())
        self.assertEqual(external.read_bytes(), b"media")
        self.assertTrue(Path(shared["path"]).exists())
        self.assertEqual({r["id"] for r in self.q.list()}, {t["id"] for t in (outside, shared, other)})

    def test_bulk_action_is_atomic_and_never_affects_the_other_pane(self):
        self.q.configure({"concurrency": 1})
        media = [sample(str(i), mode="wait") for i in range(8)]
        local = sample("file", platform="local", mode="wait")
        rows = self.q.add([*media, local])["added"]
        self.wait_progress(rows[0]["id"])
        self.assertEqual(self.q.group(False, "pause"), 8)
        self.wait_progress(rows[-1]["id"])
        self.assertTrue(all(self.task(t["id"])["status"] == "paused" for t in rows[:-1]))
        self.assertEqual(self.q.group(False, "resume"), 8)
        self.assertEqual(self.task(rows[-1]["id"])["status"], "running")
        self.assertTrue(all(self.task(t["id"])["status"] == "queued" for t in rows[:-1]))
        self.assertEqual(self.q.group(True, "pause"), 1)
        self.wait_progress(rows[0]["id"])
        with self.assertRaises(ValueError):
            self.q.group(False, "remove")

    def wait_state(self, task_id, state):
        return until(lambda: self.task(task_id), lambda row: row["status"] == state)

    def wait_progress(self, task_id):
        return until(lambda: self.task(task_id), lambda row: row["speed"] > 0)

    def release(self, task_id):
        self.directory.mkdir(exist_ok=True)
        (self.directory / (task_id + ".go")).touch()

    def test_settings_snapshots_and_atomic_add(self):
        self.assertEqual(self.q.settings()["concurrency"], 2)
        self.assertFalse(self.q.settings()["clipboard"])
        patch = dict(concurrency=1, format="mp3", quality="720", extra={"a": 1})
        result = self.q.configure(patch)
        patch["extra"]["a"] = 4
        result["quality"] = "7200"
        self.assertNotIn("extra", self.q.settings())
        for invalid in (
            {"concurrency": True},
            {"concurrency": 0},
            {"concurrency": 5},
            {"format": "exe"},
            {"quality": "9000"},
            {"subtitles": 1},
            {"directory": "relative"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.q.configure(invalid)
        with self.assertRaises(ValueError):
            self.q.add([sample(), sample("two", index=0)])
        self.assertEqual(self.q.list(), [])
        task = self.q.add([sample(mode="wait")])["added"][0]
        self.assertNotIn("extra", task)
        self.assertNotIn("extra", self.q.settings())
        self.q.configure({"format": "srt", "quality": "1080"})
        self.assertEqual(task["format"], "mp3")
        self.assertEqual(task["videoId"], "wait|0")
        self.assertEqual(self.task(task["id"])["quality"], "720")
        self.q.close()
        self.open_queue()
        self.assertEqual(self.q.settings()["format"], "srt")
        self.assertNotIn("extra", self.q.settings())
        self.assertEqual(self.task(task["id"])["format"], "mp3")

    def test_batch_fifo_pause_cancel_and_resume(self):
        self.q.configure({"concurrency": 1})
        result = self.q.add([sample(key, mode="wait") for key in ("a", "b", "c")])
        first, second, third = [item["id"] for item in result["added"]]
        row = self.wait_progress(first)
        self.assertEqual(row["stage"], "保存视频")
        self.assertEqual(row["status"], "running")
        self.assertEqual((row["progress"], row["eta"], row["total"]), (36.5, 7, 1024))
        self.assertEqual([j["id"] for j in self.q.list()], [third, second, first])
        self.assertEqual(self.task(second)["status"], "queued")
        self.q.action(third, "pause")
        self.q.action(first, "pause")
        self.wait_progress(second)
        paused = self.task(first)
        self.assertEqual((paused["status"], paused["speed"], paused["eta"]), ("paused", 0, None))
        self.q.action(second, "cancel")
        self.q.action(first, "resume")
        self.release(first)
        complete = self.wait_state(first, "completed")
        self.assertEqual(complete["author"], "测试作者")
        self.assertEqual(complete["progress"], 100)
        self.assertEqual(complete["total"], len(b"media"))
        self.assertEqual(complete["height"], 720)
        self.assertEqual(complete["quality"], "best")
        self.assertEqual(complete["actualQuality"], 720)
        self.assertEqual(complete["warning"], "没有封面")
        self.assertEqual(complete["watermark"], "unknown")
        self.assertEqual(complete["extras"], [str(Path(complete["path"]).with_suffix(".srt"))])
        self.assertEqual(len(self.q.list("样例 A")), 1)
        self.assertEqual(len(self.q.list("测试作者")), 2)
        self.q.clear()
        self.assertEqual([i["id"] for i in self.q.list()], [third])
        self.assertEqual(Path(complete["path"]).read_bytes(), b"media")
        self.assertEqual(Path(complete["extras"][0]).read_bytes(), b"subtitle")
        self.q.action(third, "remove")
        self.assertEqual(self.q.list(), [])

    def test_resume_restart_ignores_stale_workers(self):
        self.q.configure({"concurrency": 1})
        active, paused = [
            i["id"] for i in self.q.add([sample(key, mode="wait") for key in ("a", "b")])["added"]
        ]
        self.q.action(paused, "pause")
        self.wait_progress(active)
        for _ in range(6):
            self.q.action(active, "pause")
            self.q.action(active, "resume")
        self.wait_progress(active)
        pending = self.q.add([sample("c", mode="wait")])["added"][0]["id"]
        self.q.close()
        self.q.close()
        # Simulate an interrupted previous session that never called close().
        db = sqlite3.connect(self.db)
        with db:
            row = json.loads(db.execute("SELECT data FROM tasks WHERE id=?", (active,)).fetchone()[0])
            db.execute(
                "UPDATE tasks SET status='running',data=? WHERE id=?",
                (json.dumps({**row, "status": "running", "speed": 99}), active),
            )
        db.close()
        self.open_queue()
        self.wait_progress(active)
        self.assertEqual(self.task(paused)["status"], "paused")
        self.assertEqual(self.task(pending)["status"], "queued")
        self.q.configure({"concurrency": 2})
        self.wait_progress(pending)
        self.release(active)
        self.release(pending)
        self.wait_state(active, "completed")
        self.wait_state(pending, "completed")

    def test_duplicate_identity_and_deleted_file(self):
        self.q.configure({"concurrency": 1})
        first = sample(mode="wait")
        result = self.q.add(
            [
                first,
                first,
                sample(index=1),
                sample(cover=True),
                sample(subtitles=True),
                sample(quality=720),
                sample(format="cover"),
                sample(directory=str(self.home / "elsewhere")),
            ]
        )
        self.assertEqual(len(result["added"]), 7)
        self.assertEqual(result["duplicates"], [first["title"]])
        task_id = result["added"][0]["id"]
        self.release(task_id)
        complete = self.wait_state(task_id, "completed")
        self.assertEqual(self.q.add([first])["added"], [])
        Path(complete["path"]).unlink()
        new = self.q.add([first])["added"][0]
        self.assertNotEqual(new["id"], task_id)
        with self.assertRaises(ValueError):
            self.q.action(task_id, "retry")

    def test_concurrent_add_is_idempotent(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            jobs = list(pool.map(lambda _: self.q.add([sample(mode="wait")]), range(30)))
        self.assertEqual(sum(len(j["added"]) for j in jobs), 1)
        self.assertEqual(sum(len(j["duplicates"]) for j in jobs), 29)
        self.assertEqual(len(self.q.list()), 1)

    def test_failures_retry_and_invalid_transitions(self):
        modes = ("retry", "crash", "badfile", "emptyfile", "escape", "wait")
        tasks = self.q.add([sample(m, mode=m) for m in modes])["added"]
        for task in tasks[:-1]:
            self.assertTrue(self.wait_state(task["id"], "failed")["error"])
        retry_id = tasks[0]["id"]
        self.assertEqual(self.task(retry_id)["error"], "模拟的下载错误")
        self.q.action(retry_id, "retry")
        retry = self.wait_state(retry_id, "completed")
        self.assertEqual(retry["error"], "")
        self.q.action(retry_id, "remove")
        self.assertTrue(Path(retry["path"]).is_file())
        self.assertTrue((self.home / "other.txt").is_file())
        active_id = tasks[-1]["id"]
        for invalid in ("remove", "retry", "resume", "unknown"):
            with self.assertRaises(ValueError):
                self.q.action(active_id, invalid)
        self.q.action(active_id, "cancel")
        self.q.action(active_id, "retry")
        self.release(active_id)
        self.wait_state(active_id, "completed")

    def test_stop_owns_only_its_process_tree(self):
        one, two = [
            i["id"]
            for i in self.q.add([sample(name, mode="wait", child=True) for name in ("one", "two")])["added"]
        ]
        self.wait_progress(one)
        self.wait_progress(two)
        ports = [int((self.directory / f"{i}.port").read_text()) for i in [one, two]]
        self.assertEqual([port_available(p) for p in ports], [False, False])
        self.q.action(one, "pause")
        until(lambda: port_available(ports[0]), bool, timeout=3)
        self.assertFalse(port_available(ports[1]))
        self.q.close()
        until(lambda: port_available(ports[1]), bool, timeout=3)

    def test_only_owned_partial_files_are_cleaned_on_forget(self):
        one, two = [
            i["id"] for i in self.q.add([sample(name, mode="wait") for name in ("one", "two")])["added"]
        ]
        self.wait_progress(one)
        self.wait_progress(two)
        partials = []
        for ident in (one, two):
            directory = self.directory / ".videodw" / ident
            directory.mkdir(parents=True)
            (directory / ".owner").write_text(one, encoding="ascii")
            (directory / "other.mp4").write_bytes(b"not a partial")
            partial = directory / "vd-abcdef1234567890.mp4.part"
            partial.write_bytes(b"partial")
            partials.append(partial)
            self.q.action(ident, "cancel")
            self.assertTrue(partial.is_file())
        self.q.clear()
        self.q.close()
        until(lambda: not partials[0].exists(), bool)
        self.assertTrue(partials[1].is_file())  # owner mismatch
        for partial in partials:
            self.assertTrue((partial.parent / "other.mp4").is_file())

    def test_missing_worker_fails_instead_of_sticking(self):
        self.q.close()
        self.q = FixtureQueue(self.db.parent, self.directory, "raise SystemExit(6)")
        self.addCleanup(self.q.close)
        ids = [item["id"] for item in self.q.add([sample(str(i)) for i in range(5)])["added"]]
        self.assertTrue(all(self.wait_state(key, "failed")["error"] for key in ids))

    @unittest.skipUnless(os.name == "nt", "Windows Job Object lifetime")
    def test_abrupt_process_exit_closes_job_and_recovers_wal(self):
        self.q.close()
        self.open_queue()
        task_id = self.q.add([sample("abrupt", mode="wait", child=True)])["added"][0]["id"]
        self.wait_progress(task_id)
        port = int((self.directory / f"{task_id}.port").read_text())
        self.q.app.client.proc.kill()
        self.q.close()
        until(lambda: port_available(port), bool, timeout=3)
        self.release(task_id)
        self.open_queue()
        self.wait_state(task_id, "completed")
        self.assertEqual(len(self.q.list()), 1)


if __name__ == "__main__":
    unittest.main()
