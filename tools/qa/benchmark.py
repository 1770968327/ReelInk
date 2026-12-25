"""Benchmark the current release using fresh data and synthetic audio."""

import argparse
import json
import sqlite3
import statistics
import tempfile
import time
import wave
from collections import defaultdict
from pathlib import Path

from client import ROOT, RPC, Client
from verify_package import stage_offline


def sample(path):
    with wave.open(str(path), "w") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", ""))
        audio.writeframes(bytes(16000 * 2 * 3))


def measure(args, temp):
    root = args.runtime.resolve()
    assert (root / "python.exe").is_file() and RPC.is_file()
    times = defaultdict(list)

    def record(key, start):
        times[key].append(round((time.perf_counter() - start) * 1000, 3))

    data = temp / "test"
    wav = temp / "测试声轨.wav"
    sample(wav)
    for i in range(args.repeat):
        with Client(root, temp / f"state-{i}") as rpc:
            assert rpc("state")["engine"]
            record("full_state", rpc.start)
            rpc.ready()
            record("warm_ready", rpc.start)
        with Client(root, temp / f"bootstrap-{i}") as rpc:
            assert rpc("bootstrap")["items"] == []
            record("bootstrap", rpc.start)
    stage_offline(data, "ffmpeg")
    with Client(root, data) as rpc:
        assert rpc("state")["engine"]
        rpc.ready()
        start = time.perf_counter()
        assert rpc("inspect", key="init", file=str(wav))
        record("first_local", start)
        for _ in range(args.repeat):
            start = time.perf_counter()
            assert rpc("_bench")
            record("client", start)
            start = time.perf_counter()
            assert rpc("inspect", key="file", file=str(wav))
            record("local", start)
            if args.online:
                start = time.perf_counter()
                row = rpc("inspect", key="online", url="https://www.bilibili.com/video/BV1Fb4111732")[0]
                assert row["duration"] > 0 and row["platform"] == "bilibili"
                record("bilibili", start)
    db = sqlite3.connect(data / "videodw.sqlite3")
    with db:
        for i in range(200):
            item = {
                "id": str(i),
                "status": "completed",
                "platform": "local",
                "format": "mp3",
                "title": f"样本 {i}",
                "directory": str(data),
                "url": str(wav),
                "path": str(wav),
                "progress": 100,
                "total": 96044,
                "createdAt": time.time(),
                "updatedAt": time.time(),
                "extras": [],
                "stage": "",
                "author": "local",
            }
            db.execute("INSERT INTO tasks VALUES(?,?,?,?)", (str(i), "completed", str(i), json.dumps(item)))
    db.close()
    with Client(root, data) as rpc:
        assert len(rpc("state")["items"]) == 200
        rpc.ready()
        for _ in range(35):
            start = time.perf_counter()
            assert len(rpc("state")["items"]) == 200
            record("state_200", start)

    for name, measurements in times.items():
        print(name, statistics.median(measurements), "ms", flush=True)
    if args.json:
        args.json.write_text(json.dumps(times, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    version = json.loads((ROOT / "package.json").read_text("utf8"))["version"]
    cli.add_argument("--runtime", type=Path, default=ROOT / "release" / version / "portable/LiteSave/runtime")
    cli.add_argument("--json", type=Path)
    cli.add_argument("--repeat", type=int, default=5)
    cli.add_argument("--online", action="store_true")
    with tempfile.TemporaryDirectory(prefix="LiteSave-Bench-") as folder:
        measure(cli.parse_args(), Path(folder))
