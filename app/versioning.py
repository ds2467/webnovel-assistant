"""Application version and client/server compatibility helpers."""

from __future__ import annotations

import os
import re

from app import __version__

APP_VERSION = __version__
DEFAULT_MIN_CLIENT_VERSION = "2.0.0"
QUOTA_TIMEZONE = "Asia/Shanghai"


def get_min_client_version() -> str:
    """Lowest client version accepted by the central service (env override)."""

    raw = os.environ.get("SHIMO_MIN_CLIENT_VERSION", "").strip()
    return raw or DEFAULT_MIN_CLIENT_VERSION


def parse_version(value: str) -> tuple[int, ...]:
    raw = (value or "").strip()
    if not re.fullmatch(r"\d+(?:\.\d+)*", raw):
        raise ValueError(f"Invalid numeric version: {value!r}")
    parts = [int(chunk) for chunk in raw.split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def compare_versions(left: str, right: str) -> int:
    a, b = parse_version(left), parse_version(right)
    size = max(len(a), len(b))
    a += (0,) * (size - len(a))
    b += (0,) * (size - len(b))
    return (a > b) - (a < b)


def is_client_supported(
    client_version: str, min_version: str | None = None
) -> bool:
    required = (min_version if min_version is not None else get_min_client_version()).strip()
    if not required:
        return True
    try:
        return compare_versions(client_version or "0.0.0", required) >= 0
    except ValueError:
        return False


def upgrade_message(client_version: str, min_version: str) -> str:
    return (
        f"当前客户端版本 {client_version or '未知'} 过低，"
        f"中心服务要求至少 {min_version}，请升级客户端后再登录"
    )