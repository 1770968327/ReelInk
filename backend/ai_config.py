"""User-selected remote services and protected, endpoint-bound credentials."""

from __future__ import annotations

import json
import sqlite3
import uuid

from . import ai_providers as net
from . import demand, local_speech
from .storage import encode

DEFAULTS = {
    "profile": "",
    "speechProfile": "",
    "speechModel": "whisper-1",
    "visionProfile": "",
    "visionModel": "",
    "auto": False,
    "mode": "auto",
    "vision": False,
    "language": "zh-Hans",
    "style": "notes",
}
CHOICES = {
    "style": ("notes", "brief", "study", "meeting"),
    "mode": ("auto", "subtitle", "speech", "visual"),
    "language": ("zh-Hans", "zh-Hant", "en", "ja", "original"),
}
ROLES = ("profile", "speechProfile", "visionProfile")
FIELDS = ("name", "kind", "baseUrl", "model", "cliPath")


def field(value, limit=240, empty=True):
    if (
        not isinstance(value, str)
        or len(value) > limit
        or any(ord(c) < 32 for c in value)
        or (not empty and not value.strip())
    ):
        raise ValueError("字段格式不正确，请检查服务设置。")
    return value.strip()


class Profiles:
    """All methods are serialized by the owning hub. Secrets never leave the backend."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.local_available = demand.NATIVE or local_speech.available()
        db.executescript("""
            CREATE TABLE IF NOT EXISTS profiles(
              id TEXT PRIMARY KEY, meta TEXT NOT NULL, protected TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS preferences(
              id INTEGER PRIMARY KEY CHECK(id=1), prefs TEXT NOT NULL);
        """)

    def prefs(self):
        row = self.db.execute("SELECT prefs FROM preferences WHERE id=1").fetchone()
        defaults = {**DEFAULTS}
        if not row and self.local_available:
            defaults["speechProfile"] = local_speech.PROFILE
        return {**defaults, **(json.loads(row[0]) if row else {})}

    def list(self):
        return [
            {**json.loads(meta), "hasKey": bool(key)}
            for meta, key in self.db.execute("SELECT meta,protected FROM profiles ORDER BY rowid")
        ]

    def _row(self, id):
        row = self.db.execute(
            "SELECT meta,protected FROM profiles WHERE id=?", (field(id, 64, False),)
        ).fetchone()
        if not row:
            raise ValueError("AI 服务已移除，请重新选择。")
        return json.loads(row[0]), row[1]

    @staticmethod
    def _bind(d):
        return [d["id"], d["kind"], d["baseUrl"], d["cliPath"]]

    def _key(self, meta, sealed):
        if not sealed:
            return ""
        try:
            scope, secret = json.loads(net.unprotect(sealed))
            if scope == self._bind(meta) and isinstance(secret, str):
                return secret
        except Exception:
            pass
        raise ValueError("无法读取此 Windows 账户保存的密钥，请重新填写。")

    def _candidate(self, raw):
        if not isinstance(raw, dict):
            raise ValueError("服务信息不完整。")
        id = field(raw.get("id", ""), 64)
        p = {k: field(raw.get(k, ""), 2048 if k in ("baseUrl", "cliPath") else 160) for k in FIELDS}
        if p["kind"] not in ("codex", "chat", "responses"):
            raise ValueError("请选择兼容的接口类型。")
        if p["kind"] != "codex":
            p["cliPath"] = ""
        p["id"] = id or uuid.uuid4().hex
        key = field(raw.get("apiKey", ""), 8192)
        if id:
            previous, sealed = self._row(id)
            if sealed and not key and raw.get("clearKey") is not True:
                if self._bind(previous) != self._bind(p):
                    raise ValueError("接口地址、类型或程序有变化，请重新输入密钥或选择清除密钥。")
                key = self._key(previous, sealed)
        p["apiKey"] = key
        p["name"] = p["name"] or ("Codex CLI" if p["kind"] == "codex" else "OpenAI 兼容服务")
        clean = net.validate_profile(p)
        p.update({k: clean[k] for k in FIELDS if k in clean})
        return p

    def preview(self, data):
        purpose = field(data.get("purpose", "text"))
        if purpose not in ("text", "speech", "vision"):
            raise ValueError("请检查模型用途。")
        p = self._candidate(data.get("profile"))
        p["purpose"] = purpose
        return p

    def get(self, id):
        meta, sealed = self._row(id)
        return {**meta, "apiKey": self._key(meta, sealed)}

    def save(self, raw):
        p = self._candidate(raw)
        if not p["model"] and p["kind"] != "codex":
            raise ValueError("请填写服务商提供的模型名称。")
        if not raw.get("id", "").strip() and len(self.list()) >= 40:
            raise ValueError("最多可保存 40 个连接。")
        p["name"] = p["name"][:60]
        if any(
            other["name"].casefold() == p["name"].casefold() and other["id"] != p["id"] for other in self.list()
        ):
            raise ValueError("请使用不同的连接名称。")
        secret = p.pop("apiKey")
        if raw.get("id", "").strip():
            previous, protected = self._row(p["id"])
            prefs = self.prefs()
            if p["kind"] == "codex" and p["id"] in (prefs["speechProfile"], prefs["visionProfile"]):
                raise ValueError("请先在“模型分配”中将语音和画面改用其他连接，再切换为 CLI。")
            # Saving an unchanged connection should keep pending jobs valid
            # and should not bypass duplicate detection on completed notes.
            if (
                all(p[k] == previous[k] for k in FIELDS)
                and not raw.get("apiKey")
                and (raw.get("clearKey") is not True or not protected)
            ):
                return {**previous, "hasKey": bool(protected)}
        sealed = net.protect(encode([self._bind(p), secret])) if secret else ""
        p["revision"] = uuid.uuid4().hex
        with self.db:
            self.db.execute(
                """INSERT INTO profiles VALUES(?,?,?) ON CONFLICT(id)
                DO UPDATE SET meta=excluded.meta,protected=excluded.protected""",
                (p["id"], encode(p), sealed),
            )
            prefs = self.prefs()
            if not prefs["profile"]:
                prefs["profile"] = p["id"]
                self._write(prefs)
        return {**p, "hasKey": bool(secret)}

    def remove(self, id):
        self._row(id)
        prefs = self.prefs()
        with self.db:
            self.db.execute("DELETE FROM profiles WHERE id=?", (id,))
            for key in ROLES:
                if prefs[key] == id:
                    prefs[key] = ""
                    prefs["auto"] = False
                    if key == "visionProfile":
                        prefs["vision"] = False
                    if key != "profile":
                        prefs["mode"] = "auto"
            self._write(prefs)

    def _write(self, prefs):
        self.db.execute("INSERT OR REPLACE INTO preferences VALUES(1,?)", (encode(prefs),))

    def configure(self, patch):
        if not isinstance(patch, dict):
            raise ValueError("请检查 AI 设置。")
        prefs = self.prefs()
        prefs.update({k: patch[k] for k in DEFAULTS if k in patch})
        if type(prefs["auto"]) is not bool:
            raise ValueError("请检查自动总结开关。")
        for k in ("speechModel", "visionModel"):
            prefs[k] = field(prefs[k], 160)
        for role in ROLES:
            prefs[role] = field(prefs[role], 64)
            if role == "speechProfile" and prefs[role] == local_speech.PROFILE:
                if not self.local_available:
                    raise ValueError("未找到本机转写组件，请完整解压新版程序。")
                continue
            if prefs[role]:
                p, _ = self._row(prefs[role])
                if role != "profile" and p["kind"] == "codex":
                    raise ValueError("语音和画面分析请选择 HTTP 服务。")
        if not prefs["profile"]:
            raise ValueError("请先添加文字总结服务。")
        self.plan(prefs=prefs)
        with self.db:
            self._write(prefs)
        return prefs

    def plan(self, overrides=None, *, prefs=None):
        opts = dict(prefs if prefs is not None else self.prefs())
        if overrides is not None:
            if not isinstance(overrides, dict):
                raise ValueError("请检查总结选项。")
            for key in [*CHOICES, "profile", "vision"]:
                if key in overrides:
                    opts[key] = overrides[key]
        for field_name, choices in CHOICES.items():
            if opts[field_name] not in choices:
                raise ValueError("请选择有效的笔记格式、语言和分析方式。")
        if type(opts["vision"]) is not bool:
            raise ValueError("请检查画面分析选项。")
        if not opts["profile"]:
            raise ValueError("请在 AI 设置中添加文字总结服务。")
        if opts["mode"] == "visual":
            opts["vision"] = True
        if not opts["vision"]:
            opts["visionProfile"] = ""
        if opts["mode"] in ("subtitle", "visual"):
            opts["speechProfile"] = ""
        if opts["mode"] == "speech" and not opts["speechProfile"]:
            raise ValueError("请在 AI 设置的“模型分配”中选择语音转写服务。")
        if opts["vision"] and not opts["visionProfile"]:
            raise ValueError("请在 AI 设置的“模型分配”中选择画面识别服务。")
        opts["revisions"] = {}
        for role in ROLES:
            if id := opts[role]:
                if role == "speechProfile" and id == local_speech.PROFILE:
                    opts["revisions"][role] = local_speech.VERSION
                    opts["speechModel"] = local_speech.MODEL
                    continue
                p = self.get(id)
                opts["revisions"][role] = p["revision"]
                if role == "profile":
                    opts["provider"] = p["name"]
                    opts["model"] = p["model"] or "CLI 默认模型"
        opts.pop("auto", None)
        return opts

    def resolve(self, plan):
        result = {}
        for role, name in zip(ROLES, ("profile", "speech", "vision"), strict=True):
            p = None
            if id := plan.get(role):
                if role == "speechProfile" and id == local_speech.PROFILE:
                    result[name] = {"kind": local_speech.PROFILE}
                    continue
                p = self.get(id)
                if p["revision"] != plan["revisions"].get(role):
                    raise ValueError("AI 连接在排队时发生变化，请确认设置后重试。")
                if name != "profile":
                    if p["kind"] == "codex":
                        raise ValueError("请检查语音和画面服务。")
                    p["model"] = plan.get(name + "Model") or p["model"]
            result[name] = p
        return result
