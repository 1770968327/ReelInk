"""Exercise the real Rust core with deterministic media workers in a temporary runtime."""

from __future__ import annotations

import json
import shutil
import sys
from concurrent.futures import Future
from pathlib import Path
from threading import Lock, Thread

from tools.qa.client import ROOT, RPC, Client


class NativeApp:
    """Test transport, including response matching for concurrent requests."""

    def __init__(self, data, output, runtime=ROOT):
        if not RPC.exists():
            raise FileNotFoundError("Build the reelink_rpc example as described in README.md")
        self.client = Client(runtime, data, output)
        self.pending = {}
        self.lock = Lock()
        self.thread = Thread(target=self.read, daemon=True)
        self.thread.start()

    def read(self):
        try:
            for line in self.client.proc.stdout:
                reply = json.loads(line)
                with self.lock:
                    waiter = self.pending.pop(reply["id"])
                if "error" in reply:
                    waiter.set_exception(ValueError(reply["error"]))
                else:
                    waiter.set_result(reply["result"])
        finally:
            with self.lock:
                for job in self.pending.values():
                    job.set_exception(RuntimeError("Core terminated"))

    def handle(self, action, data):
        job = Future()
        with self.lock:
            key = self.client.send(action, **data)
            self.pending[key] = job
        return job.result(timeout=40)

    def close(self):
        if self.client.proc.stdin.closed:
            return
        self.client.proc.stdin.close()
        self.thread.join(timeout=12)
        if self.thread.is_alive():
            self.client.proc.kill()
        self.client.proc.wait(timeout=5)
        self.client.proc.stdout.close()
        self.client.reader.shutdown()


class FixtureQueue:
    """A thin test client. Only the media producer is synthetic. Rust owns the database."""

    def __init__(self, data, output, worker):
        self.data = Path(data)
        self.output = Path(output)
        self.worker = worker
        self.app = None
        self.start_lock = Lock()

    def start(self):
        # Keep fixture media and the mock AI service in different directories.
        runtime = self.data / "fixture"
        package = runtime / "backend"
        package.mkdir(parents=True, exist_ok=True)
        venv = runtime / ".venv"
        (venv / "Scripts").mkdir(parents=True, exist_ok=True)
        shutil.copy2(sys.executable, venv / "Scripts/python.exe")
        (venv / "pyvenv.cfg").write_text(
            f"home = {sys.base_prefix}\ninclude-system-site-packages = false\n", encoding="utf8"
        )
        deps = ROOT / ".venv/Lib/site-packages"
        (package / "__init__.py").write_text(
            f"import sys\nsys.path.append({str(deps)!r})\n__path__.append({str(ROOT / 'backend')!r})\n",
            encoding="utf8",
        )
        shutil.copy2(ROOT / "backend/entry.py", package / "adapter.py")
        (package / "entry.py").write_text(
            """
import sys, json
if sys.argv[1]=='native':
    from .adapter import main
    main()
    sys.exit(0)
if sys.argv[1]=='warm':
    print(json.dumps({'type':'ready'}),flush=True)
"""
            + self.worker,
            encoding="utf8",
        )
        self.app = NativeApp(self.data, self.output, runtime)

    def call(self, action, **kwargs):
        with self.start_lock:
            if self.app is None:
                self.start()
        return self.app.handle(action, kwargs)

    def close(self):
        if self.app:
            self.app.close()

    def configure(self, patch):
        return self.call("configure", **patch)

    def settings(self):
        return self.call("bootstrap")["settings"]

    def list(self, search=""):
        if self.app is None:
            return []
        items = self.call("bootstrap")["items"]
        return [i for i in items if search.casefold() in (i["title"] + " " + i["author"]).casefold()]

    def add(self, items, track_duplicates=False):
        for item in items:
            if item.get("platform") == "local":
                self.output.parent.mkdir(exist_ok=True, parents=True)
                path = self.output.parent / "waiting.mp4"
                path.write_bytes(b"sample")
                item.update(url=str(path), format="mp4")
        result = self.call("add", items=items, summary=False)
        by_id = {i["id"]: i for i in self.list()}
        result["added"] = [by_id[key] for key in result["added"]]
        if track_duplicates:
            result["matched"] = [
                i for i in by_id.values() if i["url"] in {t["url"] for t in items} and i not in result["added"]
            ]
        return result

    def action(self, key, op):
        return self.call("action", id=key, op=op)

    def group(self, local, op):
        return self.call("group", local=local, op=op)

    def clear(self):
        return self.call("clear")
