"""Bounded OpenAI-compatible HTTP transport. Never log remote errors or replay a sent POST."""

from __future__ import annotations

import http.client
import ipaddress
import json
import math
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

from .media_policy import MediaError

_BAD_URL = "请填写不含用户名、密钥、查询参数或片段的 API 基础地址。"
_SLOW = "AI 服务响应超时，请稍后重试。"
_NETWORK = "无法连接 AI 服务，请检查服务地址与网络。"
_MALFORMED = "AI 服务返回的内容格式不正确，请检查接口类型与模型。"
_TOO_LARGE = "AI 服务返回内容过大，请缩短输入后重试。"
_LIMIT = 16 * 1024 * 1024


def normalize_base(raw: str) -> tuple[str, bool]:
    """An endpoint pasted as a base URL is stripped, without losing its gateway prefix."""
    if not isinstance(raw, str) or len(raw) > 2048 or re.search(r"[\x00-\x20\\?#@]", raw):
        raise MediaError(_BAD_URL)
    try:
        parts = urlsplit(raw)
        host, port = parts.hostname, parts.port
        if not host or parts.scheme not in ("https", "http") or parts.netloc.endswith(":") or port == 0:
            raise ValueError
        if not re.fullmatch(r"[\w:.-]+", host, re.ASCII) or "_" in host:
            raise ValueError
        if ":" in host or re.fullmatch(r"[\d.]+", host):
            address = ipaddress.ip_address(host)
            local = address.is_loopback
            host = f"[{address}]" if address.version == 6 else str(address)
        else:
            local = host == "localhost"
            if any(not item or item.startswith("-") or item.endswith("-") for item in host.split(".")):
                raise ValueError
        if parts.netloc.lower() != host and parts.netloc.lower() != f"{host}:{port}":
            raise ValueError
        if port:
            host += f":{port}"
        if not local and parts.scheme != "https":
            raise MediaError("云端服务必须使用 HTTPS。只有本机回环地址可以使用 HTTP。")
        path = parts.path.rstrip("/")
        if not re.fullmatch(r"[/a-zA-Z0-9_.~:+-]*", path) or any(p in (".", "..") for p in path.split("/")):
            raise ValueError
        path = re.sub(r"/(?:chat/completions|responses|audio/transcriptions|models)$", "", path)
        return f"{parts.scheme}://{host}{path or '/v1'}", local
    except ValueError:
        raise MediaError(_BAD_URL) from None


def timeout_seconds(timeout: float) -> float:
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 3600:
        raise MediaError("服务超时时间应在 0 到 3600 秒之间。")
    return float(timeout)


def error_message(status, payload=None):
    # Deliberately never return third-party text; relays can echo keys, input or full request URLs.
    if isinstance(payload, dict):
        payload = payload.get("error") or payload
    codes = (
        " ".join(str(payload.get(k, "")) for k in ("type", "code", "message")).lower()
        if isinstance(payload, dict)
        else ""
    )
    if status in (401, 403) or "invalid_api_key" in codes:
        return "AI 服务拒绝访问，请检查密钥、权限与服务地址。"
    if status == 402 or "insufficient_quota" in codes or "billing_hard_limit" in codes:
        return "AI 服务额度不足，请检查账户余额。"
    if status == 429 or "rate_limit" in codes:
        return "AI 服务请求过于频繁，请稍后重试。"
    if status in (408, 504):
        return _SLOW
    if status == 413:
        return "请求内容过大，请缩短文本或减少图片。"
    if any(
        code in codes
        for code in (
            "context_length",
            "context window",
            "maximum context",
            "too many tokens",
            "input_too_long",
            "上下文长度",
        )
    ):
        return "输入超出模型上下文长度，请缩短文本或减少图片。"
    if status == 404 or "model_not_found" in codes:
        return "找不到 AI 模型或接口，请检查模型名称与地址前缀。"
    if status == 415 or "unsupported_image" in codes or "invalid_image" in codes:
        return "模型不支持当前媒体格式，请检查模型和文件。"
    if 500 <= status < 600:
        return "AI 服务暂时无法处理请求，请稍后重试。"
    if status in (400, 405, 422):
        return "AI 接口不接受此请求，请检查接口类型、模型和输入格式。"
    return "AI 请求失败，请检查模型和服务配置。"


def _checked(event: object) -> dict:
    if not isinstance(event, dict):
        raise MediaError(_MALFORMED)
    kind = event.get("type")
    if isinstance(event.get("response"), dict):
        response = event["response"]
        if response.get("error") or response.get("status") == "failed":
            raise MediaError(error_message(0, response))
        if response.get("status") == "incomplete":
            raise MediaError("模型未完成输出，请缩短输入或调整模型限制。")
    if event.get("error") or kind in ("error", "response.failed") or event.get("status") == "failed":
        raise MediaError(error_message(0, event.get("response") or event))
    if kind == "response.incomplete" or event.get("status") == "incomplete":
        raise MediaError("模型未完成输出，请缩短输入或调整模型限制。")
    return event


