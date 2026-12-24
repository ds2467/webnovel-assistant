"""Clearing local login sessions forces the desktop shell back to the login page."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.use_cases.client_auth import ClientSessionService


def _create_session(service: ClientSessionService) -> str:
    token, _record = service._create_local_session(
        {
            "user": {"id": "u-1", "username": "author", "role": "admin"},
            "token": "central-token",
            "csrfToken": "central-csrf",
            "expiresAt": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        }
    )
    return token


def test_clear_local_sessions_invalidates_existing_tokens(tmp_path):
    service = ClientSessionService(tmp_path, "http://127.0.0.1:8000")
    token = _create_session(service)
    assert service.resolve(token) is not None

    service.clear_local_sessions()

    assert service.resolve(token) is None
    assert service.active_records() == []


def test_clear_local_sessions_is_noop_when_already_empty(tmp_path):
    service = ClientSessionService(tmp_path, "http://127.0.0.1:8000")

    service.clear_local_sessions()

    assert service.resolve("unknown") is None
    assert not service.sessions_path.exists()