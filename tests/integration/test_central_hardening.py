"""Phase 4 hardening: health/version, login audit, audit filters and quota timezone."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.storage.central_db import CentralDB
from app.use_cases.central_models import CentralModelService
from app.versioning import APP_VERSION, compare_versions, is_client_supported


def _admin_headers(session: dict) -> dict:
    return {
        "Authorization": f"Bearer {session['token']}",
        "X-CSRF-Token": session["csrfToken"],
    }


def _bearer(session: dict) -> dict:
    return {"Authorization": f"Bearer {session['token']}"}


def _setup(client: TestClient) -> dict:
    response = client.post(
        "/api/central/auth/setup",
        json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_health_reports_version_and_quota_timezone(tmp_path: Path) -> None:
    app = create_app(app_mode="central", server_data_dir=tmp_path / "central")
    client = TestClient(app, base_url="http://127.0.0.1")
    with client:
        response = client.get("/api/central/health")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["status"] == "ok"
        assert data["serviceVersion"] == APP_VERSION
        assert data["minClientVersion"]
        assert data["quotaTimezone"] == "Asia/Shanghai"
        assert data["serverTime"]


def test_version_compare_helpers() -> None:
    assert compare_versions("2.0.0", "2.0.0") == 0
    assert compare_versions("2.1.0", "2.0.9") > 0
    assert compare_versions("2.0", "2.0.0") == 0
    assert is_client_supported("2.0.0", "2.0.0") is True
    assert is_client_supported("1.9.9", "2.0.0") is False
    assert is_client_supported("2.0.0", "") is True
    assert is_client_supported("2.0.0garbage", "2.0.0") is False
    assert is_client_supported("999.0.0", "not-a-version") is False


def test_login_audit_filters_and_permissions(tmp_path: Path) -> None:
    app = create_app(app_mode="central", server_data_dir=tmp_path / "central")
    client = TestClient(app, base_url="http://127.0.0.1")
    with client:
        admin = _setup(client)
        created = client.post(
            "/api/central/admin/users",
            headers=_admin_headers(admin),
            json={
                "username": "writer",
                "displayName": "写手甲",
                "password": "initial-pass-1",
                "role": "user",
                "mustChangePassword": False,
            },
        )
        assert created.status_code == 201, created.text

        bad = client.post(
            "/api/central/auth/login",
            json={"username": "writer", "password": "wrong-password"},
        )
        assert bad.status_code in (400, 401)
        ok = client.post(
            "/api/central/auth/login",
            json={"username": "writer", "password": "initial-pass-1"},
        )
        assert ok.status_code == 200
        writer = ok.json()["data"]

        # 普通用户不能查看登录记录
        forbidden = client.get("/api/central/admin/login-audit", headers=_bearer(writer))
        assert forbidden.status_code == 403

        page = client.get(
            "/api/central/admin/login-audit?username=writer&limit=10",
            headers=_bearer(admin),
        ).json()["data"]
        assert page["total"] >= 2
        assert all(item["username"] == "writer" for item in page["items"])
        reasons = [item["reason"] for item in page["items"]]
        assert "login" in reasons and "bad_credentials" in reasons

        failed = client.get(
            "/api/central/admin/login-audit?username=writer&ok=fail",
            headers=_bearer(admin),
        ).json()["data"]
        assert failed["total"] == 1
        assert failed["items"][0]["ok"] is False
        assert failed["items"][0]["reason"] == "bad_credentials"

        listed = client.get(
            "/api/central/admin/login-audit?limit=1&offset=1",
            headers=_bearer(admin),
        ).json()["data"]
        assert len(listed["items"]) == 1
        assert listed["total"] >= page["total"]

        # 北京时间日期筛选：未来日期应无记录
        future = client.get(
            "/api/central/admin/login-audit?start=2099-01-01",
            headers=_bearer(admin),
        ).json()["data"]
        assert future["total"] == 0


def test_admin_audit_supports_action_filter_and_offset(tmp_path: Path) -> None:
    app = create_app(app_mode="central", server_data_dir=tmp_path / "central")
    client = TestClient(app, base_url="http://127.0.0.1")
    with client:
        admin = _setup(client)
        for note in ("first", "second"):
            response = client.post(
                "/api/central/admin/invitations",
                headers=_admin_headers(admin),
                json={"note": note, "maxUses": 1},
            )
            assert response.status_code in (200, 201), response.text
        filtered = client.get(
            "/api/central/admin/audit?action=invitation&limit=1&offset=0",
            headers=_bearer(admin),
        ).json()["data"]
        assert len(filtered) == 1
        assert filtered[0]["action"] == "invitation.create"
        second = client.get(
            "/api/central/admin/audit?action=invitation&limit=1&offset=1",
            headers=_bearer(admin),
        ).json()["data"]
        assert len(second) == 1
        assert second[0]["id"] != filtered[0]["id"]
        other = client.get(
            "/api/central/admin/audit?action=settings",
            headers=_bearer(admin),
        ).json()["data"]
        assert other == []


def test_quota_month_counts_beijing_calendar_month(tmp_path: Path) -> None:
    db = CentralDB(tmp_path / "central.db")
    with db.write() as conn:
        conn.execute(
            """INSERT INTO users
               (id, username, display_name, password_hash, role, status,
                must_change_password, signup_source, created_at)
               VALUES ('u1', 'writer', '写手', 'hash', 'user', 'active', 0, 'admin', '2026-01-01T00:00:00+00:00')"""
        )
        conn.execute(
            """INSERT INTO model_channels
               (id, name, provider, base_url, model, api_key, active, price_in, price_out, updated_by, updated_at)
               VALUES ('c1', 'DeepSeek 共享通道', 'deepseek', 'https://api.example.test/v1',
                       'deepseek-chat', 'sk-test', 1, 1.0, 2.0, 'author', '2026-01-01T00:00:00+00:00')"""
        )
        conn.execute(
            """INSERT INTO model_grants
               (user_id, channel_id, status, monthly_quota, balance, approved_by, note, updated_at)
               VALUES ('u1', 'c1', 'active', 50.0, NULL, 'author', '', '2026-01-01T00:00:00+00:00')"""
        )
        for created_at, cost in (
            ("2026-11-30T15:59:59+00:00", 9.0),  # 北京时间 11-30 23:59:59，属于 11 月
            ("2026-11-30T16:00:00+00:00", 1.0),  # 北京时间 12-01 00:00:00，属于 12 月
            ("2026-12-20T10:00:00+00:00", 2.0),
        ):
            conn.execute(
                """INSERT INTO model_usage
                   (user_id, channel_id, model, prompt_tokens, completion_tokens, total_tokens,
                    cost, ok, error_code, operation, latency_ms, usage_reported, created_at)
                   VALUES ('u1', 'c1', 'deepseek-chat', 10, 10, 20, ?, 1, '', 'draft', 100, 1, ?)""",
                (cost, created_at),
            )

    service = CentralModelService(db)
    view = service.list_mine("u1", now=datetime(2026, 12, 15, tzinfo=timezone.utc))
    assert view.total_month_calls == 2
    assert view.total_month_cost == 3.0
    assert view.quota_timezone == "Asia/Shanghai"
    assert view.quota_month_start is not None
    assert view.quota_month_start.astimezone(timezone.utc).isoformat() == "2026-11-30T16:00:00+00:00"
    assert view.quota_reset_at is not None
    assert view.quota_reset_at.astimezone(timezone.utc).isoformat() == "2026-12-31T16:00:00+00:00"