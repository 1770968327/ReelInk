"""Offline checks for AIHub transactions, persisted jobs and explicit input boundaries."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from backend import ai_hub
from backend.ai_hub import AIHub
from tests.native_fixture import FixtureQueue
from tests.test_queue import WORKER, sample, until
from tools.qa import verify_ai

# No shell, provider or real user input. A gate lets the tests intervene while a
# real worker process owns the job. The audit only records safe synthetic data.
ANALYZER = r"""
import json, pathlib, sys, time
root = pathlib.Path(sys.argv[1])
req=json.loads(sys.stdin.buffer.readline())
def emit(event,**data):
    print(json.dumps(dict(event=event,**data)),flush=True)
op=req["op"]
if op=="answer":
    (root/"asking").touch()
    gate="hold-ask"
else:
    gate="hold"
    path = pathlib.Path(req["path"])
    record={
        "file":path.name,"subtitle":pathlib.Path(req["subtitle"]).name,
        "model":req["profile"]["model"],
        "speech":bool(req.get("speech")),"vision":bool(req.get("vision")),
    }
    with (root/"runs.jsonl").open("a",encoding="utf8") as f:
        f.write(json.dumps(record)+"\n")
    emit("progress",stage="准备数据",progress=43)
    emit("progress",stage="等待处理",progress=9)
deadline=time.monotonic()+15
while (root/gate).exists():
    if time.monotonic()>deadline:sys.exit(2)
    time.sleep(.008)
if op=="answer":
    emit("result",data={"answer":"模拟回答","citations":[]})
elif (root/"fail").exists():
    emit("error",message="模拟响应失败")
else:
    text=path.read_text(encoding="utf8") if path.suffix==".txt" else "片头的蓝色色块"
    frames=[]
    if req.get("vision"):
        (pathlib.Path(req["folder"])/"frame-01.jpg").write_bytes(b"\xff\xd8\xff\xe0test\xff\xd9")
        frames=[{"file":"frame-01.jpg","start":1,"caption":"蓝色色块"}]
    emit("result",data={
        "title":"合成笔记","summary":"素材摘要","segments":[{"text":text,"start":1,"end":2}],
        "source":"text" if path.suffix==".txt" else "subtitle","duration":5,"frames":frames,
    })
