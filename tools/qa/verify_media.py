"""Run real download checks using only media the tester can save."""

import argparse
import base64
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def verify(runtime: Path, url: str, quality: str, audio: bool, cover: bool, frames: bool = False):
    with tempfile.TemporaryDirectory(prefix="VideoDw 中文样片 ") as temp:
        task = {
            "url": url,
            "id": "af8301" * 5 + "ab",
            "directory": temp,
            "format": "mp4",
            "quality": quality,
            "cover": cover,
            "subtitles": False,
        }
        tools = ROOT / "tools/bin"
        env = {**os.environ, "VIDEODW_BIN": str(tools), "VIDEODW_DATA": temp}

        def run(mode, data, timeout=140):
            p = subprocess.run(
                [runtime / "python.exe", "-B", "-u", "-m", "backend.entry", mode],
                cwd=runtime,
                env=env,
                capture_output=True,
                check=True,
                text=True,
                encoding="utf-8",
                input=json.dumps(data) + "\n",
                timeout=timeout,
            )
            res = json.loads(p.stdout.strip().splitlines()[-1])
            if "error" in res:
                raise ValueError(res["error"])
            return res

        meta = run("probe", {"url": url})["results"][0]
        print(
            meta["platform"],
            meta["title"][:68],
            meta["author"][:22],
            meta["duration"],
            meta["qualities"],
            meta["watermark"],
            flush=True,
        )
        result = run("worker", {**meta, **task}, timeout=480)
        assert result["type"] == "done"
        path = Path(result["path"])
        assert path.is_file() and path.suffix.lower() == ".mp4"
        info = json.loads(
            subprocess.check_output(
                [
                    tools / "ffprobe.exe",
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=codec_type,codec_name,width,height:format=duration",
                    "-of",
                    "json",
                    path,
                ]
            )
        )
        kinds = {s["codec_type"] for s in info["streams"]}
        assert "video" in kinds and ("audio" in kinds or not audio)
        if meta["duration"] > 0:
            assert abs(float(info["format"]["duration"]) - meta["duration"]) < 2.5
        if cover:
            assert result.get("extras"), result.get("warning")
        if frames:
            # Run the very same sampling function as the desktop dialog. Its
            # JPEG payloads can be visually inspected outside the package.
            check = (
                "from backend.media_files import sample_frames; import json,sys; "
                "from pathlib import Path;print(json.dumps(sample_frames(Path(sys.argv[1]))))"
            )
            samples = json.loads(
                subprocess.check_output(
                    [runtime / "python.exe", "-B", "-c", check, path], cwd=runtime, env=env, timeout=70
                )
            )
            dest = ROOT / ".build" / "frame-samples"
            dest.mkdir(exist_ok=True, parents=True)
            for i, frame in enumerate(samples):
                (dest / f"{meta['platform']}-{i}.jpg").write_bytes(
                    base64.b64decode(frame["image"].split(",")[1])
                )
            print("Sample times", [frame["seconds"] for frame in samples])
        print(
            "Verified",
            path.stat().st_size,
            info,
            len(result.get("extras", [])),
            result.get("warning", ""),
            flush=True,
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("url", nargs="+")
    p.add_argument("--runtime", type=Path, default=ROOT / "src-tauri" / "runtime")
    p.add_argument("--quality", default="360")
    p.add_argument("--cover", action="store_true")
    p.add_argument(
        "--frames", action="store_true", help="Keep sample frames in .build/frame-samples for local QA."
    )
    p.add_argument("--audio", action="store_true", help="Require a non-silent source with an audio stream.")
    args = p.parse_args()
    for url in args.url:
        start = time.monotonic()
        verify(args.runtime.resolve(), url, args.quality, args.audio, args.cover, args.frames)
        print("Time", round(time.monotonic() - start, 2))


if __name__ == "__main__":
    main()
