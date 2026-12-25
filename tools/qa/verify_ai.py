r"""Offline VideoDw AI smoke test. Explicitly run this script, never bundled with the app.

.venv\Scripts\python.exe tools\qa\verify_ai.py
.venv\Scripts\python.exe tools\qa\verify_ai.py --runtime src-tauri\runtime
.venv\Scripts\python.exe tools\qa\verify_ai.py --analysis
.venv\Scripts\python.exe tools\qa\verify_ai.py --serve-fixture
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import queue
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import contextmanager
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODELS = ("fixture-notes", "fixture-vision", "whisper-1")
SUBTITLE = "字幕提示，先观察彩色色块。"
SPEECH = "语音提示，请留意测试音。"
DOCUMENT = "文字记录，画面与音轨需要分别检查。"
CAPTION = "画面中有彩色测试图案和移动的几何图形。"
SUMMARY = "样片展示了彩色测试图案，可用来检查画面和音轨。"
QUESTION = "样片开始时要观察什么？"
ANSWER = "先观察画面中的彩色色块。"


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def report(text):
    print(text, flush=True)


def wire(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def jpeg(value):
    check(value.startswith("data:image/jpeg;base64,"), "expected a JPEG data URL")
    data = base64.b64decode(value.split(",", 1)[1], validate=True)
    check(data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"), "bad JPEG")


def reply(payload, stats):
    """Generate predictable responses tied to actual references in the request."""
    if "messages" in payload:
        system, message = payload["messages"][0]["content"], payload["messages"][-1]["content"]
    else:
        system, message = payload.get("instructions", ""), payload["input"][-1]["content"]
    images = []
    if isinstance(message, list):
        for item in message:
            if "image_url" in item:
                image = item["image_url"]
                images.append(image if isinstance(image, str) else image["url"])
        message = next(item["text"] for item in message if "text" in item)
    for image in images:
        jpeg(image)
    if message.strip() == "OK":
        return "OK"
    obj = json.loads(message)
    if "frames" in obj:
        frames = obj["frames"]
        check(len(images) == len(frames) > 0, "frame references did not match attached JPEGs")
        stats["frames"] += len(images)
        return wire({"frames": [{"ref": frame["ref"], "caption": CAPTION} for frame in frames]})
    rows = obj["records"]
    check(bool(rows), "model received no evidence")
    if "question" in obj:
        stats["ask"] += 1
        return wire({"answer": ANSWER, "citations": [row["ref"] for row in rows[:2]]})
    if '"events"' in system:
        stats["condense"] += 1
        return wire({"events": [{"ref": rows[0]["ref"], "text": SUMMARY}]})
    for marker, name in ((SUBTITLE, "subtitle"), (SPEECH, "speech"), (DOCUMENT, "text"), (CAPTION, "visual")):
        if marker in message:
            stats[name] += 1
    stats["notes"] += 1
    selected = rows[:2]
    chapters = [
        {"ref": row["ref"], "title": title, "body": body}
        for row, (title, body) in zip(
            selected,
            [
                ("观察彩色图案", "先辨认画面中的色块和几何图形。"),
                ("确认时间位置", "复查画面变化所在的时间点。"),
            ],
            strict=False,
        )
    ]
    return wire(
        {
            "title": "彩色样片检查记录",
            "summary": SUMMARY,
            "chapters": chapters,
            "points": ["观察画面中的彩色图案。", "核对素材的时间位置。"],
            "tags": ["测试样片", "音画检查"],
            "actions": ["回放开头的测试片段。"],
            "mindmap": [{"title": "素材复核", "children": ["色块和图形", "时间位置"]}],
        }
    )


def speech(body, content_type):
    mime = BytesParser(policy=default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + body
    )
    parts = {part.get_param("name", header="Content-Disposition"): part for part in mime.iter_parts()}
    audio = parts["file"]
    data = audio.get_payload(decode=True)
    check(audio.get_filename() == "audio.mp3" and len(data) > 512, "missing MP3 upload")
    check(data.startswith((b"ID3", b"\xff")), "expected encoded MP3")
    return {"text": SPEECH, "segments": [{"start": 0.5, "end": 3.5, "text": SPEECH}]}


class Fixture(BaseHTTPRequestHandler):
    """HTTP/1.0, loopback only. Never print or retain posted data or credentials."""

    def log_message(self, *args):
        pass

    def send(self, status, body):
        is_sse = isinstance(body, bytes)
        raw = body if is_sse else wire(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/event-stream" if is_sse else "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        try:
            self.connection.settimeout(12)
            secret = self.server.secret
            if secret:
                check(
                    self.headers.get("Authorization") == "Bearer " + secret,
                    "missing or incorrect Authorization",
                )
            route = self.path.removeprefix("/v1/")
            if self.command == "GET" and route == "models":
                self.send(200, {"object": "list", "data": [{"id": name, "object": "model"} for name in MODELS]})
                return
            if self.command != "POST" or route not in ("chat/completions", "responses", "audio/transcriptions"):
                self.send(404, {"error": {"code": "route_not_found"}})
                return
            size = int(self.headers.get("Content-Length", 0))
            check(0 < size <= 32 * 1024 * 1024, "invalid upload size")
            body = self.rfile.read(size)
            if secret:
                check(secret.encode() not in body, "credential appeared in provider payload")
            stats = self.server.stats
            stats[route] += 1
            if route == "audio/transcriptions":
                if getattr(self.server, "text_only", False):
                    self.send(404, {"error": {"code": "route_not_found"}})
                    return
                self.send(200, speech(body, self.headers["Content-Type"]))
                return
            payload = json.loads(body)
            if secret and payload.get("model") == "fixture-refused":
                # Only the disposable test token is deliberately echoed. The
                # public, manually started fixture never reads caller tokens.
                stats["refused"] += 1
                self.send(401, {"error": {"code": "invalid_api_key", "message": secret}})
                return
            if (
                route == "responses"
                and payload.get("stream")
                and payload.get("model") == "fixture-cli"
                and getattr(self.server, "cli", False)
            ):
                # The real CLI wraps the stdin prompt in a Responses input list.
                # Confirm its content without logging prompts or request headers.
                stats["cli"] += 1
                candidates = [
                    part["text"]
                    for row in payload.get("input", [])
                    if row.get("role") == "user"
                    for part in row.get("content", [])
                    if "text" in part and '"records"' in part["text"]
                ]
                check(bool(candidates), "missing CLI reference text")
                text = reply({"input": [{"content": candidates[-1]}]}, stats)
                item = {
                    "id": "msg_fixture",
                    "type": "message",
                    "status": "completed",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": text, "annotations": []}],
                }
                events = [
                    ("response.created", {"response": {"id": "resp_fixture", "status": "in_progress"}}),
                    (
                        "response.output_item.added",
                        {"item": {**item, "content": [], "status": "in_progress"}, "output_index": 0},
                    ),
                    (
                        "response.output_text.delta",
                        {"delta": text, "output_index": 0, "content_index": 0, "item_id": item["id"]},
                    ),
                    ("response.output_item.done", {"item": item, "output_index": 0}),
                    (
                        "response.completed",
                        {"response": {"id": "resp_fixture", "status": "completed", "output": [item]}},
                    ),
                ]
                self.send(
                    200,
                    "".join(
                        "event: " + name + "\ndata: " + wire({"type": name, **fields}) + "\n\n"
                        for name, fields in events
                    ).encode(),
                )
                return
            text = reply(payload, stats)
            if route == "responses":
                self.send(
                    200,
                    {
                        "status": "completed",
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [{"type": "output_text", "text": text}],
                            }
                        ],
                    },
                )
            elif payload.get("stream"):
                mid = len(text) // 2
                parts = [
                    wire({"choices": [{"index": 0, "delta": {"content": chunk}, "finish_reason": finish}]})
                    for chunk, finish in ((text[:mid], None), (text[mid:], "stop"))
                ]
                self.send(
                    200, ("".join("data: " + part + "\n\n" for part in parts) + "data: [DONE]\n\n").encode()
                )
            else:
                self.send(200, {"choices": [{"message": {"role": "assistant", "content": text}}]})
        except (ConnectionError, TimeoutError):
            return
        except Exception as exc:
            # Limit diagnostics to a fixed route, safe assertion text and exception type.
            detail = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
            self.server.errors.append(detail)
            print(f"[fixture] {detail}", file=sys.stderr, flush=True)
            self.send(400, {"error": {"code": "fixture_invalid_request"}})

    do_POST = do_GET


def fixture(secret):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    server.secret = secret
    server.stats = Counter()
    server.errors = []
    server.url = f"http://127.0.0.1:{server.server_port}/v1"
    return server


def samples(folder, bin_dir):
    video = folder / "彩色样片.mp4"
    subtitle = folder / "中文字幕.srt"
    document = folder / "中文记录.txt"
    subtitle.write_text(
        f"1\n00:00:00,400 --> 00:00:02,800\n{SUBTITLE}\n\n"
        "2\n00:00:03,200 --> 00:00:07,000\n接着核对图形的位置变化。\n",
        encoding="utf-8",
    )
    document.write_text(DOCUMENT, encoding="utf-8")
    subprocess.run(
        [
            bin_dir / "ffmpeg.exe",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=12:duration=8",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono:d=8",
            "-c:v",
            "mpeg4",
            "-q:v",
            "4",
            "-c:a",
            "aac",
            "-shortest",
            video,
        ],
        check=True,
        timeout=45,
    )
    stream_types = subprocess.check_output(
        [bin_dir / "ffprobe.exe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", video],
        timeout=20,
    )
    check({s["codec_type"] for s in json.loads(stream_types)["streams"]} == {"video", "audio"}, "bad test clip")
    return [
        ("subtitle", {"path": str(video), "subtitle": str(subtitle)}, "chat"),
        ("text", {"path": str(document)}, "responses"),
        ("speech", {"path": str(video)}, "chat"),
        ("visual", {"path": str(video)}, "responses"),
    ]


def runtime_paths(runtime):
    if runtime is None:
        python = ROOT / ".venv/Scripts/python.exe"
        return ROOT, python if python.is_file() else Path(sys.executable)
    path = runtime.resolve()
    if path.is_file():
        root = path.parent if (path.parent / "backend").is_dir() else ROOT
        return root, path
    return path, path / "python.exe"


def safe(data, secret, channel):
    check(
        secret.encode() not in data and secret.encode("utf-16le") not in data,
        f"plaintext credential in {channel}",
    )


class Worker:
    """Timed JSONL pipes for both the service and the isolated analysis worker."""

    def __init__(self, runtime, folder, secret):
        self.root, self.python = runtime_paths(runtime)
        self.data = folder / "app-data"
        self.output = folder / "exports"
        self.secret = secret
        self.bin_dir = ROOT / "tools/bin"
        check(
            self.python.is_file() and (self.root / "backend/entry.py").is_file(),
            "invalid Python runtime or backend",
        )
        self.data.mkdir()
        self.output.mkdir()
        from verify_package import stage_offline

        stage_offline(self.data, "ffmpeg", "speech")
        self.env = {
            k: v for k, v in os.environ.items() if not k.upper().startswith(("OPENAI_", "CODEX_", "VIDEODW_"))
        }
        self.env.update(VIDEODW_BIN=str(self.bin_dir), VIDEODW_DATA=str(self.data), PYTHONIOENCODING="utf-8")

    @contextmanager
    def start(self, mode):
        args = [self.python, "-B", "-u", "-X", "utf8", "-m", "backend.entry", mode]
        if mode == "core":
            from verify_package import RPC

            args = [RPC, self.root, self.data, self.output]
        with tempfile.TemporaryFile() as errors:
            proc = subprocess.Popen(
                args, cwd=self.root, env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors
            )
            lines = queue.Queue()

            def reader():
                for data in proc.stdout:
                    lines.put(data)
                lines.put(None)

            thread = threading.Thread(target=reader, daemon=True)
            thread.start()
            current = 0

            def request(action, payload=None):
                nonlocal current
                current += 1
                message = (
                    {"id": current, "action": action, "payload": payload or {}} if mode == "core" else payload
                )
                proc.stdin.write((wire(message) + "\n").encode())
                proc.stdin.flush()
                while True:
                    try:
                        raw = lines.get(timeout=45)
                    except queue.Empty:
                        raise RuntimeError(f"{action} timed out") from None
                    check(raw, f"{action} worker exited before replying")
                    safe(raw, self.secret, f"{action} response")
                    item = json.loads(raw)
                    if mode == "core":
                        check(item.get("id") == current, f"{action} response id mismatch")
                        check("error" not in item, f"{action} failed: {item.get('error')}")
                        return item["result"]
                    if item.get("event") == "progress":
                        report(f"  {item['progress']}% {item['stage']}")
                    else:
                        check(item.get("event") == "result", f"{action} failed: {item.get('message')}")
                        return item["data"]

            try:
                yield request
            finally:
                proc.stdin.close()
                try:
                    proc.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                thread.join(timeout=2)
                proc.stdout.close()
                errors.seek(0)
                stderr = errors.read()
                safe(stderr, self.secret, "backend stderr")
                if stderr:
                    print(stderr[-1800:].decode("utf8", "replace"), file=sys.stderr)
            check(proc.returncode == 0, f"{mode} exited with {proc.returncode}")


def wait_note(rpc, job_id):
    deadline = time.monotonic() + 90
    previous = None
    while time.monotonic() < deadline:
        jobs = rpc("state")["ai"]["jobs"]
        job = next((j for j in jobs if j["id"] == job_id), None)
        check(job, "queued job missing from state")
        stage = (job["status"], job.get("stage"), job.get("progress"))
        if stage != previous:
            report(f"  {stage[0]}  {stage[2]}% {stage[1]}")
            previous = stage
        if job["status"] in ("completed", "done", "succeeded"):
            return rpc("ai.note", {"id": job_id})
        if job["status"] in ("failed", "error", "cancelled", "canceled"):
            raise RuntimeError(f"analysis failed: {job.get('error') or job.get('message') or job.get('stage')}")
        time.sleep(0.12)
    raise RuntimeError(f"job did not finish, last progress {previous}")


def validate_note(note, source, images=None):
    check(note["source"] == source, f"expected {source} source, got {note.get('source')}")
    check(
        note["summary"] == SUMMARY and note["chapters"] and note["points"] and note["mindmap"], "invalid note"
    )
    if source == "visual":
        frames = note["frames"]
        check(len(frames) >= 2 and all(f["caption"] == CAPTION for f in frames), "missing frame descriptions")
        check(set(images) == {f["file"] for f in frames}, "JPEG map differs from note metadata")
        for value in images.values():
            jpeg(value)
        return
    marker = {"subtitle": SUBTITLE, "text": DOCUMENT, "speech": SPEECH}[source]
    check(marker in note["segments"][0]["text"], f"missing {source} transcript")
    if source != "text":
        expected = 0.4 if source == "subtitle" else 0.5
        check(abs(note["segments"][0]["start"] - expected) < 0.02, "transcript timing lost")


def validate_answer(result, note_id):
    check(result["answer"] == ANSWER and result["citations"], "missing answer or citations")
    for row in result["citations"]:
        check(row["id"] == note_id and row["start"] in (0.4, 3.2), "answer citation not tied to SRT")


def validate_export(path, kind, directory):
    file = Path(path)
    check(
        file.is_absolute() and file.resolve().is_relative_to(directory.resolve()),
        "export outside test directory",
    )
    check(file.suffix.lower() == "." + kind and file.is_file(), "missing export")
    data = file.read_bytes()
    if kind == "pdf":
        check(data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:] and len(data) > 500, "invalid PDF")
    else:
        text = data.decode("utf-8-sig")
        check(SUBTITLE in text and SUMMARY in text, f"{kind} export missing transcript or summary")


def probe_connections(rpc, profiles, stats):
    report("[core] models, text, vision, speech and redacted failure")
    models = rpc("ai.models", {"profile": {**profiles["chat"], "model": ""}})
    check(set(models) == set(MODELS), "model list differs from fixture")
    for purpose, kind, model in (
        ("text", "chat", MODELS[0]),
        ("vision", "responses", MODELS[1]),
        ("speech", "chat", MODELS[2]),
    ):
        result = rpc("ai.test", {"profile": {**profiles[kind], "model": model}, "purpose": purpose})
        check(result, f"{purpose} connection test returned no status")
    check(not stats["audio/transcriptions"], "speech connection test unexpectedly uploaded audio")
    try:
        rpc("ai.test", {"profile": {**profiles["chat"], "model": "fixture-refused"}})
    except RuntimeError as exc:
        check("ai.test failed" in str(exc) and stats["refused"] == 1, "expected a redacted 401 from ai.test")
    else:
        raise RuntimeError("connection test ignored HTTP 401")


def verify_linked_note(worker, folder, existing):
    # Seed one 1.x style completed record in the isolated fixture database.
    # The exact same local files already have a note, so neither a new download
    # nor a new AI call should be triggered by the auto-summary option.
    url = "https://www.bilibili.com/video/BV1Fb4111732"
    row = dict(
        id="fixture_download",
        url=url,
        index=None,
        title="合成样片",
        format="mp4",
        platform="bilibili",
        quality="best",
        subtitles=True,
        cover=False,
        directory=str(folder),
        status="completed",
        path=str(folder / "彩色样片.mp4"),
        extras=[str(folder / "中文字幕.srt")],
    )
    sig = json.dumps(
        [url, None, "mp4", "best", os.path.normcase(os.path.normpath(folder)), True, False, None],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    db = sqlite3.connect(worker.data / "videodw.sqlite3")
    with db:
        db.execute("INSERT INTO tasks VALUES(?,?,?,?)", (row["id"], row["status"], sig, json.dumps(row)))
    db.close()
    with worker.start("core") as rpc:
        result = rpc("add", {"items": [{**row, "subtitles": False}], "summary": True})
        check(not result["added"] and result["duplicates"], "completed task not reused")
        check(existing in result.get("analysis", {}).get("duplicates", []), "note not matched to old task")
        rpc("clear")
        check(rpc("ai.note", {"id": existing}), "clearing history damaged the knowledge base")
    report("[native] auto-summary reused attached subtitles and the existing note")


def verify(worker, server, folder, direct):
    cases = samples(folder, worker.bin_dir)
    profiles = {
        kind: {
            "name": "演示 " + kind,
            "kind": kind,
            "baseUrl": server.url,
            "apiKey": server.secret,
            "model": MODELS[0],
        }
        for kind in ("chat", "responses")
    }
    first = None
    if not direct:
        with worker.start("core") as rpc:
            probe_connections(rpc, profiles, server.stats)
            ids = {kind: rpc("ai.saveProfile", {"profile": p})["id"] for kind, p in profiles.items()}
            settings = {
                "profile": ids["chat"],
                "speechProfile": ids["chat"],
                "speechModel": MODELS[2],
                "visionProfile": ids["responses"],
                "visionModel": MODELS[1],
                "mode": "auto",
                "vision": False,
                "style": "notes",
                "language": "zh-Hans",
            }
            rpc("ai.configure", settings)
            state = rpc("state")["ai"]
            check(
                all(state["settings"].get(k) == v for k, v in settings.items()), "settings were not persisted"
            )
            check(
                len(state["profiles"]) == 2 and all(x.get("hasKey") for x in state["profiles"]),
                "profile round trip",
            )
            for source, spec, kind in cases:
                report(f"[core] {source} via {kind}")
                opts = options(source)
                opts["profile"] = ids[kind]
                start = rpc("ai.start", {"sources": [spec], "options": opts})
                check(len(start["added"]) == 1 and not start["duplicates"], "expected one new job")
                job_id = start["added"][0]
                note = wait_note(rpc, job_id)
                images = rpc("ai.images", {"id": job_id}) if source == "visual" else None
                validate_note(note, source, images)
                if source == "subtitle":
                    first = job_id
                    duplicate = rpc("ai.start", {"sources": [spec], "options": opts})
                    check(
                        not duplicate["added"] and duplicate["duplicates"] == [first], "duplicate was requeued"
                    )
                    check(
                        Path(rpc("ai.media", {"id": first})).samefile(spec["path"]), "incorrect playback source"
                    )
                    check(first in rpc("ai.search", {"query": "彩色色块"}), "note transcript not searchable")
            report("[core] ask and export")
            validate_answer(rpc("ai.ask", {"ids": [first], "question": QUESTION}), first)
            for kind in ("md", "txt", "pdf"):
                path = rpc(
                    "ai.export",
                    {"id": first, "kind": kind, "directory": str(worker.output), "transcript": True},
                )
                validate_export(path, kind, worker.output)
            rounded_path = rpc(
                "ai.export",
                {"id": first, "kind": "pdf", "directory": str(worker.output), "typeface": "rounded"},
            )
            validate_export(rounded_path, "pdf", worker.output)
            check(b"ReelInkRounded-heading" in Path(rounded_path).read_bytes(), "missing rounded heading font")
            for path in worker.data.rglob("*.sqlite*"):
                safe(path.read_bytes(), server.secret, "live SQLite or write-ahead log")
        # A fresh process exercises persistence, DPAPI and the note store.
        with worker.start("core") as rpc:
            validate_note(rpc("ai.note", {"id": first}), "subtitle")
            check(first in rpc("ai.search", {"query": "彩色色块"}), "lost transcript index after restart")
            check(not rpc("ai.search", {"query": "segments"}), "search matched an internal JSON field")
            validate_answer(rpc("ai.ask", {"ids": [first], "question": QUESTION}), first)
    else:
        for source, spec, kind in cases:
            report(f"[analysis] {source} via {kind}")
            job_folder = folder / source
            job = {
                **spec,
                "op": "note",
                "folder": str(job_folder),
                "settings": options(source),
                "profile": profiles[kind],
                "speech": {**profiles["chat"], "model": MODELS[2]},
                "vision": {**profiles["responses"], "model": MODELS[1]} if source == "visual" else None,
            }
            with worker.start("analysis") as run:
                note = run(source, job)
            images = {
                file.name: "data:image/jpeg;base64," + base64.b64encode(file.read_bytes()).decode()
                for file in job_folder.glob("frame-*.jpg")
            }
            validate_note(note, source, images)
            if source == "subtitle":
                first = {"id": "a" * 32, **note}
        with worker.start("analysis") as run:
            answer = run(
                "answer", {"op": "answer", "notes": [first], "question": QUESTION, "profile": profiles["chat"]}
            )
        validate_answer(answer, first["id"])
    if not direct:
        verify_linked_note(worker, folder, first)
    check(not server.errors, "fixture rejected requests")
    for key in (
        "subtitle",
        "text",
        "speech",
        "visual",
        "frames",
        "chat/completions",
        "responses",
        "audio/transcriptions",
        "ask",
    ):
        check(server.stats[key] > 0, f"missing fixture call for {key}")
    check(server.stats["audio/transcriptions"] == 1, "audio sent outside speech mode or retried")
    check(server.stats["notes"] == 4, "unexpected repeated note generation")
    for path in folder.rglob("*"):
        if path.is_file():
            safe(path.read_bytes(), server.secret, "test artifacts")
    report(f"PASS  {dict(server.stats)}")


def options(source):
    return {
        "mode": source if source in ("visual", "speech") else "auto",
        "style": "notes",
        "language": "zh-Hans",
        "vision": source == "visual",
    }


def main():
    parser = argparse.ArgumentParser(
        description="Verify AI analysis locally with synthetic media and no account."
    )
    parser.add_argument(
        "--runtime",
        type=Path,
        help="Packaged runtime directory or Python executable. Default: source checkout.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--serve-fixture", action="store_true", help="Only serve loopback API. Prints base URL. Ctrl+C to exit."
    )
    mode.add_argument(
        "--analysis", action="store_true", help="Exercise isolated analysis workers without the service."
    )
    args = parser.parse_args()
    if args.serve_fixture:
        with fixture("") as server:
            report(server.url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        return
    with (
        tempfile.TemporaryDirectory(prefix="VideoDw AI 中文 ") as temp,
        fixture("offline-" + secrets.token_hex(20)) as server,
    ):
        folder = Path(temp)
        worker = Worker(args.runtime, folder, server.secret)
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            verify(worker, server, folder, args.analysis)
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
