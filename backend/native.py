"""Validated adapters for the Rust host. Task writes belong exclusively to Rust."""

import contextlib
import json
import sqlite3
import sys
import threading
from pathlib import Path

from . import updates
from .links import extract_links, platform_for
from .service import (
    SETTINGS,
    _forget,
    _new_item,
    _validated,
    cookie_path,
    exported_file,
    new_item,
    open_task,
    path_string,
    visible,
)
from .storage import signature


class TaskReader:
    def __init__(self, data):
        self.uri = (data.resolve() / "videodw.sqlite3").as_uri() + "?mode=ro"

    def read(self, query):
        with contextlib.closing(sqlite3.connect(self.uri, uri=True)) as db:
            return [json.loads(row[0]) for row in db.execute(query)]

    def list(self):
        return [visible(row) for row in self.read("SELECT data FROM tasks ORDER BY rowid DESC")]

    def settings(self):
        return self.read("SELECT data FROM settings WHERE id=1")[0]


class Adapter:
    def __init__(self, data):
        from .ai_hub import AIHub

        self.data = data
        self.q = TaskReader(data)
        self.ai = AIHub(data, self.q, [sys.executable, "-B", "-u", "-m", "backend.entry"])
        self.updating = threading.Lock()
        self.sampling = threading.Lock()

    def close(self):
        self.ai.close()

    def handle(self, action, payload):
        if not isinstance(payload, dict):
            raise ValueError("输入无效，请重试。")
        if action == "state":
            version = updates.status(self.data)
            return {"engine": version["current"], "versions": version, "ai": self.ai.snapshot()}
        if action == "_validate":
            patch = {k: v for k, v in payload.items() if k in SETTINGS}
            if "directory" in patch:
                patch["directory"] = path_string(patch["directory"])
            result = {"settings": _validated({**self.q.settings(), **patch})}
            if "cookies" in payload:
                result["cookies"] = cookie_path(payload["cookies"])
            return result
        if action == "_prepare":
            raw = payload.get("items")
            if not isinstance(raw, list) or not 1 <= len(raw) <= 200:
                raise ValueError("请选择 1 至 200 个任务。")
            values = [new_item(row) for row in raw]
            plan = self.ai.plan_downloads(values, payload.get("summary"))
            settings = self.q.settings()
            items = [_new_item(settings, row) for row in values]
            return {"jobs": [{"item": row, "signature": signature(row)} for row in items], "plan": plan}
        if action == "_finish":
            return self.ai.finish_downloads(payload["result"], payload["plan"])
        if action == "_forget":
            for item in payload["items"]:
                _forget(item)
            return None
        if action in ("_phone.edit", "_phone.import", "_phone.image"):
            return self.ai.phone(action, payload)
        if action.startswith("ai."):
            return self.ai.handle(action, payload)
        if action == "models":
            from .translator import list_models

            return list_models()
        if action == "check":
            return updates.check(self.data)
        if action in ("install", "reset"):
            if not self.updating.acquire(False):
                raise ValueError("正在更新引擎，请稍后重试。")
            try:
                if action == "install":
                    return updates.install(self.data, payload.get("version", ""))
                return updates.reset(self.data)
            finally:
                self.updating.release()
        if action == "links":
            links = extract_links(payload.get("text", ""))
            if payload.get("auto") is True:
                links = [link for link in links if platform_for(link) != "web"]
            if len(links) > 200:
                raise ValueError("一次最多解析 200 条链接，请分批粘贴。")
            return links
        if action in ("open", "exists", "frames"):
            key = payload.get("id")
            task = next((t for t in self.q.list() if t["id"] == key), None) if key else None
            if key and not task:
                raise ValueError("任务已移除。")
            if action == "exists":
                return bool(task and task["status"] == "completed" and Path(task["path"]).is_file())
            if action == "frames":
                from .media_files import sample_frames

                file = exported_file(task)
                if file.suffix.lower() != ".mp4":
                    raise ValueError("只能抽查已保存的 MP4 视频。")
                if not self.sampling.acquire(False):
                    raise ValueError("正在读取另一段视频，请稍后再试。")
                try:
                    return sample_frames(file)
                finally:
                    self.sampling.release()
            directory = Path((task or self.q.settings())["directory"])
            return open_task(directory, task, payload.get("mode"))
        raise ValueError("无法识别此操作。")
