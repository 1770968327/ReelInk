"""Exercise 404 -> local Whisper -> text-only chat using an isolated synthetic speech sample."""

from __future__ import annotations

import argparse
import secrets
import subprocess
import tempfile
import threading
from pathlib import Path

from verify_ai import Worker, check, fixture, report, wait_note


def verify(worker, server, sample, phrase):
    video = worker.output / "本机转写 & 时间测试.mp4"
    subprocess.run(
        [
            worker.bin_dir / "ffmpeg.exe",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=skyblue:size=320x180:rate=12:duration=32",
            "-i",
            sample,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-map_metadata",
            "-1",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-shortest",
            "-t",
            "30",
            video,
        ],
        check=True,
        timeout=30,
    )
    server.text_only = True
    with worker.start("core") as rpc:
        ai = rpc("state")["ai"]
        check(
            ai.get("localSpeechAvailable") and ai["settings"]["speechProfile"] == "local-whisper",
            "missing local speech",
        )
        remote = rpc(
            "ai.saveProfile",
            {
                "profile": {
                    "name": "Text-only test",
                    "kind": "chat",
                    "baseUrl": server.url,
                    "model": "fixture-notes",
                    "apiKey": server.secret,
                }
            },
        )
        rpc(
            "ai.configure", {"profile": remote["id"], "speechProfile": remote["id"], "speechModel": "whisper-1"}
        )
        source = {"path": str(video)}
        job = rpc("ai.start", {"sources": [source], "options": {"mode": "auto"}})["added"][0]
        try:
            wait_note(rpc, job)
        except RuntimeError as exc:
            check("404" in str(exc) and "audio/transcriptions" in str(exc), "ASR error not identified")
        else:
            raise RuntimeError("text-only provider unexpectedly accepted audio")
        row = rpc("state")["ai"]["jobs"][0]
        check(row["failedAt"].startswith("在线转写"), "failed ASR stage missing")
        report("[retry] local Whisper, unchanged chat connection")
        rpc("ai.action", {"id": job, "op": "retryLocal"})
        note = wait_note(rpc, job)
        check(note["localSpeech"] and note["source"] == "speech", "unexpected source")
        check(phrase.casefold() in "".join(s["text"] for s in note["segments"]).casefold(), "speech mismatch")
        check(note["segments"][0]["end"] > note["segments"][0]["start"] >= 0, "missing timestamps")
        check(rpc("state")["ai"]["settings"]["speechProfile"] == remote["id"], "other settings changed")
        rpc("ai.configure", {"speechProfile": "local-whisper"})
    with worker.start("core") as rpc:
        state = rpc("state")["ai"]
        check(state["settings"]["speechProfile"] == "local-whisper", "preference lost after restart")
        check(job in rpc("ai.search", {"query": phrase}), "transcript not searchable")
        check(rpc("ai.start", {"sources": [source]})["duplicates"] == [job], "unexpected repeat")
        check(
            server.stats["audio/transcriptions"] == 1 and server.stats["chat/completions"] == 1,
            "additional requests",
        )
        check(server.stats["notes"] == 1 and not server.errors, "failed loopback fixture")
    report(
        "PASS  404 handled, speech verified, one local retry, no audio re-upload, original text service, restart and dedup"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path)
    parser.add_argument(
        "--sample", type=Path, required=True, help="A synthetic short speech clip, e.g. a test WAV."
    )
    parser.add_argument("--phrase", default="语音识别")
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory(prefix="VideoDw 本机转写 ") as tmp,
        fixture("test-" + secrets.token_hex(16)) as server,
    ):
        worker = Worker(args.runtime, Path(tmp), server.secret)
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            verify(worker, server, args.sample.resolve(), args.phrase)
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
