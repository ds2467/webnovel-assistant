"""Regression tests: private-file hardening must not flash console windows."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import timedelta
from pathlib import Path

from app.storage import atomic
from app.use_cases.client_auth import (
    ClientSessionService,
    ONLINE_STAMP_INTERVAL_SECONDS,
    _iso,
    _utc_now,
)


def test_hidden_console_flags_match_platform() -> None:
    if os.name == "nt":
        assert atomic._hidden_console_flags() == getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    else:
        assert atomic._hidden_console_flags() == 0


def test_harden_private_file_runs_icacls_without_console_window(monkeypatch, tmp_path: Path) -> None:
    """A windowed desktop build must spawn icacls with CREATE_NO_WINDOW."""

    class FakeOs:
        name = "nt"
        environ = os.environ
        chmod = staticmethod(os.chmod)

    calls: list[dict] = []

    class FakeSubprocess:
        SubprocessError = subprocess.SubprocessError

        @staticmethod
        def run(command, **kwargs):
            calls.append({"command": command, "kwargs": kwargs})
            return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(atomic, "os", FakeOs)
    monkeypatch.setattr(atomic, "subprocess", FakeSubprocess)
    target = tmp_path / "client_sessions.json"
    target.write_text("{}", "utf-8")

    atomic.harden_private_file(target)

    assert len(calls) == 1
    assert calls[0]["command"][0] == "icacls"
    assert calls[0]["kwargs"]["creationflags"] == getattr(
        subprocess, "CREATE_NO_WINDOW", 0x08000000
    )


def test_resolve_checked_skips_redundant_session_rewrites(tmp_path: Path) -> None:
    """Switching modules fires many API calls; the session file must not be
    rewritten on each successful probe within the stamp interval."""

    class OnlineClient:
        def me(self, token: str) -> dict:
            return {"id": "u-1", "username": "author", "status": "active"}

    service = ClientSessionService(tmp_path / "data", "http://central.test", client=OnlineClient())
    token, record = service._create_local_session({
        "token": "central-token", "csrfToken": "csrf",
        "expiresAt": _iso(_utc_now() + timedelta(days=7)),
        "user": {"id": "u-1", "username": "author", "status": "active"},
    })
    writes: list[int] = []
    original_save = service._save
    service._save = lambda sessions: (writes.append(1), original_save(sessions))[1]  # type: ignore[method-assign]

    first = service.resolve_checked(token)
    second = service.resolve_checked(token)
    assert first and second and second["user"]["id"] == "u-1"
    assert writes == []

    raw = json.loads(service.sessions_path.read_text("utf-8"))
    key = next(iter(raw["sessions"]))
    raw["sessions"][key]["lastOnlineAt"] = _iso(
        _utc_now() - timedelta(seconds=ONLINE_STAMP_INTERVAL_SECONDS + 5)
    )
    service.sessions_path.write_text(json.dumps(raw), "utf-8")

    assert service.resolve_checked(token) is not None
    assert len(writes) == 1
    refreshed = json.loads(service.sessions_path.read_text("utf-8"))
    assert refreshed["sessions"][key]["lastOnlineAt"] != raw["sessions"][key]["lastOnlineAt"]
