"""URL validation that stops the scraper from being pointed at internal networks (SSRF)."""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlsplit

ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {80, 443}


class UnsafeURLError(ValueError):
    """Raised when a URL must not be fetched."""


def private_targets_allowed() -> bool:
    """Escape hatch for local development and tests only. Never set this in production."""
    return os.environ.get("SCRAPY_MCP_ALLOW_PRIVATE") == "1"


def _is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%", 1)[0])
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


def check_url(url: str) -> str:
    """Return the URL unchanged if it is safe to fetch, otherwise raise UnsafeURLError."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise UnsafeURLError(f"Invalid URL: {url!r}") from exc

    if parts.scheme not in ALLOWED_SCHEMES:
        raise UnsafeURLError(f"Only http and https URLs are allowed, got {parts.scheme!r}")
    host = parts.hostname
    if not host:
        raise UnsafeURLError(f"URL has no host: {url!r}")
    if parts.username or parts.password:
        raise UnsafeURLError("URLs with credentials are not allowed")

    if private_targets_allowed():
        return url

    if port is not None and port not in ALLOWED_PORTS:
        raise UnsafeURLError(f"Port {port} is not allowed (only 80 and 443)")

    try:
        infos = socket.getaddrinfo(host, port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise UnsafeURLError(f"Could not resolve host {host!r}") from exc

    for *_, sockaddr in infos:
        if not _is_public(sockaddr[0]):
            raise UnsafeURLError(f"Host {host!r} resolves to a non-public address")
    return url
