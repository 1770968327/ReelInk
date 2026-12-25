"""Smoke-test a standalone Windows folder without relying on developer PATH or network."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RPC = ROOT / "src-tauri/target/release/examples/reelink_rpc.exe"


def stage_offline(data, *names):
    offline = data / "offline"
    offline.mkdir(exist_ok=True, parents=True)
    for part in json.loads((ROOT / "src-tauri/resources/components.json").read_text("utf-8")):
        if part["id"] in names:
            for a in part["assets"]:
                cached = ROOT / ".build/downloads" / a["name"]
                if cached.is_file():
                    shutil.copyfile(cached, offline / a["name"])
                else:
                    import zipfile

                    version = json.loads((ROOT / "package.json").read_text("utf8"))["version"]
                    bundle = ROOT / "release" / version / "offline" / f"LiteSave-{version}-x64-components.zip"
                    with (
                        zipfile.ZipFile(bundle) as z,
                        z.open("offline/" + a["name"]) as src,
                        (offline / a["name"]).open("wb") as dst,
                    ):
                        shutil.copyfileobj(src, dst)


def verify(folder: Path) -> None:
    folder = folder.resolve()
    runtime = folder / "runtime"
    tools = ROOT / "tools/bin"
    assert not (runtime / "tools/bin").exists()
    exe = folder / "LiteSave.exe"
    assert exe.is_file() and exe.stat().st_size > 1_000_000
    assert (folder / "使用说明.txt").is_file()
    assert (folder / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()
    for name in ("mist.png", "graphite.png", "display.ttf", "rounded-heading.ttf"):
        asset = runtime / "backend" / name
        assert asset.is_file() and asset.stat().st_size > 1000
    for name in (
        "shadcn-MIT.txt",
        "UI-components.txt",
        "NotoSerifSC-OFL.txt",
        "NotoSansSC-OFL.txt",
        "975Yuan-OFL.txt",
        "Nunito-OFL.txt",
        "Taste-Skill-MIT.txt",
        "FFmpeg-LGPL-3.txt",
        "Deno-MIT.txt",
        "Photographs.json",
    ):
        assert (folder / "licenses" / name).is_file()
    assert not list(runtime.rglob("*.pyc"))
    assert not list(runtime.rglob("*.sqlite*"))
    versions = json.loads((runtime / "versions.json").read_text("utf-8"))
    with tempfile.TemporaryDirectory(prefix="VD-离线验收 ") as temporary:
        root = Path(temporary)
        src = root / "素材 目录"
        src.mkdir()
        data = root / "状态"
        output = root / "输出 视频"
        win = Path(os.environ["SystemRoot"])
        # No Python packages, Node, cargo, Deno or FFmpeg from developer PATH.
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith(("PYTHON", "VIDEODW", "DENO", "VIRTUAL_ENV"))
        }
        env.update(
            PATH=f"{win / 'System32'};{win}",
            VIDEODW_BIN=str(tools),
            VIDEODW_DATA=str(data),
            DENO_DIR=str(root / "deno-cache"),
            TEMP=str(root),
            TMP=str(root),
        )

        def run(name, *args):
            return subprocess.check_output(
                [tools / (name + ".exe"), *args], cwd=root, env=env, timeout=45
            ).decode("utf-8")

        for name in ("ffmpeg", "ffprobe", "deno"):
            print(run(name, "--version" if name == "deno" else "-version").splitlines()[0])
        sub = src / "测试 字幕.srt"
        sub.write_text(
            "1\n00:00:00,000 --> 00:00:01,600\n示例字幕\n\n2\n00:00:01,650 --> 00:00:02,990\nLocal media\n",
            encoding="utf-8",
        )
        sample = src / "片段 & 01.mkv"
        run(
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=240x160:rate=12:duration=3",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono:d=3",
            "-i",
            sub,
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-c:s",
            "srt",
            sample,
        )
        original = hashlib.sha256(sample.read_bytes()).hexdigest()
        stage_offline(data, "ffmpeg")
        p = subprocess.Popen(
            [RPC, runtime, data, output],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=runtime,
            env=env,
        )
        n = 0
        reader = concurrent.futures.ThreadPoolExecutor(max_workers=1)

        def call(method: str, **options):
            nonlocal n
            n += 1
            wire = json.dumps(dict(id=n, action=method, payload=options), ensure_ascii=False) + "\n"
            p.stdin.write(wire.encode("utf-8"))
            p.stdin.flush()
            line = reader.submit(p.stdout.readline).result(timeout=55)
            if not line:
                raise RuntimeError("Service closed before replying")
            reply = json.loads(line)
            assert reply.get("id") == n
            if "error" in reply:
                raise RuntimeError(reply["error"])
            return reply["result"]

        try:
            state = call("state")
            assert not state["items"] and state["engine"] == versions["yt-dlp"]
            assert state["settings"]["directory"] == str(output)
            assert (
                len(
                    call(
                        "links",
                        text="分享 https://www.youtube.com/watch?v=aqz-KE-bpKQ https://x.com/NASA/status/123456789 https://www.douyin.com/video/7408409724804254995 BV1Fb4111732",
                    )
                )
                == 4
            )
            assert not any(p["installed"] for p in call("component.list")["items"])
            result = call("inspect", key="local-smoke", file=str(sample))[0]
            assert [p["id"] for p in call("component.list")["items"] if p["installed"]] == ["ffmpeg"]
            assert result["availableFormats"] == ["mp4", "mp3", "cover", "srt"]
            items = [dict(result, format=fmt) for fmt in result["availableFormats"]]
            reply = call("add", items=[*items, items[0]])
            assert (len(reply["added"]), len(reply["duplicates"])) == (4, 1)
            assert call("group", local=True, op="pause") == 4
            assert all(t["status"] == "paused" for t in call("state")["items"])
            assert call("group", local=True, op="resume") == 4
            until = time.monotonic() + 80
            while time.monotonic() < until:
                current = call("state")["items"]
                problems = [t["error"] for t in current if t["status"] == "failed"]
                if problems:
                    raise RuntimeError(problems)
                if all(t["status"] == "completed" for t in current):
                    break
                time.sleep(0.2)
            else:
                raise TimeoutError("Packaged tools did not finish")
            for task in current:
                file = Path(task["path"])
                assert call("exists", id=task["id"]) and file.stat().st_size == task["total"] > 0
                # TEMP can be a DOS 8.3 alias for the same long path.
                assert file.parent.samefile(output), (file.parent, output)
                if task["format"] == "mp4":
                    frames = call("frames", id=task["id"])
                    assert len(frames) == 3 and all(
                        f["image"].startswith("data:image/jpeg;base64,/9j/") for f in frames
                    )
                    run(
                        "ffmpeg",
                        "-v",
                        "error",
                        "-xerror",
                        "-nostdin",
                        "-i",
                        file,
                        "-map",
                        "0:v:0",
                        "-map",
                        "0:a:0",
                        "-f",
                        "null",
                        "-",
                    )
                if task["format"] == "srt":
                    assert "示例字幕" in file.read_text("utf-8-sig")
                print(task["format"], task["total"], "bytes")
            call("clear")
            assert not call("state")["items"] and all(Path(t["path"]).is_file() for t in current)
            assert original == hashlib.sha256(sample.read_bytes()).hexdigest()
            assert not list(runtime.rglob("*.pyc"))
            print("Independent runtime smoke test passed", folder.name, flush=True)
        finally:
            p.stdin.close()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            reader.shutdown()
            err = p.stderr.read()
            p.stdout.close()
            p.stderr.close()
            if p.returncode:
                raise RuntimeError(err[-800:].decode("utf-8", "replace"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    verify(cli.parse_args().folder)
