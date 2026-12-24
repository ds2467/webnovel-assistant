"""Standalone distribution: no public admin setup, self-registration is role=user only."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.bootstrap import create_app


def test_standalone_central_forbids_admin_setup_and_registers_normal_user(
    tmp_path: Path,
) -> None:
    app = create_app(
        app_mode="central",
        server_data_dir=tmp_path / "central",
        central_standalone=True,
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        config = client.get("/api/central/auth/config").json()["data"]
        assert config == {
            "initialized": False,
            "registrationMode": "open",
            "setupAllowed": False,
        }

        setup = client.post(
            "/api/central/auth/setup",
            json={"username": "owner", "displayName": "管理员", "password": "admin-pass-1"},
        )
        assert setup.status_code == 403
        assert setup.json()["code"] == "AUTH_SETUP_FORBIDDEN"

        registered = client.post(
            "/api/central/auth/register",
            json={"username": "reader", "displayName": "普通作者", "password": "reader-pass-1"},
        )
        assert registered.status_code == 201, registered.text
        session = registered.json()["data"]
        assert session["user"]["role"] == "user"
        assert session["user"]["signupSource"] == "open"

        # 普通用户无法访问任何管理员接口，也无法取得管理后台票据
        auth = {
            "Authorization": f"Bearer {session['token']}",
            "X-CSRF-Token": session["csrfToken"],
        }
        overview = client.get("/api/central/admin/stats/overview", headers=auth)
        assert overview.status_code == 403
        ticket = client.post("/api/central/auth/admin-ticket", headers=auth)
        assert ticket.status_code == 403

        # 注册仍只产生普通用户
        second = client.post(
            "/api/central/auth/register",
            json={"username": "reader2", "displayName": "作者二号", "password": "reader-pass-2"},
        )
        assert second.status_code == 201
        assert second.json()["data"]["user"]["role"] == "user"
        assert client.get("/api/central/auth/config").json()["data"]["initialized"] is False