def _parse(body: bytes) -> list[dict]:
    # Relays sometimes use application/json or text/plain even for an event stream.
    try:
        raw = body.decode("utf-8-sig").strip()
        if raw.startswith("{"):
            return [_checked(json.loads(raw))]
        result = []
        partial = False
        for chunk in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n\n"):
            kind = ""
            fields = []
            for line in chunk.split("\n"):
                if line.startswith("event:"):
                    kind = line[6:].strip()
                elif line.startswith("data:"):
                    fields.append(line[5:].lstrip())
            if not fields:
                continue
            terminated = fields[-1].strip() == "[DONE]"
            if terminated:
                fields.pop()
            # SSE joins repeated data fields with a newline. Some gateways omit
            # the empty line between independent, single-line JSON events.
            records = []
            if any(fields):
                try:
                    records = [json.loads("\n".join(fields))]
                except ValueError:
                    records = [json.loads(field) for field in fields if field]
            for item in records:
                if isinstance(item, dict) and kind:
                    item.setdefault("type", kind)
                event = _checked(item)
                if len(result) >= 65536:
                    raise MediaError(_TOO_LARGE)
                result.append(event)
                tag = event.get("type")
                if tag in ("response.output_text.delta", "transcript.text.delta"):
                    partial = True
                elif tag in (
                    "response.output_text.done",
                    "response.output_item.done",
                    "response.completed",
                    "transcript.text.done",
                ):
                    partial = False
                choices = event.get("choices")
                if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                    if "delta" in choices[0]:
                        partial = True
                    if choices[0].get("finish_reason"):
                        partial = False
            if terminated:
                partial = False
                break
        if not result:
            raise ValueError
        if partial:
            raise MediaError("AI 响应传输中断，请稍后重试。")
        return result
    except (ValueError, RecursionError, UnicodeError):
        raise MediaError(_MALFORMED) from None


def _receive(response, limit):
    if response.length and response.length > limit:
        raise MediaError(_TOO_LARGE)
    raw = bytearray()
    while True:
        block = response.read1(min(65536, limit + 1 - len(raw)))
        if not block:
            if response.length:
                raise MediaError("AI 响应传输中断，请稍后重试。")
            break
        raw.extend(block)
        if len(raw) > limit:
            raise MediaError(_TOO_LARGE)
        if raw[-64:].rstrip().endswith((b"data: [DONE]", b"data:[DONE]")):
            break
    return bytes(raw)


def _cutoff(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _route_hint(profile, endpoint, status=0):
    http = "（HTTP 404）" if status == 404 else ""
    if endpoint == "/audio/transcriptions":
        return (
            f"语音转写服务找不到模型或接口{http}。请核对 /audio/transcriptions 和转写模型，"
            "也可以在“AI 设置 → 模型分配”选择本机转写。"
        )
    if endpoint == "/models":
        return f"无法获取模型列表{http}。部分中转不提供 /models，可手动填写模型名称并测试连接。"
    purpose = "画面识别" if profile.get("purpose") == "vision" else "文字服务"
    path = "/responses" if endpoint == "/responses" else "/chat/completions"
    return f"{purpose}找不到模型或接口{http}。请检查模型名称、地址前缀与接口类型（{path}）。"


def request(
    profile: dict, endpoint: str, *, body: bytes | None = None, content_type="application/json", timeout=110
) -> list[dict]:
    base, local = normalize_base(profile["baseUrl"])
    address = urlsplit(base)
    token = profile["apiKey"]
    if not token and not local:
        raise MediaError("请先填写该服务的 API 密钥。")
    headers = {
        "Accept": "application/json, text/event-stream",
        "Connection": "close",
        "User-Agent": "LiteSave/2.0",
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        headers["Content-Type"] = content_type
    deadline = time.monotonic() + timeout_seconds(timeout)
    for attempt in range(2):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise MediaError(_SLOW)
        secure = address.scheme == "https"
        # http.client never follows a redirect or passes localhost traffic to the system proxy.
        cls = http.client.HTTPSConnection if secure else http.client.HTTPConnection
        host = "127.0.0.1" if not secure and address.hostname == "localhost" else address.hostname
        conn = None
        sent = False
        timer = None
        try:
            conn = cls(host, address.port, timeout=min(15, remaining))
            conn.connect()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise MediaError(_SLOW)
            conn.sock.settimeout(remaining)
            timer = threading.Timer(remaining, _cutoff, args=(conn.sock,))
            timer.daemon = True
            timer.start()
            sent = True
            conn.request("POST" if body is not None else "GET", address.path + endpoint, body, headers)
            with conn.getresponse() as response:
                status = response.status
                if 300 <= status < 400:
                    raise MediaError("AI 接口发生重定向。请直接填写最终地址，密钥未转发。")
                if status == 200:
                    data = _receive(response, _LIMIT)
                    if time.monotonic() >= deadline:
                        raise MediaError(_SLOW)
                    try:
                        return _parse(data)
                    except MediaError as exc:
                        if str(exc) == error_message(404):
                            raise MediaError(_route_hint(profile, endpoint)) from None
                        raise
                if body is None and not attempt and status in (429, 502, 503, 504):
                    try:
                        delay = float(response.getheader("Retry-After", "0.35"))
                    except ValueError:
                        delay = math.inf
                    if 0 <= delay <= 2 and deadline - time.monotonic() > delay:
                        time.sleep(delay)
                        continue
                try:
                    details = json.loads(response.read1(65536))
                except (ValueError, RecursionError, OSError, http.client.HTTPException):
                    details = None
                message = error_message(status, details)
                if message == error_message(404):
                    message = _route_hint(profile, endpoint, status)
                elif endpoint == "/audio/transcriptions":
                    message = "语音转写失败。" + message
                raise MediaError(message)
        except ssl.SSLError:
            raise MediaError("无法验证 AI 服务的安全连接，请检查 HTTPS 证书。") from None
        except TimeoutError:
            raise MediaError(_SLOW) from None
        except (OSError, http.client.HTTPException, UnicodeError):
            if time.monotonic() >= deadline:
                raise MediaError(_SLOW) from None
            if not attempt and (not sent or body is None) and deadline - time.monotonic() > 0.25:
                time.sleep(0.2)
                continue
            raise MediaError(_NETWORK) from None
        finally:
            if timer:
                timer.cancel()
            if conn is not None:
                conn.close()
    raise MediaError(_NETWORK)