"""

COMMAND = [sys.executable, "-I", "-B", "-X", "utf8", "-u", "-c"]
PROFILE = {
    "kind": "chat",
    "name": "私人测试服务",
    "baseUrl": "http://127.0.0.1:18331/v1",
    "model": "fixture-notes",
}


class Lab:
    def __init__(self, root):
        self.root = root
        self.out = root / "下载"
        self.queue = FixtureQueue(root / "rust", self.out, WORKER)
        self.launch = [*COMMAND, ANALYZER, str(root)]
        self.open()
        self.profile = self.call("saveProfile", profile=PROFILE)

    def enqueue(self, items, request=None):
        with self.hub.lock:
            plan = self.hub.plan_downloads(items, request)
            result = self.queue.add(items, track_duplicates=bool(plan))
            return self.hub.finish_downloads(result, plan)

    def open(self):
        self.hub = AIHub(self.root, self.queue, self.launch)

    def close(self):
        self.hub.close()
        self.queue.close()

    def call(self, operation, **kwargs):
        return self.hub.handle("ai." + operation, kwargs)

    def source(self, name="展示.mp4", text="样本"):
        path = self.root / name
        path.write_text(text, encoding="utf8")
        return {"path": str(path)}

    def start(self, source, *, force=False, **opts):
        return self.call("start", sources=[source], force=force, options=opts)["added"][0]

    def job(self, key):
        return next(job for job in self.hub.snapshot()["jobs"] if job["id"] == key)

    def wait(self, key, status="completed"):
        row = until(
            lambda: self.job(key), lambda x: x["status"] in {status, "failed", "cancelled", "completed"}
        )
        assert row["status"] == status, row
        return row

    def runs(self):
        file = self.root / "runs.jsonl"
        if not file.exists():
            return []
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def lab(tmp_path):
    state = Lab(tmp_path)
    try:
        yield state
    finally:
        state.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows current-account DPAPI")
def test_saved_key_bound_to_endpoint_and_profile(lab, monkeypatch):
    secret = "synthetic-secret-only"
    keyed = lab.call("saveProfile", profile={**lab.profile, "apiKey": secret})
    assert keyed["hasKey"] and "apiKey" not in keyed
    changed = lab.call("saveProfile", profile={**keyed, "model": "renamed"})
    assert lab.hub.profiles.get(changed["id"])["apiKey"] == secret
    assert secret not in json.dumps(lab.hub.snapshot())
    monkeypatch.setattr(ai_hub.net, "list_models", lambda _: pytest.fail("unapproved network request"))
    monkeypatch.setattr(ai_hub.net, "test_connection", lambda _: pytest.fail("unapproved network request"))
    for action in ("saveProfile", "models", "test"):
        for patch in (
            {"kind": "responses"},
            {"baseUrl": "http://127.0.0.1:18332/v1"},
            {"kind": "codex", "cliPath": "codex.exe"},
        ):
            with pytest.raises(ValueError, match="密钥"):
                lab.call(action, profile={**changed, **patch})
    other = lab.call("saveProfile", profile={**PROFILE, "name": "新连接"})
    with lab.hub.lock, lab.hub.db:
        sealed = lab.hub.db.execute("SELECT protected FROM profiles WHERE id=?", (changed["id"],)).fetchone()[0]
        assert sealed and secret not in sealed
        lab.hub.db.execute("UPDATE profiles SET protected=? WHERE id=?", (sealed, other["id"]))
        with pytest.raises(ValueError, match="密钥"):
            lab.hub.profiles.get(other["id"])
    cleared = lab.call(
        "saveProfile", profile={**changed, "baseUrl": "http://127.0.0.1:18332/v1", "clearKey": True}
    )
    assert not cleared["hasKey"]
    assert lab.hub.profiles.get(cleared["id"])["apiKey"] == ""
    for file in lab.root.glob("knowledge.sqlite3*"):
        assert secret.encode() not in file.read_bytes()


def test_unchanged_save_does_not_interrupt_queued_jobs(lab):
    with lab.hub.lock:
        key = lab.start(lab.source())
        unchanged = lab.call("saveProfile", profile={**lab.profile, "apiKey": "", "clearKey": False})
        assert unchanged["revision"] == lab.profile["revision"]
    lab.wait(key)
    assert [row["model"] for row in lab.runs()] == [PROFILE["model"]]


def test_profile_revision_blocks_unattended_rerouting(lab):
    with lab.hub.lock:
        key = lab.start(lab.source())
        lab.call(
            "saveProfile",
            profile={**lab.profile, "baseUrl": "http://127.0.0.1:18332/v1", "model": "replacement"},
        )
    assert "排队" in lab.wait(key, "failed")["error"]
    assert not lab.runs()
    lab.call("action", id=key, op="retry")
    lab.wait(key)
    assert [row["model"] for row in lab.runs()] == ["replacement"]


def test_profile_removal_disables_automatic_processing(lab):
    pid = lab.profile["id"]
    lab.call(
        "configure", profile=pid, auto=True, speechProfile=pid, visionProfile=pid, vision=True, mode="speech"
    )
    with lab.hub.lock:
        key = lab.start(lab.source())
        lab.call("deleteProfile", id=pid)
    lab.wait(key, "failed")
    settings = lab.hub.snapshot()["settings"]
    assert not any(settings[k] for k in ("auto", "profile", "speechProfile", "visionProfile", "vision"))
    assert not lab.runs()
    with pytest.raises(ValueError):
        lab.call("action", id=key, op="retry")


@pytest.mark.parametrize("patch", [{"clearKey": True}, {"apiKey": "synthetic-token"}])
def test_stale_profile_editor_cannot_recreate_deleted_connections(lab, patch):
    stale = lab.profile
    lab.call("deleteProfile", id=stale["id"])
    with pytest.raises(ValueError):
        lab.call("saveProfile", profile={**stale, **patch})
    assert lab.hub.snapshot()["profiles"] == []


def test_nonexistent_profile_id_cannot_bypass_connection_limit(lab):
    with pytest.raises(ValueError):
        lab.call("saveProfile", profile={**PROFILE, "id": "another-id", "name": "other", "clearKey": True})
    assert lab.hub.snapshot()["profiles"] == [lab.profile]


def test_profile_limit_counts_whitespace_as_new_id_but_allows_edits(lab):
    for index in range(39):
        lab.call("saveProfile", profile={**PROFILE, "name": f"connection-{index}"})
    for value in ("", "  "):
        with pytest.raises(ValueError):
            lab.call("saveProfile", profile={**PROFILE, "name": "extra", "id": value})
    lab.call("saveProfile", profile={**lab.profile, "name": "renamed"})
    assert len(lab.hub.snapshot()["profiles"]) == 40


def test_dedup_is_scoped_to_source_and_options(lab):
    source = lab.source()
    with lab.hub.lock:
        start = lab.call("start", sources=[source, source])
        assert len(start["added"]) == 1 and start["duplicates"] == start["added"]
        key = start["added"][0]
        assert lab.call("start", sources=[source], force=True) == {"added": [], "duplicates": [key]}
    lab.wait(key)
    assert lab.call("start", sources=[source]) == {"added": [], "duplicates": [key]}
    lab.wait(lab.start(source, style="brief"))
    lab.wait(lab.start(source, force=True))
    assert len(lab.runs()) == 3
    assert len(lab.hub.snapshot()["jobs"]) == 3


def test_retry_cannot_bypass_active_job_deduplication(lab):
    spec = lab.source("重试.mp4")
    with lab.hub.lock:
        cancelled = lab.start(spec)
        lab.call("action", id=cancelled, op="cancel")
        replacement = lab.start(spec)
        with pytest.raises(ValueError):
            lab.call("action", id=cancelled, op="retry")
        assert lab.job(cancelled)["status"] == "cancelled"
    lab.wait(replacement)
    assert len(lab.runs()) == 1


def test_download_commit_between_worker_polls_does_not_duplicate_analysis(lab):
    # Hold the analysis scheduler while the separate downloader publishes an
    # automatic SRT. Its presence must not change the identity of the request.
    with lab.hub.lock:
        initial = lab.enqueue([sample("race", format="mp4")], True)
        key = initial["analysis"]["added"][0]
        until(lab.queue.list, lambda tasks: tasks[0]["status"] == "completed")
        assert lab.job(key)["status"] == "waiting"
        repeat = lab.enqueue([sample("race", format="mp4")], True)
        assert repeat["analysis"] == {"added": [], "duplicates": [key]}
    lab.wait(key)
    (run,) = lab.runs()
    assert run["subtitle"].endswith(".srt")


def test_download_commits_between_match_and_analysis_dispatch(lab, monkeypatch):
    # Simulate an intervening file commit after Queue.add took its snapshot.
    # Both sides of the identity comparison must see the same download state.
    def add():
        return lab.enqueue([sample("late", format="mp4", mode="wait")], True)

    original = lab.queue.add
    with lab.hub.lock:
        initial = add()
        key = initial["analysis"]["added"][0]
        until(lab.queue.list, lambda tasks: tasks[0]["progress"] > 0)

        def finish_before_dispatch(*args, **kwargs):
            result = original(*args, **kwargs)
            assert result["matched"][0]["status"] == "running"
            (lab.out / (initial["added"][0] + ".go")).touch()
            until(lab.queue.list, lambda tasks: tasks[0]["status"] == "completed")
            return result

        monkeypatch.setattr(lab.queue, "add", finish_before_dispatch)
        assert add()["analysis"] == {"added": [], "duplicates": [key]}
    lab.wait(key)
    assert len(lab.runs()) == 1


def test_cancel_running_then_retry_once(lab):
    gate = lab.root / "hold"
    gate.touch()
    key = lab.start(lab.source())
    row = until(lambda: lab.job(key), lambda job: job["stage"] == "等待处理")
    assert row["progress"] == 43
    for op in ("retry", "remove"):
        with pytest.raises(ValueError):
            lab.call("action", id=key, op=op)
    lab.call("action", id=key, op="cancel")
    lab.wait(key, "cancelled")
    with pytest.raises(ValueError):
        lab.call("note", id=key)
    gate.unlink()
    lab.call("action", id=key, op="retry")
    assert lab.wait(key)["progress"] == 100
    assert len(lab.runs()) == 2
    with pytest.raises(ValueError):
        lab.call("action", id=key, op="retry")


def test_failed_analysis_does_not_retry_on_its_own(lab):
    flag = lab.root / "fail"
    flag.touch()
    key = lab.start(lab.source())
    assert "模拟响应失败" in lab.wait(key, "failed")["error"]
    flag.unlink()
    assert len(lab.runs()) == 1
    lab.call("action", id=key, op="retry")
    assert lab.wait(key)["error"] == ""
    assert len(lab.runs()) == 2


def test_shutdown_and_crash_recovery_require_manual_resume(lab):
    gate = lab.root / "hold"
    gate.touch()
    first = lab.start(lab.source())
    second = lab.start(lab.source("待处理.mp4"))
    until(lambda: lab.job(first), lambda job: job["stage"] == "等待处理")
    lab.hub.close()
    gate.unlink()
    db = sqlite3.connect(lab.root / "knowledge.sqlite3")
    try:
        assert db.execute("SELECT status FROM jobs").fetchall() == [("paused",), ("paused",)]
        # Simulate a crash after an in-flight state was persisted, with no close().
        for key, state in ((first, "running"), (second, "queued")):
            item = json.loads(db.execute("SELECT meta FROM jobs WHERE id=?", (key,)).fetchone()[0])
            item["status"] = state
            db.execute("UPDATE jobs SET status=?,meta=? WHERE id=?", (state, json.dumps(item), key))
        db.commit()
    finally:
        db.close()
    lab.open()
    assert all(lab.job(k)["status"] == "paused" for k in (first, second))
    lab.call("action", id=second, op="retry")
    lab.wait(second)
    assert lab.job(first)["status"] == "paused"
    assert [row["file"] for row in lab.runs()] == ["展示.mp4", "待处理.mp4"]


@pytest.mark.parametrize("which", ["path", "subtitle"])
def test_replacement_before_launch_prevents_transmission_and_retry(lab, which):
    spec = {**lab.source(), "subtitle": lab.source("字幕.srt")["path"]}
    with lab.hub.lock:
        key = lab.start(spec)
        Path(spec[which]).write_text("不同的替换内容", encoding="utf-8")
    assert "更改" in lab.wait(key, "failed")["error"]
    with pytest.raises(ValueError, match="更改"):
        lab.call("action", id=key, op="retry")
    assert not lab.runs()


@pytest.mark.parametrize(
    "bad", ["# Netscape HTTP Cookie File\nvalue", "-----BEGIN PRIVATE KEY-----\nvalue", ""]
)
def test_batch_rejects_credential_files_and_rolls_back(lab, bad):
    with pytest.raises(ValueError):
        lab.call("start", sources=[lab.source(), lab.source("凭据.txt", bad)])
    assert lab.hub.snapshot()["jobs"] == [] and lab.runs() == []


def test_delete_note_removes_pictures_but_never_the_original(lab):
    lab.call("configure", visionProfile=lab.profile["id"])
    spec = lab.source()
    source = Path(spec["path"])
    key = lab.start(spec, vision=True)
    lab.wait(key)
    assert lab.call("images", id=key)["frame-01.jpg"].startswith("data:image/jpeg;base64,")
    lab.call("edit", id=key, memo="私密文字", title="我的标题", favorite=True)
    note = lab.call("note", id=key)
    assert note["memo"] == "私密文字" and note["favorite"] and note["title"] == "我的标题"
    assert "path" not in note and "stamps" not in note and "options" not in note
    source.write_bytes(b"replacement")
    with pytest.raises(ValueError, match="更改"):
        lab.call("media", id=key)
    assert lab.call("note", id=key)["memo"] == "私密文字"
    lab.call("action", id=key, op="remove")
    assert source.read_bytes() == b"replacement"
    assert not lab.hub.snapshot()["jobs"]
    assert not lab.call("images", id=key)
    with pytest.raises(ValueError):
        lab.call("note", id=key)


def test_completed_download_uses_committed_result_and_survives_queue_clear(lab):
    lab.call("configure", auto=True)

    def download():
        return lab.enqueue([sample(mode="wait", format="mp4")])

    start = download()
    task = start["added"][0]
    key = start["analysis"]["added"][0]
    until(lab.queue.list, lambda jobs: jobs[0]["progress"] > 0)
    assert lab.queue.list()[0]["subtitles"]
    assert lab.job(key)["status"] == "waiting" and not lab.runs()
    repeat = download()
    assert repeat["added"] == [] and repeat["analysis"] == {"added": [], "duplicates": [key]}
    (lab.out / (task + ".go")).touch()
    lab.wait(key)
    (run,) = lab.runs()
    assert run["file"] == task + ".mp4" and run["subtitle"] == task + ".srt"
    lab.queue.clear()
    assert lab.queue.list() == []
    assert lab.call("note", id=key)["summary"] == "素材摘要"
    assert Path(lab.call("media", id=key)).read_bytes() == b"media"


def test_failed_or_removed_download_never_starts_analysis(lab):
    start = lab.enqueue([sample(mode="wait", format="mp4")], True)
    key = start["analysis"]["added"][0]
    lab.queue.action(start["added"][0], "cancel")
    lab.hub.wake.set()
    lab.wait(key, "failed")
    assert lab.runs() == []


def test_automatic_analysis_skips_local_files_covers_and_explicit_opt_out(lab):
    lab.call("configure", auto=True)
    for item, request in (
        (sample("cover", format="cover"), None),
        (sample("local", platform="local"), None),
        (sample("video"), False),
    ):
        result = lab.enqueue([item], request)
        assert "analysis" not in result
    assert lab.hub.snapshot()["jobs"] == [] and lab.runs() == []


def test_selection_omits_siblings_and_unused_service_roles(lab):
    pid = lab.profile["id"]
    lab.call("configure", speechProfile=pid, visionProfile=pid)
    source = lab.source()
    lab.source("展示.srt", "不应自动添加相邻字幕")
    key = lab.start(source, mode="subtitle", vision=False)
    lab.wait(key)
    (run,) = lab.runs()
    assert not run["subtitle"] and not run["speech"] and not run["vision"]


def test_mixed_batch_keeps_voice_and_vision_only_for_video(lab):
    pid = lab.profile["id"]
    lab.call("configure", speechProfile=pid, visionProfile=pid)
    sources = [lab.source("字幕.srt"), lab.source(), lab.source("手记.txt")]
    result = lab.call("start", sources=sources, options={"mode": "auto", "vision": True})
    assert len(result["added"]) == len(sources)
    for key in result["added"]:
        lab.wait(key)
    assert {r["file"]: (r["speech"], r["vision"]) for r in lab.runs()} == {
        "字幕.srt": (False, False),
        "展示.mp4": (True, True),
        "手记.txt": (False, False),
    }


def test_note_search_tracks_visible_text_and_edits(lab):
    key = lab.start(lab.source("教程.txt", "先连接ＡＰＩ，再读 Straße"))
    lab.wait(key)
    for term in ("教程", "合成笔记", "API", "STRASSE", "素材摘要"):
        assert lab.call("search", query=term) == [key]
    for term in ("start", "text", "segments", "summary"):
        assert not lab.call("search", query=term)
    lab.call("edit", id=key, title="新主题")
    lab.call("edit", id=key, memo="练习步骤")
    assert lab.call("search", query="练习") == [key]
    assert not lab.call("search", query="合成笔记")
    # Rebuild a missing index as on first launch with an older database.
    lab.hub.close()
    with sqlite3.connect(lab.root / "knowledge.sqlite3") as database:
        database.execute("DROP TABLE note_search")
    database.close()
    lab.open()
    assert lab.call("search", query="新主题") == [key]
    lab.call("action", id=key, op="remove")
    assert not lab.call("search", query="练习")


def test_local_speech_keeps_api_credentials_out_of_voice_worker(lab):
    lab.hub.profiles.local_available = True
    prefs = lab.call("configure", speechProfile="local-whisper", speechModel="previous-remote-model")
    assert prefs["speechModel"] == "previous-remote-model"
    service = lab.hub.profiles
    plan = service.plan()
    auth = service.resolve(plan)
    assert auth["speech"] == {"kind": "local-whisper"}
    assert auth["profile"]["model"] == PROFILE["model"]
    assert service.resolve(service.plan({"mode": "subtitle"}))["speech"] is None
    with pytest.raises(ValueError):
        lab.call("configure", visionProfile="local-whisper")
    lab.hub.profiles.local_available = False
    with pytest.raises(ValueError, match="转写组件"):
        lab.call("configure", speechProfile="local-whisper")


def test_local_retry_is_explicit_and_does_not_change_other_jobs(lab):
    lab.hub.profiles.local_available = True
    pid = lab.profile["id"]
    lab.call("configure", speechProfile=pid)
    (lab.root / "fail").touch()
    key = lab.start(lab.source())
    assert lab.wait(key, "failed")["failedAt"] == "等待处理"
    (lab.root / "fail").unlink()
    lab.call("action", id=key, op="retryLocal")
    assert lab.wait(key)["localSpeech"] is True
    assert lab.hub.snapshot()["settings"]["speechProfile"] == pid
    assert not lab.wait(lab.start(lab.source("旁边.mp4")))["localSpeech"]
    with pytest.raises(ValueError, match="无需"):
        lab.call("action", id=key, op="retryLocal")


def test_explicit_caption_wins_over_download_sidecar(lab):
    auto = lab.enqueue([sample("selected", format="mp4")], False)
    task = auto["added"][0]
    until(lab.queue.list, lambda jobs: jobs[0]["status"] == "completed")
    caption = lab.source("指定字幕.srt")["path"]
    key = lab.start({"taskId": task, "subtitle": caption})
    lab.wait(key)
    (run,) = lab.runs()
    assert run["subtitle"] == "指定字幕.srt"


def test_uncommitted_download_cannot_attach_private_caption(lab):
    download = lab.enqueue([sample("pending", mode="wait", format="mp4")], False)
    spec = {"taskId": download["added"][0], "subtitle": lab.source("附加说明.srt")["path"]}
    with pytest.raises(ValueError):
        lab.call("start", sources=[spec])
    assert not lab.hub.snapshot()["jobs"] and not lab.runs()


def test_only_bounded_local_jpegs_can_enter_picture_store(tmp_path):
    for unsafe in ("../frame-01.jpg", r"..\frame-01.jpg", "frame-01.png", "x.jpg"):
        with pytest.raises(ValueError):
            ai_hub._pictures(tmp_path, [{"file": unsafe}])
    photo = tmp_path / "frame-01.jpg"
    for data in (b"not a jpeg", b"\xff\xd8" + bytes(2 * 1024 * 1024)):
        photo.write_bytes(data)
        with pytest.raises(ValueError):
            ai_hub._pictures(tmp_path, [{"file": photo.name}])


def test_stop_ask_cancels_process_without_writing_chat(lab):
    key = lab.start(lab.source())
    lab.wait(key)
    (lab.root / "hold-ask").touch()
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(lab.call, "ask", ids=[key], question="测试问题", key="ask-one")
        until(lambda: (lab.root / "asking").exists(), bool)
        with pytest.raises(ValueError, match="另一个"):
            lab.call("ask", ids=[key], question="第二个问题")
        lab.call("stopAsk", key="ask-one")
        with pytest.raises(ValueError, match="停止"):
            result.result(timeout=6)
    assert lab.call("note", id=key)["chat"] == []


def test_ask_sends_only_selected_material_to_loopback(lab, monkeypatch):
    """Use the real answer worker and record exactly what the model sees."""
    sent = []
    original = verify_ai.reply

    def capture(payload, stats):
        sent.append(payload)
        return original(payload, stats)

    monkeypatch.setattr(verify_ai, "reply", capture)
    selected = lab.start(lab.source("私密文件名.txt", "已选择的文字证据"))
    other = lab.start(lab.source("其他文件名.txt", "其他笔记的文字证据"))
    for key in (selected, other):
        lab.wait(key)
    lab.call("edit", id=selected, memo="禁止发送的私密批注")
    lab.hub.launch = [sys.executable, "-B", "-X", "utf8", "-u", "-m", "backend.entry", "analysis"]
    with verify_ai.fixture("") as server:
        worker = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        try:
            lab.call("saveProfile", profile={**lab.profile, "baseUrl": server.url})
            result = lab.call("ask", ids=[selected], question="已选择的文字证据是什么？")
            assert result["citations"][0]["id"] == selected
            data = json.dumps(sent[0], ensure_ascii=False)
            assert "已选择的文字证据" in data
            for private in (
                "私密文件名",
                "其他笔记的文字证据",
                "禁止发送的私密批注",
                PROFILE["name"],
                str(lab.root),
                selected,
                other,
            ):
                assert private not in data
            assert len(lab.call("note", id=selected)["chat"]) == 2
            lab.call("ask", ids=[selected, other], question="比较两篇")
            comparison = json.loads(sent[1]["messages"][-1]["content"])
            assert not comparison["history"] and "其他笔记的文字证据" in str(comparison)
            assert lab.call("note", id=other)["chat"] == []
            lab.call("edit", id=selected, clearChat=True)
            assert lab.call("note", id=selected)["chat"] == []
        finally:
            server.shutdown()
            worker.join()
