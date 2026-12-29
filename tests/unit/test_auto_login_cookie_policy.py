"""Auto-login cookie lifetime and attribute policy can be configured, not hardcoded."""

from __future__ import annotations

import pytest

from app.use_cases.auto_login import (
    DEFAULT_MAX_AGE_DAYS,
    DEFAULT_SAMESITE,
    DEFAULT_SECURE_MODE,
    ENV_MAX_AGE_DAYS,
    ENV_SAMESITE,
    ENV_SECURE,
    auto_login_cookie_attributes,
    auto_login_cookie_policy,
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (ENV_MAX_AGE_DAYS, ENV_SAMESITE, ENV_SECURE):
        monkeypatch.delenv(name, raising=False)


def test_default_policy_matches_documented_defaults() -> None:
    policy = auto_login_cookie_policy()
    assert policy.max_age_days == DEFAULT_MAX_AGE_DAYS == 30
    assert policy.max_age_seconds == 30 * 24 * 3600
    assert policy.samesite == DEFAULT_SAMESITE == "strict"
    assert policy.secure_mode == DEFAULT_SECURE_MODE == "auto"
    assert policy.httponly is True
    assert policy.path == "/"

    # auto 模式：HTTP 下不强制 Secure，HTTPS 下启用。
    assert auto_login_cookie_attributes("http")["secure"] is False
    assert auto_login_cookie_attributes("https")["secure"] is True


def test_env_overrides_lifetime_and_cookie_attributes(monkeypatch) -> None:
    monkeypatch.setenv(ENV_MAX_AGE_DAYS, "7")
    monkeypatch.setenv(ENV_SAMESITE, "Lax")
    monkeypatch.setenv(ENV_SECURE, "always")

    attributes = auto_login_cookie_attributes("http")
    assert attributes == {
        "max_age": 7 * 24 * 3600,
        "httponly": True,
        "samesite": "lax",
        "secure": True,
        "path": "/",
    }


def test_secure_never_disables_secure_attribute_on_https(monkeypatch) -> None:
    monkeypatch.setenv(ENV_SECURE, "never")
    assert auto_login_cookie_attributes("https")["secure"] is False


def test_samesite_none_forces_secure(monkeypatch) -> None:
    # 浏览器要求 SameSite=None 必须同时带 Secure，即使配置了 never。
    monkeypatch.setenv(ENV_SAMESITE, "none")
    monkeypatch.setenv(ENV_SECURE, "never")
    attributes = auto_login_cookie_attributes("http")
    assert attributes["samesite"] == "none"
    assert attributes["secure"] is True


@pytest.mark.parametrize(
    ("raw_days", "expected_days"),
    [("1", 1), ("365", 365), ("0", 30), ("366", 30), ("abc", 30), ("-5", 30)],
)
def test_invalid_lifetime_falls_back_to_default(
    monkeypatch, raw_days: str, expected_days: int
) -> None:
    monkeypatch.setenv(ENV_MAX_AGE_DAYS, raw_days)
    assert auto_login_cookie_policy().max_age_days == expected_days


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("lax", "lax"), ("strict", "strict"), ("none", "none"), ("weird", "strict")],
)
def test_invalid_samesite_falls_back_to_default(
    monkeypatch, raw: str, expected: str
) -> None:
    monkeypatch.setenv(ENV_SAMESITE, raw)
    assert auto_login_cookie_policy().samesite == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("auto", "auto"),
        ("always", "always"),
        ("true", "always"),
        ("never", "never"),
        ("false", "never"),
        ("maybe", "auto"),
    ],
)
def test_invalid_secure_mode_falls_back_to_default(
    monkeypatch, raw: str, expected: str
) -> None:
    monkeypatch.setenv(ENV_SECURE, raw)
    assert auto_login_cookie_policy().secure_mode == expected
