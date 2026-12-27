"""Central account service HTTP integration tests (phase 1)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import create_app


def _central_client(tmp_path: Path) -> TestClient:
    app = create_app(app_mode="central", server_data_dir=tmp_path / "central")
    return TestClient(app, base_url="http://127.0.0.1")


def _setup_admin(client: TestClient) -> dict:
    response = client.post(
        "/api/central/auth/setup",
        json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_central_setup_login_logout_and_me(tmp_path: Path) -> None:
    with _central_client(tmp_path) as client:
        config = client.get("/api/central/auth/config").json()["data"]
        assert config == {"initialized": False, "registrationMode": "invite", "setupAllowed": True}

        session = _setup_admin(client)
        assert session["user"]["role"] == "admin"
        assert session["user"]["displayName"] == "石三"
        assert "shimo_session" in client.cookies

        duplicate = client.post(
            "/api/central/auth/setup",
            json={"username": "author2", "displayName": "第二", "password": "strong-pass-2"},
        )
        assert duplicate.status_code == 409

        me = client.get(
            "/api/central/auth/me",
            headers={"Authorization": f"Bearer {session['token']}"},
        )
        assert me.status_code == 200
        assert me.json()["data"]["username"] == "author"

        logout = client.post(
            "/api/central/auth/logout",
            headers={"Authorization": f"Bearer {session['token']}", "X-CSRF-Token": session["csrfToken"]},
        )
        assert logout.status_code == 200
        after = client.get(
            "/api/central/auth/me",
            headers={"Authorization": f"Bearer {session['token']}"},
        )
        assert after.status_code == 401


def test_central_admin_user_lifecycle_and_permissions(tmp_path: Path) -> None:
    with _central_client(tmp_path) as client:
        admin = _setup_admin(client)
        headers = {
            "Authorization": f"Bearer {admin['token']}",
            "X-CSRF-Token": admin["csrfToken"],
        }
        created = client.post(
            "/api/central/admin/users",
            headers=headers,
            json={
                "username": "writer",
                "displayName": "写手甲",
                "password": "initial-pass-1",
                "role": "user",
                "mustChangePassword": True,
            },
        )
        assert created.status_code == 201, created.text
        writer = created.json()["data"]
        assert writer["mustChangePassword"] is True

        # 新账号登录后修改密码
        login = client.post(
            "/api/central/auth/login",
            json={"username": "writer", "password": "initial-pass-1"},
        )
        assert login.status_code == 200
        writer_session = login.json()["data"]
        writer_auth = {"Authorization": f"Bearer {writer_session['token']}"}
        blocked = client.get("/api/central/models/mine", headers=writer_auth)
        assert blocked.status_code == 403
        assert blocked.json()["code"] == "PASSWORD_CHANGE_REQUIRED"
        assert client.get("/api/central/auth/me", headers=writer_auth).status_code == 200
        changed = client.post(
            "/api/central/auth/password",
            headers={
                "Authorization": f"Bearer {writer_session['token']}",
                "X-CSRF-Token": writer_session["csrfToken"],
            },
            json={"oldPassword": "initial-pass-1", "newPassword": "new-pass-123"},
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["data"]["mustChangePassword"] is False

        # 普通用户不能访问管理接口
        forbidden = client.get(
            "/api/central/admin/users",
            headers={"Authorization": f"Bearer {writer_session['token']}"},
        )
        assert forbidden.status_code == 403

        # 缺少 CSRF 的管理写请求被拒绝
        missing_csrf = client.post(
            "/api/central/admin/users",
            headers={"Authorization": f"Bearer {admin['token']}"},
            json={
                "username": "writer2",
                "displayName": "写手乙",
                "password": "initial-pass-2",
            },
        )
        assert missing_csrf.status_code == 401

        # 管理员不能停用或降级自己
        self_disable = client.patch(
            f"/api/central/admin/users/{admin['user']['id']}",
            headers=headers,
            json={"status": "disabled"},
        )
        assert self_disable.status_code == 422
        self_demote = client.patch(
            f"/api/central/admin/users/{admin['user']['id']}",
            headers=headers,
            json={"role": "user"},
        )
        assert self_demote.status_code == 422

        # 停用账号后已有会话失效、登录被拒
        disable = client.patch(
            f"/api/central/admin/users/{writer['id']}",
            headers=headers,
            json={"status": "disabled"},
        )
        assert disable.status_code == 200
        rejected_me = client.get(
            "/api/central/auth/me",
            headers={"Authorization": f"Bearer {writer_session['token']}"},
        )
        assert rejected_me.status_code == 401
        disabled_login = client.post(
            "/api/central/auth/login",
            json={"username": "writer", "password": "new-pass-123"},
        )
        assert disabled_login.status_code == 401
        assert disabled_login.json()["code"] == "AUTH_INVALID_CREDENTIALS"

        # 管理员重置密码：生成临时密码、强制改密并清空会话
        reset = client.post(
            f"/api/central/admin/users/{writer['id']}/reset-password",
            headers=headers,
            json={},
        )
        assert reset.status_code == 200, reset.text
        temp_password = reset.json()["data"]["temporaryPassword"]
        assert len(temp_password) == 12


def test_central_invitation_and_registration_modes(tmp_path: Path) -> None:
    with _central_client(tmp_path) as client:
        admin = _setup_admin(client)
        headers = {
            "Authorization": f"Bearer {admin['token']}",
            "X-CSRF-Token": admin["csrfToken"],
        }
        missing_code = client.post(
            "/api/central/auth/register",
            json={"username": "invited", "displayName": "受邀者", "password": "invite-pass-1"},
        )
        assert missing_code.status_code == 422

        invitation = client.post(
            "/api/central/admin/invitations",
            headers=headers,
            json={"maxUses": 1, "note": "朋友"},
        )
        assert invitation.status_code == 201, invitation.text
        code = invitation.json()["data"]["code"]

        registered = client.post(
            "/api/central/auth/register",
            json={
                "username": "invited",
                "displayName": "受邀者",
                "password": "invite-pass-1",
                "inviteCode": code.lower(),
            },
        )
        assert registered.status_code == 201, registered.text
        assert registered.json()["data"]["user"]["signupSource"] == "invite"

        reused = client.post(
            "/api/central/auth/register",
            json={
                "username": "invited2",
                "displayName": "受邀者二",
                "password": "invite-pass-2",
                "inviteCode": code,
            },
        )
        assert reused.status_code == 422

        listed = client.get("/api/central/admin/invitations", headers=headers)
        assert listed.status_code == 200
        assert listed.json()["data"][0]["status"] == "used"

        mode_headers = {"Authorization": f"Bearer {admin['token']}", "X-CSRF-Token": admin["csrfToken"]}
        opened = client.put(
            "/api/central/admin/settings/registration",
            headers=mode_headers,
            json={"registrationMode": "open"},
        )
        assert opened.status_code == 200
        open_register = client.post(
            "/api/central/auth/register",
            json={"username": "openuser", "displayName": "开放注册", "password": "open-pass-123"},
        )
        assert open_register.status_code == 201, open_register.text

        closed = client.put(
            "/api/central/admin/settings/registration",
            headers=mode_headers,
            json={"registrationMode": "closed"},
        )
        assert closed.status_code == 200
        closed_register = client.post(
            "/api/central/auth/register",
            json={"username": "closeduser", "displayName": "关闭注册", "password": "closed-pass-1"},
        )
        assert closed_register.status_code == 422


def test_naive_invitation_expiry_is_normalized_to_utc(tmp_path: Path) -> None:
    with _central_client(tmp_path) as client:
        admin = _setup_admin(client)
        response = client.post(
            "/api/central/admin/invitations",
            headers={
                "Authorization": f"Bearer {admin['token']}",
                "X-CSRF-Token": admin["csrfToken"],
            },
            json={"expiresAt": "2999-01-01T00:00:00"},
        )

        assert response.status_code == 201, response.text
        assert response.json()["data"]["expiresAt"] == "2999-01-01T00:00:00Z"


def test_central_login_rate_limit(tmp_path: Path) -> None:
    with _central_client(tmp_path) as client:
        _setup_admin(client)
        for _ in range(5):
            failed = client.post(
                "/api/central/auth/login",
                json={"username": "author", "password": "wrong-password"},
            )
            assert failed.status_code == 401
        limited = client.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
        )
        assert limited.status_code == 429
        assert limited.json()["code"] == "AUTH_RATE_LIMITED"