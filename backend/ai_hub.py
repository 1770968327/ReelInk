"""Durable knowledge library, connection management and cancellable AI queue."""

from __future__ import annotations

import base64
import json
import re
import sqlite3
import subprocess
import tempfile
import threading
import time
import unicodedata
import uuid
from pathlib import Path

from . import ai_providers as net
from . import ai_sources as sources
from . import local_speech
from .ai_config import Profiles, field
from .process_tree import ProcessTree
from .service import identifier, path_string, public_error
from .storage import encode

ACTIVE = ("waiting", "queued", "running")
STORED = ("title", "duration", "warning", "source", "timing", "tags")
PRIVATE = {"stamps", "sourceUrl", "path", "subtitle", "options"}
DEFAULT_NOTE = {
    "points": [],
    "tags": [],
    "chapters": [],
    "actions": [],
    "mindmap": [],
    "frames": [],
    "segments": [],
    "memo": "",
    "chat": [],
    "warning": "",
}


def _public(meta):
    opts = meta["options"]
    return {
        **{k: v for k, v in meta.items() if k not in PRIVATE},
        **{k: opts[k] for k in ("style", "mode", "language", "vision", "model", "provider", "profile")},
        "localSpeech": opts.get("speechProfile") == local_speech.PROFILE,
    }


def _wire(data):
    return (encode(data) + "\n").encode("utf-8")


def _search_key(text):
    return unicodedata.normalize("NFKC", text).casefold()


def _search_text(item, note):
    # Never index serialized JSON keys, frame filenames, timestamps or a model's
    # old title. Precompute once so searches don't repeatedly parse long transcripts.
    parts = [item["title"], item["sourceTitle"], note["summary"], note.get("memo", "")]
    for key in ("tags", "points", "actions"):
        parts.extend(note.get(key, []))
    for row in note.get("chapters", []):
        parts.extend((row["title"], row["body"]))
    for row in note.get("mindmap", []):
        parts.extend((row["title"], *row["children"]))
    parts.extend(row["caption"] for row in note.get("frames", []))
    parts.extend(row["text"] for row in note.get("segments", []))
    return _search_key("\n".join(parts))


def _pictures(folder, frames):
    result = {}
    for frame in frames:
        name = frame["file"]
        if not re.fullmatch(r"frame-\d{2}\.jpg", name) or len(result) >= 20:
            raise ValueError("识别画面文件异常。")
        jpeg = folder / name
        if jpeg.is_symlink() or not jpeg.is_file() or jpeg.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("识别画面已失效。")
        raw = jpeg.read_bytes()
        if not raw.startswith(b"\xff\xd8"):
            raise ValueError("识别画面格式无效。")
        result[name] = raw
    return result


