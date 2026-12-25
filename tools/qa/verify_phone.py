"""Isolated companion integration. Only remoteWeb contacts a fixed MDN video outside the test host."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import socket
import sqlite3
import ssl
import struct
import subprocess
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

from client import ROOT, Client
from verify_ai import ANSWER, MODELS, QUESTION, SUBTITLE, SUMMARY, fixture
from verify_package import stage_offline


def check_closed(port):
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                time.sleep(0.03)
        except OSError:
            return
    raise AssertionError("listener not closed")


def exact(link, length):
    data = bytearray()
    while len(data) < length:
        buf = link.recv(min(65536, length - len(data)))
        if not buf:
            raise EOFError()
        data.extend(buf)
    return data


def frame(link):
    (length,) = struct.unpack("!I", exact(link, 4))
    assert 1 <= length <= 16 * 1024 * 1024
    return json.loads(exact(link, length))


def label(result):
    return result.get("error", "invalid reply")


class Mobile:
    def __init__(self, data, code):
        _, host, port, pin, self.ticket = code.split("|")
        assert host == "127.0.0.1"
        self.port = int(port)
        self.key = secrets.token_hex(32)
        with closing(sqlite3.connect(data / "phone.sqlite3")) as db:
            (cert,) = db.execute("SELECT cert FROM identity").fetchone()
        assert hashlib.sha256(cert).hexdigest() == pin
        self.tls = ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(cert))

    def ask(self, action, payload=None, blob=None, reject=False):
        buf = json.dumps({"v": 1, "key": self.key, "action": action, "data": payload or {}}).encode()
        with socket.create_connection(("127.0.0.1", self.port), timeout=30) as transport:
            with self.tls.wrap_socket(transport, server_hostname="reelink.local") as link:
                link.settimeout(90)
                link.sendall(struct.pack("!I", len(buf)) + buf)
                reply = frame(link)
                if reject:
                    assert not reply["ok"], action
                    return reply.get("code")
                assert reply["ok"], label(reply)
                data = reply["data"]
                if blob is not None:
                    assert data["ready"]
                    link.sendall(blob)
                    final = frame(link)
                    assert final["ok"], label(final)
                    return final["data"]
                if action == "pull":
                    return data, exact(link, data["size"])
                return data

    def pair(self, rpc, allow=True):
        r = self.ask("pair", {"name": "QA Phone", "ticket": self.ticket})
        s = rpc("phone.status")
        assert "invitation" not in s and s["pending"]["id"] == r["id"]
        assert s["pending"]["check"] == r["check"] and re.fullmatch(r"\d{6}", r["check"])
        assert not self.ask("check")["approved"]
        rpc("phone.approve" if allow else "phone.deny", id=r["id"])
        if allow:
            assert self.ask("check")["approved"]
        else:
            assert self.ask("check", reject=True) == "auth"
        return r["id"]


def wait_for(test, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = test()
        if v:
            return v
        time.sleep(0.2)
    raise TimeoutError("Waiting for companion")


def prep(rpc, data):
    rpc.ready()
    stage_offline(data, "ffmpeg")
    rpc("component.install", id="ffmpeg")
    part = wait_for(
        lambda: next((p for p in rpc("component.list")["items"] if p["id"] == "ffmpeg" and not p["busy"]), None)
    )
    assert part["installed"], part["error"]
    assert not rpc("phone.status")["enabled"]
    rpc("phone.start", host="127.0.0.1", port=0)


def profiles(rpc, server, cli=None):
    ids = {}
    for kind in ("chat", "responses"):
        profile = dict(name="QA " + kind, model=MODELS[0], kind=kind, baseUrl=server.url, apiKey=server.secret)
        ids[kind] = rpc("ai.saveProfile", profile=profile)["id"]
    if cli:
        assert cli.is_file() and cli.name.lower() == "codex.exe"
        server.cli = True
        ids["codex"] = rpc(
            "ai.saveProfile",
            profile=dict(
                kind="codex",
                name="CLI (loopback fixture)",
                cliPath=str(cli.resolve()),
                baseUrl=server.url,
                apiKey=server.secret,
                model="fixture-cli",
            ),
        )["id"]
    rpc(
        "ai.configure",
        profile=ids["chat"],
        speechProfile=ids["chat"],
        speechModel=MODELS[2],
        visionProfile=ids["responses"],
        visionModel=MODELS[1],
        mode="auto",
        style="notes",
        vision=False,
        language="zh-Hans",
    )
    return ids


def analysis(rpc, server, mobile, device, upload, task, ids):
    def state():
        result = mobile.ask("state", {"ai": True})
        wire = json.dumps(result)
        assert not any(
            k in wire
            for k in ("baseUrl", "apiKey", "cliPath", "cookies", "directory", server.secret, server.url)
        )
        return result

    def guarded():
        view = state()
        assert not view["allowed"] and not {"jobs", "profiles", "settings"}.intersection(view)
        for action in ("start", "ask", "note", "edit", "search", "image", "import", "action"):
            mobile.ask("ai." + action, {"taskId": task}, reject=True)
        mobile.ask("add", {"items": [{"receipt": upload, "format": "srt"}], "summary": {}}, reject=True)
        mobile.ask("phone.analysis", {"id": device, "enabled": True}, reject=True)

    guarded()
    assert rpc("phone.analysis", id=device, enabled=True)["devices"][0]["ai"]
    assert not mobile.ask("state")["allowed"]
    view = state()
    assert view["allowed"] and view["vision"] and view["speech"] == "api"
    assert {p["kind"] for p in view["profiles"]} == set(ids)
    assert view["settings"]["profile"] == ids["chat"]
    opts = {**view["settings"], "mode": "subtitle"}
    started = mobile.ask("ai.start", {"receipt": upload, "options": opts})
    (key,) = started["added"]

    def done(identifier):
        return next(
            (x for x in state()["jobs"] if x["id"] == identifier and x["status"] in ("completed", "failed")),
            None,
        )

    job = wait_for(lambda: done(key))
    assert job["status"] == "completed", job
    note = mobile.ask("ai.note", {"id": key})
    assert note["summary"] == SUMMARY and note["segments"][0]["text"] == SUBTITLE
    assert "sourceUrl" not in note and "path" not in note
    duplicate = mobile.ask("ai.start", {"receipt": upload, "options": opts})
    assert duplicate["duplicates"] == [key] and not duplicate["added"]
    patch = {
        "id": key,
        "updatedAt": note["updatedAt"],
        "favorite": True,
        "memo": "手机验收标记",
        "title": "新标题",
    }
    edited = mobile.ask("ai.edit", patch)
    assert edited["favorite"] and edited["memo"] == patch["memo"] and edited["title"] == patch["title"]
    mobile.ask("ai.edit", {**patch, "memo": "禁止覆盖"}, reject=True)
    assert key in mobile.ask("ai.search", {"query": "手机验收标记"})
    answer = mobile.ask("ai.ask", {"ids": [key], "question": QUESTION, "profile": ids["responses"]})
    assert answer["answer"] == ANSWER and answer["citations"]
    refreshed = mobile.ask("ai.note", {"id": key})
    assert refreshed["chat"][-1]["content"] == ANSWER and refreshed["updatedAt"] > edited["updatedAt"]
    mobile.ask("ai.edit", {**patch, "updatedAt": edited["updatedAt"]}, reject=True)
    clone = mobile.ask(
        "ai.import", {**refreshed, "title": "本机另存", "path": "discarded", "sourceUrl": "discarded"}
    )
    assert clone["id"] != key and clone["id"] in mobile.ask("ai.search", {"query": "本机另存"})
    cloned = mobile.ask("ai.note", {"id": clone["id"]})
    assert (
        cloned["summary"] == SUMMARY
        and cloned["memo"] == patch["memo"]
        and cloned["chat"][-1]["content"] == ANSWER
    )
    assert cloned["chat"][-1]["citations"] == [
        {"id": clone["id"], "start": c["start"]} for c in answer["citations"]
    ]
    assert "discarded" not in json.dumps(cloned)
    mobile.ask("ai.import", {"title": "空白", "summary": ""}, reject=True)
    mobile.ask(
        "ai.import",
        {"title": "格式错误", "summary": "测试", "segments": [{"start": 3, "end": 1, "text": "x"}]},
        reject=True,
    )
    mobile.ask("ai.image", {"id": key, "file": "other.jpg"}, reject=True)
    assert server.stats["notes"] == 1 and server.stats["ask"] == 1 and not server.errors
    if "codex" in ids:
        start = mobile.ask("ai.start", {"taskId": task, "options": {**opts, "profile": ids["codex"]}})
        (cli_key,) = start["added"]
        cli_job = wait_for(lambda: done(cli_key))
        assert cli_job["status"] == "completed", (cli_job["error"], server.errors, server.stats)
        assert mobile.ask("ai.note", {"id": cli_key})["summary"] == SUMMARY
        assert server.stats["cli"] == 1 and server.stats["subtitle"] == 2 and not server.errors
        print(
            "PASS actual Codex CLI process, isolated CODEX_HOME, local-only Responses stream, task summary",
            flush=True,
        )
    assert not rpc("phone.analysis", id=device, enabled=False)["devices"][0]["ai"]
    guarded()
    print(
        "PASS consent, private profiles, AI from upload, duplicate, edit conflict, Q&A, search, validated sync, consent withdrawn",
        flush=True,
    )


def protocol(rpc, data, server, ids):
    def invite():
        return Mobile(data, rpc("phone.invite")["invitation"]["code"])

    denied = invite()
    assert denied.ask("state", reject=True) == "auth"
    denied.pair(rpc, False)
    approved = invite()
    device = approved.pair(rpc)
    assert denied.ask("pair", {"name": "old", "ticket": denied.ticket}, reject=True) == "request"
    snapshot = approved.ask("state")
    assert not snapshot["items"]
    assert all(k not in json.dumps(snapshot) for k in ("apiKey", "baseUrl", "cliPath", "cookies", "directory"))
    approved.ask("configure", {"quality": "720"}, reject=True)
    approved.ask("open", {}, reject=True)
    approved.ask("removeTasks", {"ids": []}, reject=True)
    print("PASS paired, refused, single-use, public fields and remote command allowlist", flush=True)
    assert len(approved.ask("links", {"text": "BV1xx411c7mD https://youtu.be/abcdefghijk"})) == 2
    payload = b"1\n00:00:00,100 --> 00:00:01,200\n" + (SUBTITLE + "\n\n").encode()
    upload = approved.ask("push", {"name": "轻存.srt", "size": len(payload)}, payload)
    assert approved.ask("state")["inbox"][0]["id"] == upload["id"]
    second = invite()
    second.pair(rpc)
    assert not second.ask("state")["inbox"]
    second.ask("inspect", {"receipt": upload["id"]}, reject=True)
    assert second.ask("unpair")
    second.ask("state", reject=True)
    job = approved.ask("add", {"items": [{"receipt": upload["id"], "format": "srt"}]})
    task = job["added"][0]

    def done():
        return next(
            (
                r
                for r in approved.ask("state")["items"]
                if r["id"] == task and r["status"] in ("completed", "failed")
            ),
            None,
        )

    status = wait_for(done)
    assert status["status"] == "completed", status
    assert "path" not in status and "url" not in status
    desc, received = approved.ask("pull", {"id": task})
    assert desc["ext"] == "srt" and SUBTITLE in received.decode("utf-8-sig")
    pc = next(row for row in rpc("bootstrap")["items"] if row["id"] == task)
    assert received == Path(pc["path"]).read_bytes()
    analysis(rpc, server, approved, device, upload["id"], task, ids)
    rpc("phone.revoke", id=device)
    assert approved.ask("check", reject=True) == "auth"
    print(
        "PASS links, upload, per-device receipts, conversion, exact download bytes, unpair and revoke",
        flush=True,
    )
    return approved.port


def after_restart(root, data):
    # Test a fresh process reading a saved task that has a separate SRT file.
    with closing(sqlite3.connect(data / "videodw.sqlite3")) as db:
        (row,) = db.execute("SELECT data FROM tasks WHERE status='completed' LIMIT 1").fetchone()
        item = json.loads(row)
        extra = Path(item["directory"]) / "phone-qa-attachment.srt"
        body = b"1\n00:00:00,500 --> 00:00:02,000\nCaption\n\n"
        extra.write_bytes(body)
        item["extras"] = [str(extra)]
        db.execute("UPDATE tasks SET data=? WHERE id=?", (json.dumps(item), item["id"]))
        db.commit()
    with Client(root, data) as rpc:
        rpc.ready()
        assert not rpc("phone.status")["enabled"]
        rpc("phone.start", host="127.0.0.1", port=0)
        client = Mobile(data, rpc("phone.invite")["invitation"]["code"])
        client.pair(rpc)
        rpc("phone.stop")
        check_closed(client.port)
    with Client(root, data) as rpc:
        rpc.ready()
        status = rpc("phone.status")
        assert len(status["devices"]) == 1 and not status["enabled"]
        client.port = rpc("phone.start", host="127.0.0.1", port=0)["port"]
        assert client.ask("check")["approved"]
        listing = client.ask("state")["items"]
        row = next(r for r in listing if r["id"] == item["id"])
        assert row["attachments"] == [{"index": 1, "format": "srt"}]
        assert client.ask("pull", {"id": item["id"], "index": 1})[1] == body
        client.ask("pull", {"id": item["id"], "index": 2}, reject=True)
        client.ask("unpair")
        print("PASS restart defaults off, retained pairing identity, confirmed attachment content and bounds")


def qr_arg(qr):
    n = qr["size"]
    bits = bytearray((n * n + 7) // 8)
    for xx, yy in re.findall(r"M(\d+) (\d+)h1v1h-1z", qr["path"]):
        index = int(yy) * n + int(xx)
        bits[index // 8] |= 1 << (index % 8)
    return str(n) + "_" + base64.urlsafe_b64encode(bits).decode()


def android(rpc, avd, port, suite):
    assert re.fullmatch("emulator-[0-9]+", avd), "only disposable emulators are supported"
    adb = [str(Path(os.environ["ANDROID_HOME"]) / "platform-tools/adb.exe"), "-P", str(port), "-s", avd]
    name = subprocess.check_output([*adb, "emu", "avd", "name"], timeout=30)
    assert b"InkQ30" in name, "use a dedicated InkQ30 AVD; this test writes only test data"
    status = rpc("phone.invite")
    qr = status["invitation"]["qr"]
    args = [
        "am",
        "instrument",
        "-w",
        "-r",
        "-e",
        "test",
        suite,
        "-e",
        "qr",
        qr_arg(qr),
        "app.reelink.mobile/.Probe",
    ]
    proc = subprocess.Popen([*adb, "shell", *args], stdout=subprocess.PIPE)
    try:

        def approval():
            if proc.poll() is not None:
                raise AssertionError(proc.communicate()[0].decode("utf8", "replace"))
            return rpc("phone.status").get("pending")

        pending = wait_for(approval)
        current = rpc("phone.approve", id=pending["id"])
        assert current["devices"][0]["id"] == pending["id"]
        if suite == "remoteAI":
            rpc("phone.analysis", id=pending["id"], enabled=True)
        output = proc.communicate(timeout=840)[0].decode("utf-8", "replace")
        print(output.replace(pending["check"], "[match]"), flush=True)
        assert "PASS " + suite in output and pending["check"] in output and "INSTRUMENTATION_CODE: -1" in output
        if suite in ("remote", "remoteWeb"):
            task = next(r for r in rpc("bootstrap")["items"] if r["status"] == "completed")
            assert hashlib.sha256(Path(task["path"]).read_bytes()).hexdigest() in output
            print("PASS Android MediaStore file identical to Windows output")
        assert not rpc("phone.status")["devices"]
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
    return status["port"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, default=ROOT / "src-tauri/runtime")
    parser.add_argument(
        "--codex-cli", type=Path, help="Optional local CLI for use with isolated loopback test service"
    )
    parser.add_argument("--emulator")
    parser.add_argument("--port", type=int, default=5045)
    parser.add_argument("--suite", choices=("remote", "remoteAI", "remoteWeb"), default="remote")
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="LiteSave-phone-", dir=ROOT / ".build") as tmp:
        data = Path(tmp)
        with Client(opts.runtime.resolve(), data) as rpc:
            prep(rpc, data)
            with fixture("offline-" + secrets.token_hex(18)) as server:
                thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
                thread.start()
                try:
                    ids = profiles(rpc, server, opts.codex_cli)
                    if opts.emulator:
                        port = android(rpc, opts.emulator, opts.port, opts.suite)
                        if opts.suite == "remoteAI" and opts.codex_cli:
                            assert server.stats["cli"] == 1 and not server.errors
                    else:
                        port = protocol(rpc, data, server, ids)
                finally:
                    server.shutdown()
                    thread.join()
            rpc("phone.stop")
            check_closed(port)
            print("PASS server stopped", flush=True)
        if not opts.emulator:
            after_restart(opts.runtime.resolve(), data)


if __name__ == "__main__":
    main()
