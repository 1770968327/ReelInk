"""Public web addresses. Validation at paste time never performs a DNS lookup."""

from __future__ import annotations

import re
import socket
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network
from urllib.parse import quote, urlsplit, urlunsplit

INVALID_ADDRESS = "请使用不含账号或密码的公开 HTTP 或 HTTPS 视频链接。"
PRIVATE_ADDRESS = "仅支持公网视频，已拦截本机、内网或保留地址。"
PROXY_REQUIRED = "域名指向代理虚拟地址，请检查本机 HTTP 代理和 DNS 设置。"
PROXY_UNSUPPORTED = "通用网页仅支持直连或本机无账号的 HTTP 代理，请检查系统代理设置。"

_LOCAL_TLDS = {
    "arpa",
    "corp",
    "example",
    "home",
    "internal",
    "intranet",
    "invalid",
    "lan",
    "local",
    "localdomain",
    "localhost",
    "onion",
    "private",
    "test",
}
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_TUNNELS = tuple(map(ip_network, ("64:ff9b::/96", "64:ff9b:1::/48", "2001::/32", "2002::/16")))
# Local HTTP proxies can publish paired benchmarking IPv4 / IPv6 answers.
# Neither block is a destination, including when the URL is an IP literal.
_PROXY_POOLS = (ip_network("198.18.0.0/15"), ip_network("2001:2::/48"))


def _synthetic(ip: IPv4Address | IPv6Address) -> bool:
    return any(ip in network for network in _PROXY_POOLS)


def public_ip(ip: IPv4Address | IPv6Address) -> bool:
    if _synthetic(ip):
        return False
    if isinstance(ip, IPv6Address):
        if ip.ipv4_mapped:
            return public_ip(ip.ipv4_mapped)
        if ip.scope_id or any(ip in block for block in _TUNNELS):
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local)


def _host(name: str) -> str:
    try:
        host = name.encode("idna").decode("ascii").lower().removesuffix(".")
    except UnicodeError:
        raise ValueError(INVALID_ADDRESS) from None
    try:
        ip = ip_address(host)
    except ValueError:
        labels = host.split(".")
        if (
            len(host) > 253
            or len(labels) < 2
            or not all(_LABEL.fullmatch(label) for label in labels)
            # Do not let the OS interpret compact, octal or hexadecimal IPv4.
            or not re.fullmatch(r"[a-z]{2,63}|xn--[a-z0-9-]+", labels[-1])
            or labels[-1] in _LOCAL_TLDS
            or labels[0] == "localhost"
        ):
            raise ValueError(PRIVATE_ADDRESS) from None
        return host
    if not public_ip(ip):
        raise ValueError(PRIVATE_ADDRESS)
    return f"[{ip}]" if ip.version == 6 else str(ip)


def normalize_web_url(url: str) -> str:
    """Preserve the exact path and query of signed media URLs. Strip fragments,
    including extractor control data. Check the DNS answers again at connection time.
    """
    if not isinstance(url, str) or len(url) > 8192 or re.search(r"[\s\\\x00-\x1f\x7f]", url):
        raise ValueError(INVALID_ADDRESS)
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise ValueError(INVALID_ADDRESS) from None
    if (
        parts.scheme not in {"http", "https"}
        or not host
        or port == 0
        or parts.netloc.endswith(":")
        or "@" in parts.netloc
        or "%" in parts.netloc
        or ("[" in parts.netloc and not re.fullmatch(r"\[[a-fA-F0-9.:]+\](?::[0-9]+)?", parts.netloc))
    ):
        raise ValueError(INVALID_ADDRESS)
    netloc = _host(host)
    if port and port != (443 if parts.scheme == "https" else 80):
        netloc += f":{port}"
    safe = "/!$&'()*+,;=:@%-._~"
    try:
        path = quote(parts.path or "/", safe=safe)
        query = quote(parts.query, safe=safe + "?")
    except UnicodeError:
        raise ValueError(INVALID_ADDRESS) from None
    normalized = urlunsplit((parts.scheme, netloc, path, query, ""))
    if len(normalized) > 8192:
        raise ValueError(INVALID_ADDRESS)
    return normalized


def _local_proxy(proxy: str) -> tuple[str, int]:
    try:
        parsed = urlsplit(proxy)
        host = ip_address(parsed.hostname or "")
        port = parsed.port
        if (
            parsed.scheme == "http"
            and host.is_loopback
            and port
            and not parsed.query
            and not parsed.fragment
            and not parsed.username
            and not parsed.password
            and "@" not in parsed.netloc
            and "%" not in parsed.netloc
            and parsed.path in {"", "/"}
        ):
            return str(host), port
    except ValueError:
        pass
    raise ValueError(PROXY_UNSUPPORTED)


def route(url: str, proxy: str | None) -> tuple[tuple[str, ...], tuple[str, int] | None]:
    """Resolve once and give the transport numeric endpoints, never a hostname
    to look up again. Only a trusted local proxy may resolve its own synthetic
    DNS entries remotely. Literal benchmark addresses are always rejected.
    """
    parsed = urlsplit(normalize_web_url(url))
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    addresses = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    ips = tuple(dict.fromkeys(ip_address(addr[4][0]) for addr in addresses))
    if not ips:
        raise ValueError(PRIVATE_ADDRESS)
    local = _local_proxy(proxy) if proxy else None
    if all(public_ip(ip) for ip in ips):
        return tuple(map(str, ips)), local
    if all(_synthetic(ip) for ip in ips):
        if not local:
            raise ValueError(PROXY_REQUIRED)
        return (), local
    raise ValueError(PRIVATE_ADDRESS)
