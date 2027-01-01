"""Guard outbound model upstream URLs against SSRF and credential exfiltration.

Both the local credential store and the central model gateway attach a
``Authorization: Bearer <api_key>`` header to the configured upstream URL. An
unrestricted HTTPS URL lets a malicious or misconfigured channel point that
header at cloud metadata services, private LAN hosts or loopback admin ports.
This module enforces a minimal, explicit allow policy before any request is
made.
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.request
from urllib.parse import urlsplit

from app.models import BusinessRuleError

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
BLOCKED_SUFFIXES = (".internal", ".local", ".home.arpa", ".lan", ".localhost")
BLOCKED_HOSTNAMES = frozenset({
    "metadata",
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
    "instance-data.ec2.internal",
})


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect so bearer tokens never reach another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def is_forbidden_ip(ip_text: str, *, allow_loopback: bool = True) -> bool:
    """Return True for IPs that must never receive an upstream API key."""

    try:
        address = ipaddress.ip_address(ip_text.strip("[]"))
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return is_forbidden_ip(str(address.ipv4_mapped), allow_loopback=allow_loopback)
    if address.is_loopback:
        return not allow_loopback
    return (
        address.is_private
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or (isinstance(address, ipaddress.IPv4Address)
            and ipaddress.ip_address("100.64.0.0") <= address <= ipaddress.ip_address("100.127.255.255"))
    )


def _resolved_ips(hostname: str, port: int | None) -> list[str]:
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError, ValueError):
        # Unresolvable hosts cannot be reached anyway; do not block offline
        # configuration or tests with synthetic hostnames.
        return []
    return [
        str(info[4][0])
        for info in infos
        if info and info[4] and info[4][0]
    ]


def validate_upstream_url(url: str, *, allow_loopback: bool = True) -> str:
    """Validate and normalize an upstream OpenAI-compatible base URL.

    HTTPS is required for all non-loopback hosts. Loopback HTTP is permitted
    only for explicitly local model runtimes (e.g. Ollama). Private, link-local
    and cloud metadata addresses are rejected both literally and via DNS.
    """

    cleaned = (url or "").strip().rstrip("/")
    parsed = urlsplit(cleaned)
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if (
        parsed.scheme not in ("https", "http")
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise BusinessRuleError("接口地址必须为 HTTPS 或本机地址")
    if parsed.scheme == "http" and (not allow_loopback or hostname not in LOOPBACK_HOSTS):
        raise BusinessRuleError("接口地址必须为 HTTPS 或本机地址")
    if hostname in BLOCKED_HOSTNAMES or hostname.endswith(BLOCKED_SUFFIXES):
        raise BusinessRuleError("不允许使用内网或云元数据地址作为模型上游")

    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None
    if literal_ip is not None:
        if is_forbidden_ip(str(literal_ip), allow_loopback=allow_loopback):
            raise BusinessRuleError("不允许使用内网或云元数据地址作为模型上游")
    elif allow_loopback and hostname == "localhost":
        # "localhost" may resolve to ::1 or 127.0.0.1; both are loopback.
        pass
    else:
        for resolved in _resolved_ips(hostname, parsed.port):
            if is_forbidden_ip(resolved, allow_loopback=allow_loopback):
                raise BusinessRuleError("模型上游域名解析到内网或保留地址，已拒绝")
    return cleaned


__all__ = ["validate_upstream_url", "is_forbidden_ip", "LOOPBACK_HOSTS"]
