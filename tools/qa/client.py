"""Client for the headless Rust core. Tests never use the desktop's data directory."""

import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RPC = ROOT / "src-tauri/target/release/examples/reelink_rpc.exe"


class Client:
    def __init__(self, root, data, downloads=None):
        self.data = data
        self.root = root
        self.count = 0
        self.env = {
            **os.environ,
            "VIDEODW_DATA": str(data),
            "VIDEODW_BIN": str(root / "tools/bin"),
            "PYTHONIOENCODING": "utf-8",
        }
        self.reader = ThreadPoolExecutor(max_workers=1)
        args = [RPC, root]
        self.start = time.perf_counter()
        self.proc = subprocess.Popen(
            [*args, data, downloads or data / "out"],
            cwd=root,
            env=self.env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.reader.shutdown()
        self.proc.stdout.close()
        if self.proc.returncode and not args[0]:
            raise RuntimeError("abnormal service exit")

    def send(self, action, **payload):
        self.count += 1
        wire = json.dumps(dict(id=self.count, action=action, payload=payload)) + "\n"
        self.proc.stdin.write(wire.encode())
        self.proc.stdin.flush()
        return self.count

    def receive(self):
        line = self.reader.submit(self.proc.stdout.readline).result(timeout=200)
        if not line:
            raise RuntimeError("unexpected EOF")
        return json.loads(line)

    def __call__(self, action, **payload):
        idx = self.send(action, **payload)
        reply = self.receive()
        assert idx == reply["id"]
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply["result"]

    def ready(self):
        deadline = time.monotonic() + 25
        while not self("component.list")["warm"]:
            if time.monotonic() > deadline:
                raise TimeoutError("yt-dlp not ready")
            time.sleep(0.02)
