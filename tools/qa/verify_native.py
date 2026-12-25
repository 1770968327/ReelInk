"""Adversarial offline checks against the same native Core used by the desktop."""

import argparse
import json
import sqlite3
import tempfile
import time
from pathlib import Path

from benchmark import sample
from client import Client
from verify_package import ROOT, stage_offline


def rejected(rpc, action, **params):
    try:
        rpc(action, **params)
    except RuntimeError as exc:
        return str(exc)
    raise AssertionError(f"{action} should have been rejected")


def wait(rpc, key):
    deadline = time.monotonic() + 500
    while time.monotonic() < deadline:
        part = next(p for p in rpc("component.list")["items"] if p["id"] == key)
        if not part["busy"]:
            return part
        time.sleep(0.04)
    raise TimeoutError(key)


def run(folder, root, online_speech):
    data = folder / "测试 数据"
    audio = folder / "声轨.wav"
    sample(audio)
    cookies = folder / "temporary-test.cookies"
    cookies.write_bytes(b"# Netscape HTTP Cookie File\n")
    with Client(root, data) as rpc:
        rpc.ready()
        assert not any(p["installed"] for p in rpc("component.list")["items"])
        rejected(rpc, "component.install", id="../secret")
        rejected(rpc, "_prepare", items=[])
        rejected(rpc, "add", items=[{"url": str(audio), "platform": "local", "format": "mp3"}, {}])
        assert not rpc("bootstrap")["items"]
        rpc("configure", concurrency=1, cookies=str(cookies), directory=str(folder))
        rejected(rpc, "configure", concurrency=5)
        assert rpc("bootstrap")["settings"]["concurrency"] == 1
        # Corrupt archive is rejected. Staging files must stay unpublished.
        bad = folder / "bad"
        bad.mkdir()
        parts = json.loads((ROOT / "src-tauri/resources/components.json").read_text("utf-8"))
        deno = next(p for p in parts if p["id"] == "deno")
        (bad / deno["assets"][0]["name"]).write_bytes(b"corrupt")
        rpc("component.install", id="deno", folder=str(bad))
        result = wait(rpc, "deno")
        assert not result["installed"] and "校验" in result["error"], result
        assert not list((data / "components").glob(".stage*"))
        stage_offline(data, "deno")
        source = ROOT / "tools/bin" if (ROOT / "tools/bin/deno.exe").is_file() else data / "offline"
        rpc("component.install", id="deno", folder=str(source))
        assert wait(rpc, "deno")["installed"]
        rpc("component.remove", id="deno")
        assert not wait(rpc, "deno")["installed"]
        stage_offline(data, "ffmpeg")
        rpc("component.install", id="ffmpeg")
        rpc("component.cancel", id="ffmpeg")
        assert not wait(rpc, "ffmpeg")["installed"]
        # One transfer, two consumers. Cancelling the first must leave the second operational.
        cancelled = rpc.send("inspect", key="left", file=str(audio))
        succeeded = rpc.send("inspect", key="right", file=str(audio))
        time.sleep(0.07)
        stop = rpc.send("stop", key="left")
        responses = {r["id"]: r for r in [rpc.receive() for _ in range(3)]}
        assert "error" in responses[cancelled] and "result" in responses[stop], responses
        clip = responses[succeeded]["result"][0]
        assert wait(rpc, "ffmpeg")["installed"]
        assert not list((data / "components").glob(".stage*"))
        print(
            "PASS bootstrap, settings, rejection, integrity, import, removal, cancellation, simultaneous first use"
        )
        task = {**clip, "format": "mp3"}
        first = rpc("add", items=[task, task])
        assert len(first["added"]) == len(first["duplicates"]) == 1
        key = first["added"][0]
        for op in ("pause", "resume", "pause", "cancel", "retry", "pause"):
            rpc("action", id=key, op=op)
        assert rpc("bootstrap")["items"][0]["status"] == "paused"
        rpc("reset")
        rpc.ready()
        if online_speech:
            rpc("component.install", id="speech")
            result = wait(rpc, "speech")
            assert result["installed"], result
            print("PASS online Whisper verification", result["done"])
    db = sqlite3.connect(data / "videodw.sqlite3")
    with db:
        assert cookies.name not in "\n".join(db.iterdump())
        row = json.loads(db.execute("SELECT data FROM tasks").fetchone()[0])
        row["status"] = "running"
        db.execute("UPDATE tasks SET data=?, status='running'", [json.dumps(row)])
    db.close()
    with Client(root, data) as rpc:
        end = time.monotonic() + 15
        while time.monotonic() < end:
            row = rpc("bootstrap")["items"][0]
            if row["status"] in ("completed", "failed"):
                break
            time.sleep(0.06)
        assert row["status"] == "completed", row
        out = Path(row["path"])
        assert out.is_file()
        rpc("action", id=key, op="remove")
        assert out.is_file() and not rpc("state")["items"]
        print("PASS retry, restart recovery, deduplication, private cookies, output retained")
        # Export to an isolated second location. Only recycle this test's new MP3.
        separate = folder / "临时导出"
        separate.mkdir()
        rpc("configure", directory=str(separate))
        rpc("add", items=[{**task, "directory": str(separate)}])
        end = time.monotonic() + 15
        while time.monotonic() < end:
            row = rpc("bootstrap")["items"][0]
            if row["status"] in ("completed", "failed"):
                break
            time.sleep(0.06)
        assert row["status"] == "completed", row
        target = Path(row["path"])
        assert target.is_file() and target.resolve().parent == separate.resolve()
        result = rpc("removeTasks", ids=[row["id"]], deleteFiles=True)
        assert result["removed"] == 1 and result["files"] == 1 and not target.exists(), result
        assert audio.is_file() and out.is_file() and not rpc("state")["items"]
        print("PASS recycle converted file, preserve source and unrelated output")
        previous = folder / "旧版轻存"
        media = previous / "downloads"
        media.mkdir(parents=True)
        (previous / "portable.flag").touch()
        (media / "empty.mp4").touch()
        (media / "ignore.txt").write_text("ignored")
        (media / "nested.mp4").mkdir()
        old = media / "音频.MP3"
        old.write_bytes(out.read_bytes())
        rejected(rpc, "recoverDownloads", folder=".")
        assert rpc("recoverDownloads", folder=str(previous)) == {"added": 1, "skipped": 0}
        assert rpc("recoverDownloads", folder=str(media)) == {"added": 0, "skipped": 1}
    with Client(root, data) as rpc:
        [found] = rpc("state")["items"]
        assert found["platform"] == "saved" and found["status"] == "completed"
        assert rpc("exists", id=found["id"]) and Path(found["path"]).samefile(old)
        result = rpc("removeTasks", ids=[found["id"]], deleteFiles=True)
        assert result["removed"] == 1 and result["files"] == 0 and old.read_bytes() == out.read_bytes()
        print("PASS recover existing downloads, deduplicate across restarts and retain originals")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    version = json.loads((ROOT / "package.json").read_text("utf8"))["version"]
    cli.add_argument("--runtime", type=Path, default=ROOT / "release" / version / "portable/LiteSave/runtime")
    cli.add_argument("--online-speech", action="store_true")
    args = cli.parse_args()
    with tempfile.TemporaryDirectory(prefix="LiteSave-native-") as tmp:
        run(
            Path(tmp),
            args.runtime.resolve(),
            args.online_speech,
        )
