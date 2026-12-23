"""Pre-deployment hardening checks for the central service."""

from __future__ import annotations

import os
import sqlite3
import stat
import sys
from pathlib import Path

from app import serve_central
from app.backup_central import backup_central_db, restore_central_db
from app.storage.central_db import CentralDB


def test_serve_central_leaves_proxy_header_trust_to_app_layer(monkeypatch, tmp_path: Path) -> None:
    captured: dict = {}
    monkeypatch.setattr(
        serve_central.uvicorn,
        "run",
        lambda app, **kwargs: captured.update(app=app, **kwargs),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "serve_central",
            "--data-dir", str(tmp_path / "data"),
            "--proxy-headers",
            "--trusted-proxies", "10.0.0.5/32",
        ],
    )
    serve_central.main()

    assert captured["host"] == "127.0.0.1"
    # uvicorn's own proxy-header rewrite defaults to trusting 127.0.0.1/::1;
    # keeping it off makes --proxy-headers the single trust switch.
    assert captured["proxy_headers"] is False
    assert captured["app"].state.proxy_headers is True
    assert captured["app"].state.trusted_proxies == ["10.0.0.5/32"]


def test_serve_central_honours_trusted_proxies_env(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SHIMO_TRUSTED_PROXIES", "10.0.0.7/32")
    captured: dict = {}
    monkeypatch.setattr(
        serve_central.uvicorn,
        "run",
        lambda app, **kwargs: captured.update(app=app, **kwargs),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["serve_central", "--data-dir", str(tmp_path / "data"), "--proxy-headers"],
    )
    serve_central.main()
    assert captured["app"].state.trusted_proxies == ["10.0.0.7/32"]


def test_setup_loopback_guard_rejects_forwarded_request_without_proxy_headers(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from app.bootstrap import create_app

    app = create_app(
        app_mode="central",
        server_data_dir=tmp_path / "data",
        proxy_headers=False,
        trusted_proxies=["127.0.0.1/32"],
    )
    payload = {
        "username": "author",
        "displayName": "石三",
        "password": "strong-pass-1",
    }
    with TestClient(
        app, client=("127.0.0.1", 40001), base_url="http://127.0.0.1"
    ) as client:
        # A local reverse proxy without --proxy-headers would otherwise make
        # every remote caller look like 127.0.0.1 and allow admin takeover.
        forwarded = client.post(
            "/api/central/auth/setup",
            json=payload,
            headers={"X-Forwarded-For": "203.0.113.9"},
        )
        assert forwarded.status_code == 403
        assert forwarded.json()["code"] == "AUTH_SETUP_FORBIDDEN"
        direct = client.post("/api/central/auth/setup", json=payload)
        assert direct.status_code == 201


def test_central_db_backup_and_restore_are_private_and_clear_sidecars(tmp_path: Path) -> None:
    data = tmp_path / "data"
    db_path = data / "central.db"
    CentralDB(db_path)
    backup = backup_central_db(data)
    assert backup.is_file()

    if os.name != "nt":
        assert stat.S_IMODE(data.stat().st_mode) & 0o077 == 0
        assert stat.S_IMODE(db_path.stat().st_mode) & 0o077 == 0
        assert stat.S_IMODE(backup.stat().st_mode) & 0o077 == 0
        assert stat.S_IMODE(backup.parent.stat().st_mode) & 0o077 == 0

    for suffix in ("-journal", "-wal", "-shm"):
        (data / f"central.db{suffix}").write_text("stale", "utf-8")
    kept = restore_central_db(data, backup, confirm=True)
    assert kept != db_path
    for suffix in ("-journal", "-wal", "-shm"):
        assert not (data / f"central.db{suffix}").exists()
    with sqlite3.connect(str(db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    if os.name != "nt":
        assert stat.S_IMODE(db_path.stat().st_mode) & 0o077 == 0
        assert stat.S_IMODE(kept.stat().st_mode) & 0o077 == 0


def test_gitignore_covers_sqlite_transient_files() -> None:
    root = Path(__file__).resolve().parents[2]
    text = (root / ".gitignore").read_text("utf-8")
    for pattern in (
        "*.db",
        "*.db-shm",
        "*.db-wal",
        "*.db-journal",
        "*.db.restoring",
        "*.db.before-restore-*",
    ):
        assert pattern in text
