"""Trust-aware reverse proxy header parsing for the central service.

Only peers explicitly listed in ``SHIMO_TRUSTED_PROXIES`` (default loopback)
may supply ``X-Forwarded-For`` / ``X-Forwarded-Proto``. Direct connections from
untrusted peers always ignore forwarded headers so that client IP, login rate
limits and Cookie ``Secure`` cannot be spoofed.
"""

from __future__ import annotations

import ipaddress
import os
from typing import Iterable

from fastapi import Request

DEFAULT_TRUSTED_PROXIES = ("127.0.0.1/32", "::1/128")
# Starlette TestClient uses a synthetic non-routable peer name.
TESTCLIENT_PEER = "testclient"
FORWARDING_HEADER_NAMES = (
    "x-forwarded-for",
    "x-forwarded-proto",
    "x-forwarded-host",
    "x-real-ip",
    "forwarded",
)


def has_forwarding_headers(request: Request) -> bool:
    """Return True when a proxy-style forwarding header is present."""

    return any(
        request.headers.get(name, "").strip() for name in FORWARDING_HEADER_NAMES
    )


def proxy_headers_enabled() -> bool:
    return os.environ.get("SHIMO_TRUST_PROXY", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def parse_trusted_proxies(raw: str | Iterable[str] | None = None) -> list[str]:
    if raw is None:
        raw = os.environ.get("SHIMO_TRUSTED_PROXIES", "")
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",") if part.strip()]
    else:
        items = [str(part).strip() for part in raw if str(part).strip()]
    return items or list(DEFAULT_TRUSTED_PROXIES)


def _as_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def _peer_is_trusted(peer: str, trusted: Iterable[str]) -> bool:
    address = _as_ip(peer)
    if address is None:
        return False
    for entry in trusted:
        try:
            if address in ipaddress.ip_network(entry, strict=False):
                return True
        except ValueError:
            continue
    return False


def is_loopback_ip(ip: str) -> bool:
    """Return True for a loopback address (or Starlette's synthetic TestClient)."""

    cleaned = (ip or "").strip()
    if cleaned == TESTCLIENT_PEER:
        return True
    address = _as_ip(cleaned)
    return bool(address and address.is_loopback)


def _effective_options(request: Request, *, enabled: bool | None, trusted: Iterable[str] | None):
    state = request.app.state if hasattr(request.app, "state") else None
    if enabled is None:
        enabled = bool(getattr(state, "proxy_headers", False)) if state else proxy_headers_enabled()
    if trusted is None:
        configured = getattr(state, "trusted_proxies", None) if state else None
        trusted = configured if configured is not None else parse_trusted_proxies()
    return enabled, list(trusted)


def client_ip(
    request: Request,
    *,
    enabled: bool | None = None,
    trusted: Iterable[str] | None = None,
) -> str:
    """Resolve the real client IP, honouring X-Forwarded-For only behind trusted proxies."""

    peer = request.client.host if request.client else ""
    use_forwarded, trusted_list = _effective_options(request, enabled=enabled, trusted=trusted)
    if not use_forwarded or not _peer_is_trusted(peer, trusted_list):
        return peer
    forwarded = request.headers.get("X-Forwarded-For", "")
    candidates = [part.strip() for part in forwarded.split(",") if part.strip()]
    if not candidates:
        return peer
    # Walk from the right, skipping proxy hops we trust, to find the original client.
    for candidate in reversed(candidates):
        candidate_ip = _as_ip(candidate)
        if candidate_ip is None:
            # Unparseable hops are not trusted proxies; treat as the client.
            return candidate
        if not _peer_is_trusted(candidate, trusted_list):
            return candidate
    return candidates[0]


def is_https(
    request: Request,
    *,
    enabled: bool | None = None,
    trusted: Iterable[str] | None = None,
) -> bool:
    """Determine the external scheme, honouring forwarded headers only behind trusted proxies."""

    peer = request.client.host if request.client else ""
    use_forwarded, trusted_list = _effective_options(request, enabled=enabled, trusted=trusted)
    if use_forwarded and _peer_is_trusted(peer, trusted_list):
        proto = request.headers.get("X-Forwarded-Proto", "")
        if proto:
            first = proto.split(",")[0].strip().lower()
            if first == "https":
                return True
            if first == "http":
                return False
        if request.headers.get("X-Forwarded-Ssl", "").strip().lower() == "on":
            return True
    return request.url.scheme == "https"


__all__ = [
    "DEFAULT_TRUSTED_PROXIES",
    "FORWARDING_HEADER_NAMES",
    "client_ip",
    "has_forwarding_headers",
    "is_https",
    "is_loopback_ip",
    "parse_trusted_proxies",
    "proxy_headers_enabled",
]