class AIHub:
    def __init__(self, data, queue, launch):
        self.queue = queue
        self.launch = launch + ["analysis"]
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.closed = False
        self.active = {}
        self.asks = {}
        self.db = sqlite3.connect(data / "knowledge.sqlite3", check_same_thread=False)
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
            PRAGMA secure_delete=ON;
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, status TEXT NOT NULL, meta TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS ai_status ON jobs(status);
            CREATE TABLE IF NOT EXISTS notes(
              id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE, content TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS note_search(
              id TEXT PRIMARY KEY REFERENCES notes(id) ON DELETE CASCADE, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS pictures(
              id TEXT REFERENCES notes(id) ON DELETE CASCADE, name TEXT, jpeg BLOB NOT NULL,
              PRIMARY KEY (id,name));
        """)
        self.profiles = Profiles(self.db)
        # Never replay an interrupted, potentially billable request on launch.
        with self.db:
            for meta, content in self.db.execute(
                """SELECT jobs.meta,notes.content FROM jobs JOIN notes USING(id)
                   WHERE NOT EXISTS (SELECT 1 FROM note_search WHERE note_search.id=notes.id)"""
            ):
                self._index_note(json.loads(meta), json.loads(content))
            for item in self._rows(ACTIVE):
                self._update(item, status="paused", stage="上次已中断，请确认后继续", progress=0)
        self.worker = threading.Thread(target=self._loop, name="ai-notes", daemon=True)
        self.worker.start()

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            for run in (*self.active.values(), *self.asks.values()):
                run.terminate()
            with self.db:
                for item in self._rows(ACTIVE):
                    self._update(item, status="paused", stage="上次已中断，请确认后继续", progress=0)
            self.wake.set()
        self.worker.join(timeout=1.8)
        with self.lock:
            self.db.close()

    def _check(self):
        if self.closed:
            raise ValueError("程序正在关闭。")

    def _rows(self, states=()):
        query = "SELECT meta FROM jobs"
        if states:
            query += " WHERE status IN (" + ",".join("?" * len(states)) + ")"
        return [json.loads(row[0]) for row in self.db.execute(query + " ORDER BY rowid", states)]

    def _get(self, key):
        row = self.db.execute("SELECT meta FROM jobs WHERE id=?", (identifier(key),)).fetchone()
        if not row:
            raise ValueError("找不到这条笔记或总结任务。")
        return json.loads(row[0])

    def _update(self, item, **patch):
        item.update(**patch, updatedAt=time.time())
        self.db.execute(
            "UPDATE jobs SET status=?,meta=? WHERE id=?", (item["status"], encode(item), item["id"])
        )

    def _content(self, key):
        row = self.db.execute("SELECT content FROM notes WHERE id=?", (identifier(key),)).fetchone()
        if not row:
            raise ValueError("笔记尚未生成或已删除。")
        return json.loads(row[0])

    def _note(self, key):
        meta = self._get(key)
        return {**self._content(key), **_public(meta), "sourceUrl": meta["sourceUrl"]}

    def _images(self, key):
        return dict(self.db.execute("SELECT name,jpeg FROM pictures WHERE id=?", (identifier(key),)))

    def snapshot(self):
        with self.lock:
            self._check()
            return {
                "settings": self.profiles.prefs(),
                "localSpeechAvailable": self.profiles.local_available,
                "profiles": self.profiles.list(),
                "jobs": [_public(m) for m in reversed(self._rows())],
            }

    def _tasks(self):
        return {t["id"]: t for t in self.queue.list()}

    def _start(self, specs, plan, *, force=False):
        if not isinstance(specs, list) or not 1 <= len(specs) <= 200:
            raise ValueError("一次请选择 1 至 200 个素材。")
        # Resolve committed captions before matching a file against a download
        # that finished since the worker's last poll.
        tasks = self._tasks()
        self._waiting(tasks)
        existing = self._rows((*ACTIVE, "completed"))
        added, duplicates = [], []
        with self.db:
            for spec in specs:
                item = sources.select(spec, tasks, plan)
                match = next(
                    (
                        m
                        for m in reversed(existing)
                        if (not force or m["status"] != "completed") and sources.same_source(item, m)
                    ),
                    None,
                )
                if match:
                    duplicates.append(match["id"])
                    continue
                now = time.time()
                key = uuid.uuid4().hex
                item.update(
                    id=key,
                    createdAt=now,
                    updatedAt=now,
                    title=item["sourceTitle"],
                    progress=0,
                    favorite=False,
                    tags=[],
                    snippet="",
                    error="",
                    warning="",
                )
                self.db.execute("INSERT INTO jobs VALUES(?,?,?)", (key, item["status"], encode(item)))
                added.append(key)
                existing.append(item)
        self.wake.set()
        return {"added": added, "duplicates": duplicates}

    def plan_downloads(self, items, request=None):
        with self.lock:
            self._check()
            if request is None:
                request = self.profiles.prefs()["auto"]
            plan = None
            if (request is True or isinstance(request, dict)) and any(
                i["platform"] != "local" and i.get("format") != "cover" for i in items
            ):
                plan = self.profiles.plan(request if isinstance(request, dict) else None)
                if plan["mode"] in ("visual", "speech") and any(
                    i.get("format") == "srt" and i["platform"] != "local" for i in items
                ):
                    raise ValueError(
                        "纯字幕不能使用语音或画面模式，请关闭下载后总结，或将分析方式设为字幕优先。"
                    )
                for i in items:
                    if (
                        i["platform"] != "local"
                        and i.get("format") in ("mp4", "mp3")
                        and plan["mode"] in ("auto", "subtitle")
                    ):
                        i["subtitles"] = True
            return plan

    def finish_downloads(self, result, plan):
        with self.lock:
            reply = {"added": [t["id"] for t in result["added"]], "duplicates": result["duplicates"]}
            if plan:
                known = {
                    t["id"]: t
                    for t in result["added"] + result["matched"]
                    if t["platform"] != "local" and t["format"] != "cover"
                }
                if known:
                    try:
                        reply["analysis"] = self._start([{"taskId": key} for key in known], plan)
                    except Exception as exc:
                        reply["analysisError"] = public_error(exc)
            return reply

    def _action(self, key, op):
        item = self._get(key)
        status = item["status"]
        if op in ("retry", "retryLocal"):
            if status not in ("cancelled", "paused", "failed"):
                raise ValueError("此任务无需重新开始。")
            old = item["options"]
            opts = {k: old[k] for k in ("mode", "vision", "language", "style", "profile")}
            if not any(p["id"] == old["profile"] for p in self.profiles.list()):
                opts.pop("profile")
            prefs = self.profiles.prefs()
            if op == "retryLocal":
                if opts["mode"] not in ("auto", "speech") or not self.profiles.local_available:
                    raise ValueError("当前素材或运行环境不支持本机语音转写。")
                prefs["speechProfile"] = local_speech.PROFILE
            plan = self.profiles.plan(opts, prefs=prefs)
            tasks = self._tasks()
            self._waiting(tasks)
            if item.get("stamps"):
                sources.verify(item)
                patch = {"status": "queued", "stage": "等待分析", "options": plan}
            else:
                patch = sources.select({"taskId": item["taskId"]}, tasks, plan)
            candidate = {**item, **patch}
            if any(sources.same_source(candidate, other) for other in self._rows(ACTIVE)):
                raise ValueError("已有相同的总结任务正在进行，请勿重复提交。")
            self._update(item, **patch, progress=0, error="", failedAt="")
            self.wake.set()
        elif op == "remove":
            if status in ACTIVE:
                raise ValueError("请先停止总结。")
            self.db.execute("DELETE FROM jobs WHERE id=?", (key,))
        elif op == "cancel" and status in ACTIVE:
            self._update(item, status="cancelled", stage="已取消", progress=0)
            if run := self.active.get(key):
                run.terminate()
        else:
            raise ValueError("任务状态已变化，请刷新重试。")

    def _waiting(self, tasks=None):
        rows = self._rows(("waiting",))
        if not rows:
            return False
        if tasks is None:
            tasks = self._tasks()
        remaining = False
        with self.db:
            for meta in rows:
                task = tasks.get(meta["taskId"])
                try:
                    if not task or task["status"] in ("failed", "cancelled"):
                        raise ValueError("下载未完成，请恢复下载后重试。")
                    if task["status"] == "completed":
                        sources.attach_task(meta, task)
                        self._update(meta, duration=task.get("duration") or 0)
                    else:
                        remaining = True
                        stage = "下载已暂停" if task["status"] == "paused" else "等待下载完成"
                        if stage != meta["stage"]:
                            self._update(meta, stage=stage)
                except Exception as exc:
                    self._update(meta, status="failed", error=public_error(exc), stage="未能读取下载结果")
        return remaining

    def _loop(self):
        while True:
            run = None
            with self.lock:
                if self.closed:
                    return
                self.wake.clear()
                waiting = self._waiting()
                row = self.db.execute(
                    "SELECT meta FROM jobs WHERE status='queued' ORDER BY rowid LIMIT 1"
                ).fetchone()
                if row:
                    item = json.loads(row[0])
                    key = item["id"]
                    run = self.active[key] = ProcessTree()
                    with self.db:
                        self._update(item, status="running", stage="准备素材", progress=1)
            if run is None:
                self.wake.wait(0.5 if waiting else None)
                continue
            try:
                self._analyze(item, run)
            except Exception as exc:
                with self.lock:
                    if not self.closed and not run.stopped:
                        with self.db:
                            self._update(
                                item,
                                status="failed",
                                progress=0,
                                stage="总结失败",
                                error=public_error(exc),
                                failedAt=item.get("stage", ""),
                            )
            finally:
                run.finish()
                with self.lock:
                    self.active.pop(key, None)

    def _analyze(self, item, run):
        with self.lock:
            self._check()
            auth = self.profiles.resolve(item["options"])
        path = sources.verify(item)
        with tempfile.TemporaryDirectory(prefix="videodw-ai-") as temp:
            proc = run.start(self.launch)
            request = {
                "op": "note",
                "path": path,
                "subtitle": item["subtitle"],
                "folder": temp,
                "settings": item["options"],
                **auth,
            }
            from . import demand

            proc.stdin.write(_wire(request))
            if demand.NATIVE:
                proc.stdin.flush()
            else:
                proc.stdin.close()
            result = None
            for line in proc.stdout:
                event = json.loads(line)
                if event["event"] == "component" and demand.NATIVE:
                    error = None
                    try:
                        demand.require(event["name"])
                    except Exception as exc:
                        error = public_error(exc)
                    if run.stopped:
                        return
                    proc.stdin.write(_wire({"error": error}))
                    proc.stdin.flush()
                    continue
                if event["event"] == "result":
                    result = event["data"]
                if event["event"] == "error":
                    raise ValueError(event["message"])
                if event["event"] == "progress":
                    progress = max(item["progress"], min(99, int(event["progress"])))
                    with self.lock:
                        if self.closed or run.stopped:
                            return
                        with self.db:
                            self._update(item, stage=event["stage"], progress=progress)
            if proc.wait() or not result:
                raise ValueError("处理组件意外退出，请重试。")
            content = {**DEFAULT_NOTE, **result}
            pictures = _pictures(Path(temp), content["frames"])
        with self.lock:
            if self.closed or run.stopped:
                return
            with self.db:
                summary_fields = {k: content[k] for k in STORED if k in content}
                summary_fields["title"] = content.get("title") or item["sourceTitle"]
                self._update(
                    item,
                    status="completed",
                    progress=100,
                    stage="已生成笔记",
                    snippet=content["summary"][:210],
                    **summary_fields,
                )
                self.db.execute("INSERT INTO notes VALUES(?,?)", (item["id"], encode(content)))
                self._index_note(item, content)
                self.db.executemany(
                    "INSERT INTO pictures VALUES(?,?,?)", ((item["id"], k, v) for k, v in pictures.items())
                )

    def _index_note(self, item, content):
        self.db.execute(
            "INSERT OR REPLACE INTO note_search VALUES(?,?)",
            (item["id"], _search_text(item, content)),
        )

    def _edit(self, key, data):
        item = self._get(key)
        if item["status"] != "completed":
            raise ValueError("请先完成总结。")
        if "favorite" in data:
            item["favorite"] = data["favorite"] is True
        if "title" in data:
            item["title"] = field(data["title"], 180, False)
        content = None
        if "memo" in data or data.get("clearChat") is True:
            content = self._content(key)
            if "memo" in data:
                memo = data["memo"]
                if not isinstance(memo, str) or len(memo) > 50000 or "\0" in memo:
                    raise ValueError("个人笔记最多 5 万字。")
                content["memo"] = memo
            if data.get("clearChat") is True:
                content["chat"] = []
            self.db.execute("UPDATE notes SET content=? WHERE id=?", (encode(content), key))
        if "title" in data or "memo" in data:
            self._index_note(item, content or self._content(key))
        self._update(item)

    def phone(self, action, payload):
        """Run companion-only operations under the same lock as desktop edits."""
        with self.lock:
            self._check()
            if action == "_phone.image":
                key = identifier(payload.get("id"))
                name = payload.get("file")
                if not isinstance(name, str) or not re.fullmatch(r"frame-\d{2}\.jpg", name):
                    raise ValueError("画面编号无效。")
                row = self.db.execute("SELECT jpeg FROM pictures WHERE id=? AND name=?", (key, name)).fetchone()
                return "data:image/jpeg;base64," + base64.b64encode(row[0]).decode("ascii") if row else ""
            with self.db:
                if action == "_phone.edit":
                    key = identifier(payload.get("id"))
                    current = self._get(key)["updatedAt"]
                    version = payload.get("updatedAt")
                    if type(version) not in (float, int) or not abs(current - version) < 1e-6:
                        raise ValueError("电脑笔记已有更新，本次未覆盖。请重新打开或另存副本。")
                    patch = {k: payload[k] for k in ("title", "favorite", "memo") if k in payload}
                    if not patch:
                        raise ValueError("没有可同步的修改。")
                    self._edit(key, patch)
                    return {"id": key, "updatedAt": self._get(key)["updatedAt"]}
                if action == "_phone.import":
                    from .phone_notes import normalize

                    meta, content = normalize(payload)
                    key = meta["id"]
                    self.db.execute("INSERT INTO jobs VALUES(?,?,?)", (key, "completed", encode(meta)))
                    self.db.execute("INSERT INTO notes VALUES(?,?)", (key, encode(content)))
                    self._index_note(meta, content)
                    return {"id": key, "updatedAt": meta["updatedAt"]}
        raise ValueError("无法识别此同步操作。")

    def _ask(self, payload):
        ids = payload.get("ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 8:
            raise ValueError("一次请选择 1 至 8 篇笔记。")
        ids = list(dict.fromkeys(identifier(i) for i in ids))
        key = identifier(payload.get("key") or "ask")
        question = payload.get("question")
        if not isinstance(question, str) or not question.strip() or len(question) > 4000 or "\0" in question:
            raise ValueError("请输入 4000 字以内的问题。")
        with self.lock:
            self._check()
            if self.asks:
                raise ValueError("正在回答另一个问题，请稍后再试。")
            profile = self.profiles.get(payload.get("profile") or self.profiles.prefs()["profile"])
            notes = [self._note(i) for i in ids]
            history = notes[0]["chat"][-12:] if len(ids) == 1 else []
            # Private annotations, URLs, file paths and provider names are not prompt material.
            material = [
                {
                    k: n.get(k)
                    for k in (
                        "id",
                        "title",
                        "summary",
                        "points",
                        "chapters",
                        "frames",
                        "segments",
                        "duration",
                        "tags",
                        "timing",
                        "actions",
                        "mindmap",
                    )
                }
                for n in notes
            ]
            run = self.asks[key] = ProcessTree()
        try:
            proc = run.start(self.launch)
            wire = _wire(
                {
                    "op": "answer",
                    "notes": material,
                    "profile": profile,
                    "history": history,
                    "question": question,
                }
            )
            try:
                out, _ = proc.communicate(wire, timeout=145)
            except subprocess.TimeoutExpired:
                raise ValueError("问答超时，请缩短问题或检查模型服务。") from None
            if run.stopped:
                raise ValueError("已停止回答。")
            if proc.returncode or not out:
                raise ValueError("问答组件未能完成请求。")
            reply = json.loads(out)
            if reply["event"] == "error":
                raise ValueError(reply["message"])
            result = reply["data"]
            if len(ids) == 1:
                with self.lock:
                    self._check()
                    if run.stopped:
                        raise ValueError("已停止回答。")
                    content = self._content(ids[0])
                    content["chat"] = [
                        *content["chat"][-98:],
                        {"role": "user", "content": question},
                        {"role": "assistant", "content": result["answer"], "citations": result["citations"]},
                    ]
                    with self.db:
                        self.db.execute("UPDATE notes SET content=? WHERE id=?", (encode(content), ids[0]))
                        self._update(self._get(ids[0]))
            return result
        finally:
            run.finish()
            with self.lock:
                self.asks.pop(key, None)

    def handle(self, action, payload):
        key = payload.get("id")
        if action == "ai.ask":
            return self._ask(payload)
        if action in ("ai.models", "ai.test"):
            with self.lock:
                self._check()
                profile = self.profiles.preview(payload)
            if action == "ai.test" and payload.get("testAudio") is True and profile["purpose"] == "speech":
                return net.test_speech(profile)
            return net.list_models(profile) if action == "ai.models" else net.test_connection(profile)
        if action == "ai.export":
            from .ai_export import export_note

            directory = Path(path_string(payload.get("directory"))).resolve()
            if not directory.is_dir() or str(directory).startswith(("\\\\", "//")):
                raise ValueError("请选择本机的导出文件夹。")
            with self.lock:
                self._check()
                note, pictures = self._note(key), self._images(key)
            return str(
                export_note(
                    note,
                    directory=directory,
                    kind=payload.get("kind"),
                    pictures=pictures,
                    transcript=payload.get("transcript") is True,
                    typeface=payload.get("typeface", "rounded"),
                    theme=payload.get("theme", "mist"),
                )
            )
        with self.lock:
            self._check()
            if action == "ai.saveProfile":
                return self.profiles.save(payload.get("profile"))
            if action == "ai.deleteProfile":
                return self.profiles.remove(key)
            if action == "ai.configure":
                return self.profiles.configure(payload)
            if action == "ai.start":
                return self._start(
                    payload.get("sources"),
                    self.profiles.plan(payload.get("options")),
                    force=payload.get("force") is True,
                )
            if action == "ai.action":
                with self.db:
                    return self._action(key, payload.get("op"))
            if action == "ai.note":
                return self._note(key)
            if action == "ai.images":
                return {
                    name: "data:image/jpeg;base64," + base64.b64encode(img).decode("ascii")
                    for name, img in self._images(key).items()
                }
            if action == "ai.media":
                item = self._get(key)
                if item["status"] != "completed":
                    raise ValueError("请先完成总结。")
                return sources.verify(item, playback=True)
            if action == "ai.stopAsk":
                if run := self.asks.get(identifier(payload.get("key") or "ask")):
                    run.terminate()
                return None
            if action == "ai.edit":
                with self.db:
                    return self._edit(key, payload)
            if action == "ai.search":
                query = _search_key(field(payload.get("query", ""), 160))
                return [
                    row[0]
                    for row in self.db.execute("SELECT id FROM note_search WHERE instr(body,?)>0", (query,))
                ]
        raise ValueError("无法识别此笔记操作。")
