"""LiteSave worker entry. Only stdio is used, never a listening socket."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WRITE = threading.Lock()
WIRE = sys.stdout


def send(data):
    line = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    with WRITE:
        WIRE.write(line + "\n")
        WIRE.flush()


def worker(message=None):
    if message is None:
        message = json.loads(sys.stdin.readline())
    if message.get("platform") == "local":
        from .local import convert_file

        work = convert_file
    else:
        from .engine import download

        work = download
    try:
        result = work(message, lambda report: send({**report, "type": "progress"}))
        send({**result, "type": "done"})
    except Exception as exc:
        from .service import public_error

        send({"type": "error", "error": public_error(exc)})


def probe(payload=None):
    try:
        payload = payload if payload is not None else json.loads(sys.stdin.readline())
        if "file" in payload:
            from .service import path_string

            request = {"file": path_string(payload["file"])}
        else:
            from .links import normalize_url, platform_for
            from .service import cookie_path

            url = normalize_url(payload.get("url"))
            request = {
                "url": url,
                "playlist": bool(payload.get("playlist")),
                "cookies": None if platform_for(url) == "web" else cookie_path(payload.get("cookies")),
            }
        if "file" in request:
            from .local import probe_file

            results = [probe_file(request["file"])]
        else:
            from .engine import inspect_url

            results = inspect_url(**request)
        send({"results": results})
    except Exception as exc:
        from .service import public_error

        send({"error": public_error(exc)})


def warm():
    from . import demand
    from .engine import _client

    with _client("youtube"):
        pass
    send({"type": "ready"})
    for line in sys.stdin:
        demand.reset()
        request = json.loads(line)
        if request["op"] == "worker":
            worker(request["data"])
            return
        if request["op"] == "bench":
            with _client("youtube"):
                pass
            send({"results": True})
        else:
            probe(request["data"])


def native():
    from . import demand
    from .native import Adapter
    from .service import public_error

    app = Adapter(Path(os.environ["VIDEODW_DATA"]))
    slots = threading.BoundedSemaphore(20)

    def dispatch(request):
        try:
            data = app.handle(request["action"], request.get("payload") or {})
            send({"id": request["id"], "result": data})
        except Exception as exc:
            send({"id": request["id"], "error": public_error(exc)})
        finally:
            slots.release()

    try:
        for line in sys.stdin:
            request = json.loads(line)
            if "componentReply" in request:
                demand.reply(request)
                continue
            if not slots.acquire(False):
                send({"id": request["id"], "error": "请求较多，请稍后重试。"})
                continue
            threading.Thread(target=dispatch, args=(request,), daemon=True).start()
    finally:
        app.close()


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    WIRE.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    os.environ["PYTHONIOENCODING"] = "utf-8"
    os.environ["YTDLP_NO_PLUGINS"] = "1"
    os.environ.setdefault("VIDEODW_BIN", str(ROOT / "tools" / "bin"))
    # Ensure bundled runtimes win over unrelated bare executable names.
    if os.environ.get("REELINK_V2") != "1":
        os.environ["PATH"] = os.environ["VIDEODW_BIN"] + os.pathsep + os.environ.get("PATH", "")
    with contextlib.redirect_stdout(sys.stderr):
        from . import demand

        demand.connect(send, sys.argv[1] == "native")
        if sys.argv[1] == "analysis":
            from .ai_worker import serve_one

            serve_one(send)
            return
        # Native probe/worker modes are local files. Only the warm process uses yt-dlp.
        if (
            sys.argv[1] == "warm" or (not demand.NATIVE and sys.argv[1] in ("worker", "probe"))
        ) and os.environ.get("VIDEODW_DATA"):
            from .updates import activate

            activate(Path(os.environ["VIDEODW_DATA"]))
        {"native": native, "warm": warm, "worker": worker, "probe": probe}[sys.argv[1]]()


if __name__ == "__main__":
    main()
