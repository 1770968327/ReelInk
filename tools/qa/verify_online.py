"""Optional opt-in test for four metadata adapters and Blender's CC film."""

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

EXAMPLES = [
    "https://www.youtube.com/watch?v=aqz-KE-bpKQ",
    "https://x.com/NASAPersevere/status/1363929492138254340",
    "https://www.douyin.com/video/7408409724804254995",
    "https://www.bilibili.com/video/BV1Fb4111732",
]
ROOT = Path(__file__).resolve().parents[2]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--runtime", type=Path, help="Use the bundled runtime instead of the source tree.")
    p.add_argument(
        "--download", action="store_true", help="Save and verify Blender Foundation's open film temporarily."
    )
    args = p.parse_args()
    base = args.runtime.resolve() if args.runtime else ROOT
    from verify_package import RPC

    ffprobe = ROOT / "tools/bin/ffprobe.exe"
    n = 0
    with tempfile.TemporaryDirectory(prefix="videodw-smoke-") as temp:
        proc = subprocess.Popen(
            [RPC, base, temp, temp],
            cwd=base,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env={**os.environ, "VIDEODW_BIN": str(ffprobe.parent)},
        )

        def invoke(action, **params):
            nonlocal n
            n += 1
            proc.stdin.write((json.dumps(dict(id=n, action=action, payload=params)) + "\n").encode())
            proc.stdin.flush()
            reply = json.loads(proc.stdout.readline())
            assert reply["id"] == n
            if "error" in reply:
                raise RuntimeError(reply["error"])
            return reply["result"]

        try:
            engine = invoke("state")["engine"]
            print("Engine", engine)
            resolved = {}
            issues = []
            for k, url in enumerate(EXAMPLES):
                try:
                    start = time.monotonic()
                    row = invoke("inspect", key=f"site-{k}", url=url)[0]
                    assert row["duration"] > 0 and row["title"] and row["platform"]
                    resolved[k] = row
                    print(
                        row["platform"],
                        int(row["duration"]),
                        row["qualities"],
                        row["watermark"],
                        round(time.monotonic() - start, 1),
                    )
                except Exception as err:
                    issues.append(str(err))
                    print("Metadata failure", k, err)
                if not k:
                    print("Components", invoke("component.list"))
            if args.download and 0 in resolved:
                film = dict(resolved[0], quality="360", format="mp4", cover=True)
                invoke("add", items=[film])
                until = time.monotonic() + 480
                prev = None
                while time.monotonic() < until:
                    row = invoke("state")["items"][0]
                    report = (row["status"], row.get("stage"), round(row["progress"]))
                    if prev != report:
                        print(*report)
                        prev = report
                    if row["status"] == "failed":
                        raise RuntimeError(row["error"])
                    if row["status"] == "completed":
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError("Timed out")
                path = Path(row["path"])
                info = json.loads(
                    subprocess.check_output(
                        [
                            str(ffprobe),
                            "-v",
                            "error",
                            "-show_entries",
                            "stream=codec_type,codec_name,width,height:format=duration",
                            "-of",
                            "json",
                            str(path),
                        ]
                    )
                )
                assert {"audio", "video"} <= {i["codec_type"] for i in info["streams"]}
                assert abs(float(info["format"]["duration"]) - film["duration"]) < 2
                print("Verified", path.stat().st_size, info, len(row.get("extras", [])), row.get("warning", ""))
            if issues:
                raise RuntimeError(issues)
        finally:
            proc.stdin.close()
            proc.wait(timeout=15)
            proc.stdout.close()


if __name__ == "__main__":
    main()
