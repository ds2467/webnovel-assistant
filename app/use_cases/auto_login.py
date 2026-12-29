"""Encrypt and decrypt the client's single-account auto-login cookie.

The cookie stores the most recent successfully used username/password pair so
the same account on the same computer can enter without retyping the password.
The value is encrypted and authenticated with a random per-install key kept
next to the client's local session data.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from app.storage.atomic import atomic_write_text

logger = logging.getLogger("writing_workbench")

AUTO_LOGIN_COOKIE = "shimo_auto_login"
AUTO_LOGIN_KEY_FILE = "auto_login.key"

DEFAULT_MAX_AGE_DAYS = 30
MIN_MAX_AGE_DAYS = 1
MAX_MAX_AGE_DAYS = 365
DEFAULT_SAMESITE = "strict"
DEFAULT_SECURE_MODE = "auto"
# 兼容旧引用：未配置环境变量时的默认有效期（30 天）。
AUTO_LOGIN_MAX_AGE_SECONDS = DEFAULT_MAX_AGE_DAYS * 24 * 3600

ENV_MAX_AGE_DAYS = "SHIMO_AUTO_LOGIN_DAYS"
ENV_SAMESITE = "SHIMO_AUTO_LOGIN_SAMESITE"
ENV_SECURE = "SHIMO_AUTO_LOGIN_SECURE"

_SAMESITE_VALUES = ("strict", "lax", "none")
_SECURE_MODES = {
    "auto": "auto",
    "always": "always",
    "true": "always",
    "1": "always",
    "on": "always",
    "never": "never",
    "false": "never",
    "0": "never",
    "off": "never",
}
_VERSION = b"v1"
_NONCE_BYTES = 16
_MAC_BYTES = 32


@dataclass(frozen=True)
class AutoLoginCookiePolicy:
    """Effective cookie lifetime and attributes for the auto-login cookie.

    HttpOnly and Path are intentionally fixed: HttpOnly keeps the encrypted
    credentials away from page scripts, and the cookie only serves the local
    client origin at ``/``. The configurable dimensions are lifetime, SameSite
    and the Secure policy.
    """

    max_age_days: int = DEFAULT_MAX_AGE_DAYS
    samesite: str = DEFAULT_SAMESITE
    secure_mode: str = DEFAULT_SECURE_MODE
    httponly: bool = True
    path: str = "/"

    @property
    def max_age_seconds(self) -> int:
        return self.max_age_days * 24 * 3600


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _parse_max_age_days(raw: str) -> int:
    if not raw:
        return DEFAULT_MAX_AGE_DAYS
    try:
        days = int(raw)
    except ValueError:
        logger.warning(
            "忽略非法的 %s=%r，自动登录 cookie 有效期回退为默认 %s 天",
            ENV_MAX_AGE_DAYS, raw, DEFAULT_MAX_AGE_DAYS,
        )
        return DEFAULT_MAX_AGE_DAYS
    if not MIN_MAX_AGE_DAYS <= days <= MAX_MAX_AGE_DAYS:
        logger.warning(
            "%s=%s 超出范围 %s-%s，回退为默认 %s 天",
            ENV_MAX_AGE_DAYS, days, MIN_MAX_AGE_DAYS, MAX_MAX_AGE_DAYS,
            DEFAULT_MAX_AGE_DAYS,
        )
        return DEFAULT_MAX_AGE_DAYS
    return days


def _parse_samesite(raw: str) -> str:
    if not raw:
        return DEFAULT_SAMESITE
    value = raw.lower()
    if value not in _SAMESITE_VALUES:
        logger.warning(
            "忽略非法的 %s=%r，自动登录 cookie SameSite 回退为默认 %s",
            ENV_SAMESITE, raw, DEFAULT_SAMESITE,
        )
        return DEFAULT_SAMESITE
    return value


def _parse_secure_mode(raw: str) -> str:
    if not raw:
        return DEFAULT_SECURE_MODE
    mode = _SECURE_MODES.get(raw.lower())
    if mode is None:
        logger.warning(
            "忽略非法的 %s=%r，自动登录 cookie Secure 策略回退为默认 %s",
            ENV_SECURE, raw, DEFAULT_SECURE_MODE,
        )
        return DEFAULT_SECURE_MODE
    return mode


def auto_login_cookie_policy() -> AutoLoginCookiePolicy:
    """Read cookie lifetime and attributes from environment on each call.

    Reading at call time (instead of import time) keeps the settings editable
    per process without stale module-level caching, and keeps tests isolated.
    """

    return AutoLoginCookiePolicy(
        max_age_days=_parse_max_age_days(_env(ENV_MAX_AGE_DAYS)),
        samesite=_parse_samesite(_env(ENV_SAMESITE)),
        secure_mode=_parse_secure_mode(_env(ENV_SECURE)),
    )


def auto_login_cookie_attributes(scheme: str = "") -> dict[str, object]:
    """Build ``set_cookie`` keyword arguments for the current request scheme."""

    policy = auto_login_cookie_policy()
    secure = policy.secure_mode == "always" or (
        policy.secure_mode == "auto" and scheme.lower() == "https"
    )
    if policy.samesite == "none":
        # 浏览器要求 SameSite=None 必须同时带 Secure，否则整条 cookie 会被丢弃。
        secure = True
    return {
        "max_age": policy.max_age_seconds,
        "httponly": policy.httponly,
        "samesite": policy.samesite,
        "secure": secure,
        "path": policy.path,
    }


class AutoLoginCookie:
    """Encode/decode the auto-login cookie value with a local random key."""

    def __init__(self, base_dir: Path):
        self._key_path = Path(base_dir) / AUTO_LOGIN_KEY_FILE

    def _key(self) -> bytes:
        try:
            stored = base64.urlsafe_b64decode(
                self._key_path.read_text("ascii").strip()
            )
            if len(stored) == 32:
                return stored
        except (OSError, ValueError):
            pass
        key = secrets.token_bytes(32)
        atomic_write_text(
            self._key_path,
            base64.urlsafe_b64encode(key).decode("ascii"),
            "本地自动登录密钥写入失败",
            private=True,
        )
        return key

    @staticmethod
    def _subkeys(key: bytes) -> tuple[bytes, bytes]:
        return (
            hmac.new(key, b"shimo-auto-login-enc", hashlib.sha256).digest(),
            hmac.new(key, b"shimo-auto-login-mac", hashlib.sha256).digest(),
        )

    @staticmethod
    def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
        chunks: list[bytes] = []
        size = 0
        counter = 0
        while size < length:
            block = hmac.new(
                key, nonce + counter.to_bytes(4, "big"), hashlib.sha256
            ).digest()
            chunks.append(block)
            size += len(block)
            counter += 1
        return b"".join(chunks)[:length]

    def encode(self, username: str, password: str) -> str:
        raw = json.dumps(
            {"u": username, "p": password}, ensure_ascii=False
        ).encode("utf-8")
        enc_key, mac_key = self._subkeys(self._key())
        nonce = secrets.token_bytes(_NONCE_BYTES)
        stream = self._keystream(enc_key, nonce, len(raw))
        cipher = bytes(a ^ b for a, b in zip(raw, stream))
        mac = hmac.new(mac_key, _VERSION + nonce + cipher, hashlib.sha256).digest()
        token = base64.urlsafe_b64encode(nonce + mac + cipher).decode("ascii")
        return token.rstrip("=")

    def decode(self, value: str | None) -> tuple[str, str] | None:
        if not value or len(value) > 8192:
            return None
        try:
            padded = value + "=" * (-len(value) % 4)
            blob = base64.urlsafe_b64decode(padded.encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            return None
        if len(blob) < _NONCE_BYTES + _MAC_BYTES + 2:
            return None
        nonce = blob[:_NONCE_BYTES]
        mac = blob[_NONCE_BYTES:_NONCE_BYTES + _MAC_BYTES]
        cipher = blob[_NONCE_BYTES + _MAC_BYTES:]
        try:
            enc_key, mac_key = self._subkeys(self._key())
        except Exception:  # noqa: BLE001 - unreadable key makes the cookie invalid
            return None
        expected = hmac.new(
            mac_key, _VERSION + nonce + cipher, hashlib.sha256
        ).digest()
        if not hmac.compare_digest(mac, expected):
            return None
        try:
            stream = self._keystream(enc_key, nonce, len(cipher))
            decoded = json.loads(
                bytes(a ^ b for a, b in zip(cipher, stream)).decode("utf-8")
            )
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(decoded, dict):
            return None
        username = decoded.get("u")
        password = decoded.get("p")
        if (
            not isinstance(username, str)
            or not isinstance(password, str)
            or not username
            or not password
        ):
            return None
        return username, password


__all__ = [
    "AUTO_LOGIN_COOKIE",
    "AUTO_LOGIN_KEY_FILE",
    "AUTO_LOGIN_MAX_AGE_SECONDS",
    "DEFAULT_MAX_AGE_DAYS",
    "AutoLoginCookie",
    "AutoLoginCookiePolicy",
    "auto_login_cookie_attributes",
    "auto_login_cookie_policy",
]
