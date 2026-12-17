"""Request pinned components from the native host over the existing stdio pipes."""

import json
import os
import queue
import sys
import threading
import uuid

from .media_policy import MediaError

NATIVE = os.environ.get("REELINK_V2") == "1"
_sender = None
_multiplex = False
_waiters = {}
_lock = threading.Lock()
_ready = set()


def connect(send, multiplex):
    global _sender, _multiplex
    _sender, _multiplex = send, multiplex


def reply(record):
    with _lock:
        target = _waiters.get(record["componentReply"])
        if target:
            target.put(record.get("error"))


def require(name):
    if not NATIVE or (not _multiplex and name in _ready):
        return
    if _multiplex:
        key = uuid.uuid4().hex
        waiter = queue.Queue()
        with _lock:
            _waiters[key] = waiter
        try:
            _sender({"component": name, "token": key})
            error = waiter.get(timeout=1800)
        except queue.Empty:
            raise MediaError("等待组件超时，请前往设置检查组件。") from None
        finally:
            with _lock:
                _waiters.pop(key, None)
    else:
        _sender({"event": "component", "name": name})
        error = json.loads(sys.stdin.readline()).get("error")
    if error:
        raise MediaError(error)
    if not _multiplex:
        _ready.add(name)


def available(name):
    return name in _ready


def reset():
    _ready.clear()
