"""Phase 2 tests: admin overview/audit, client stats reporting and immediate disable."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.models import WorkbenchError
from tests.integration.test_client_auth import (
    BOOTSTRAP_HEADERS,
    CentralTestClientAdapter,
    _create_central_user,
)

STARTUP_TOKEN = "client-startup-token"
CSRF_TOKEN = "client-csrf-token"


class ToggleCentralAdapter:
    """Wrap the central adapter so tests can simulate central being offline."""

    def __init__(self, inner: CentralTestClientAdapter):
        self._inner = inner
        self.offline = False
        self.reported_payloads: list[dict] = []
        self.events: list[str] = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def _check(self):
        if self.offline:
            raise WorkbenchError("CENTRAL_UNAVAILABLE", "中心服务暂时不可用", 503)

    def me(self, token: str) -> dict:
        self._check()
        return self._inner.me(token)

    def report_stats(self, token: str, csrf: str, payload: dict) -> dict:
        self._check()
        self.reported_payloads.append(dict(payload))
        self.events.append("stats")
        return self._inner.report_stats(token, csrf, payload)

    def login(self, payload: dict) -> dict:
        self._check()
        return self._inner.login(payload)

    def register(self, payload: dict) -> dict:
        self._check()
        return self._inner.register(payload)

    def logout(self, token: str, csrf: str) -> None:
        self._check()
        self.events.append("logout")
        return self._inner.logout(token, csrf)

    def config(self) -> dict:
        self._check()
        return self._inner.config()


def _admin_headers(session: dict) -> dict:
    return {
        "Authorization": f"Bearer {session['token']}",
        "X-CSRF-Token": session["csrfToken"],
    }


def _wait_until(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def _admin_session(central: TestClient) -> dict:
    response = central.post(
        "/api/central/auth/setup",
        json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _build_clients(tmp_path: Path):
    central_app = create_app(app_mode="central", server_data_dir=tmp_path / "central")
    central = TestClient(central_app, base_url="http://127.0.0.1")
    client_app = create_app(
        startup_token=STARTUP_TOKEN,
        csrf_token=CSRF_TOKEN,
        app_mode="client",
        app_data_dir=tmp_path / "client-data",
        project_registry_path=tmp_path / "projects.json",
        central_url="http://central.test",
    )
    adapter = ToggleCentralAdapter(CentralTestClientAdapter(central))
    client_app.state.client_session_service._client = adapter
    client = TestClient(client_app, base_url="http://127.0.0.1")
    return central, client, client_app, adapter


def test_central_serves_admin_page(tmp_path: Path) -> None:
    central_app = create_app(app_mode="central", server_data_dir=tmp_path / "central")
    with TestClient(central_app, base_url="http://127.0.0.1") as central:
        page = central.get("/admin")
        assert page.status_code == 200
        assert "管理后台" in page.text
        assert central.get("/admin.html").status_code == 200


def test_admin_overview_users_stats_audit_and_permissions(tmp_path: Path) -> None:
    central_app = create_app(app_mode="central", server_data_dir=tmp_path / "central")
    central = TestClient(central_app, base_url="http://127.0.0.1")
    with central:
        admin = _admin_session(central)
        admin_headers = _admin_headers(admin)
        writer = _create_central_user(central, admin, "writer1")
        writer_id = writer["id"]

        login = central.post(
            "/api/central/auth/login",
            json={"username": "writer1", "password": "initial-pass-1"},
        )
        assert login.status_code == 200, login.text
        writer_session = login.json()["data"]
        writer_headers = _admin_headers(writer_session)

        # 客户端上报统计：服务端只存数字并记录上报时间，不含任何正文
        report = central.post(
            "/api/central/client/stats",
            headers=writer_headers,
            json={
                "workCount": 2,
                "chapterCount": 10,
                "totalWords": 24000,
                "todayWords": 1800,
                "clientVersion": "2.0.0",
            },
        )
        assert report.status_code == 200, report.text
        stats = report.json()["data"]
        assert stats["userId"] == writer_id
        assert stats["workCount"] == 2
        assert stats["totalWords"] == 24000
        assert stats["reportedAt"]

        # 管理员列表返回 user + stats
        users_resp = central.get("/api/central/admin/users", headers=admin_headers)
        assert users_resp.status_code == 200, users_resp.text
        users = users_resp.json()["data"]
        by_username = {item["user"]["username"]: item for item in users}
        assert by_username["writer1"]["stats"]["chapterCount"] == 10
        assert by_username["author"]["stats"] is None

        # 概览：汇总数字、上报账号数、离线账号、最近上报时间
        overview_resp = central.get("/api/central/admin/stats/overview", headers=admin_headers)
        assert overview_resp.status_code == 200, overview_resp.text
        overview = overview_resp.json()["data"]
        assert overview["accountTotal"] == 2
        assert overview["accountActive"] == 2
        assert overview["workTotal"] == 2
        assert overview["chapterTotal"] == 10
        assert overview["wordTotal"] == 24000
        assert overview["todayWordTotal"] == 1800
        assert overview["reportedAccountCount"] == 1
        assert overview["staleAccountCount"] == 1
        assert overview["lastReportedAt"] is not None
        assert overview["serverTime"] is not None

        # 管理员操作写入审计；注册设置变更落库
        settings_resp = central.put(
            "/api/central/admin/settings/registration",
            headers=admin_headers,
            json={"registrationMode": "invite"},
        )
        assert settings_resp.status_code == 200, settings_resp.text
        assert settings_resp.json()["data"]["registrationMode"] == "invite"

        invitation = central.post(
            "/api/central/admin/invitations",
            headers=admin_headers,
            json={"note": "审计测试", "maxUses": 1},
        )
        assert invitation.status_code == 201, invitation.text
        invitation_id = invitation.json()["data"]["id"]
        code = invitation.json()["data"]["code"]
        revoked = central.post(
            f"/api/central/admin/invitations/{invitation_id}/revoke",
            headers=admin_headers,
        )
        assert revoked.status_code == 200, revoked.text
        # 撤销后的邀请码不可再用于注册
        rejected_register = central.post(
            "/api/central/auth/register",
            json={
                "username": "latecomer",
                "displayName": "后来者",
                "password": "invite-pass-1",
                "inviteCode": code,
            },
        )
        assert rejected_register.status_code == 422
        assert "邀请码无效" in rejected_register.json()["message"]

        audit_resp = central.get("/api/central/admin/audit?limit=50", headers=admin_headers)
        assert audit_resp.status_code == 200, audit_resp.text
        audit = audit_resp.json()["data"]
        actions = [item["action"] for item in audit]
        assert "user.create" in actions
        assert "settings.registration" in actions
        assert "invitation.create" in actions
        assert "invitation.revoke" in actions
        assert all(item["actorUsername"] in ("author", "") for item in audit)

        # 权限与越权：未登录 401、普通用户 403、写操作缺 CSRF 401
        central.cookies.clear()
        assert central.get("/api/central/admin/users").status_code == 401
        assert central.get(
            "/api/central/admin/stats/overview", headers=writer_headers
        ).status_code == 403
        assert central.get("/api/central/admin/audit", headers=writer_headers).status_code == 403
        assert central.post(
            "/api/central/client/stats",
            headers={"Authorization": f"Bearer {writer_session['token']}"},
            json={"workCount": 1},
        ).status_code == 401
        assert central.post(
            "/api/central/admin/users",
            headers={"Authorization": f"Bearer {admin['token']}"},
            json={
                "username": "nocsrf",
                "displayName": "缺 CSRF",
                "password": "initial-pass-1",
            },
        ).status_code == 401

        # 停用账号后，中心登录与已发会话立即失效
        disabled = central.patch(
            f"/api/central/admin/users/{writer_id}",
            headers=admin_headers,
            json={"status": "disabled"},
        )
        assert disabled.status_code == 200, disabled.text
        assert central.get("/api/central/auth/me", headers=writer_headers).status_code == 401
        relogin = central.post(
            "/api/central/auth/login",
            json={"username": "writer1", "password": "initial-pass-1"},
        )
        assert relogin.status_code == 401
        assert relogin.json()["code"] == "AUTH_INVALID_CREDENTIALS"


def test_client_stats_report_queue_and_flush(tmp_path: Path) -> None:
    central, client, client_app, adapter = _build_clients(tmp_path)
    with central, client:
        setup = client.post(
            "/api/auth/setup",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        )
        assert setup.status_code == 201, setup.text
        admin_id = setup.json()["data"]["id"]

        # 管理员登录后立即上报一次（新建作品前为 0）
        central_admin = central.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
        ).json()["data"]
        overview = central.get(
            "/api/central/admin/stats/overview", headers=_admin_headers(central_admin)
        ).json()["data"]
        assert overview["reportedAccountCount"] == 1
        assert overview["workTotal"] == 0

        # 本地保存写入成功后，后台防抖上报最新统计数字
        created = client.post(
            "/api/v1/projects",
            headers=BOOTSTRAP_HEADERS,
            json={"root": str(tmp_path / "book-1"), "name": "新书", "platform": "番茄"},
        )
        assert created.status_code == 201, created.text
        users_url = "/api/central/admin/users"
        stats_service = client_app.state.client_stats_service

        def reported_one_work() -> bool:
            users = central.get(users_url, headers=_admin_headers(central_admin)).json()["data"]
            item = next(entry for entry in users if entry["user"]["id"] == admin_id)
            return bool(item["stats"] and item["stats"]["workCount"] == 1)

        assert _wait_until(reported_one_work), "保存作品后应自动上报最新统计"

        # 中心不可用时应保留待补报队列；网络恢复后补报成功并清空队列
        adapter.offline = True
        record = client_app.state.client_session_service.active_records()[0]
        assert stats_service.report_now(record) is False
        assert stats_service.pending_count() == 1
        queued = stats_service.pending_for(admin_id)
        assert queued is not None
        assert queued["workCount"] == 1
        assert stats_service.queue_path.is_file()

        # 离线期间本地写作仍可继续（会话校验失败放行离线模式）
        offline_ok = client.put(
            "/api/v1/preferences",
            headers=BOOTSTRAP_HEADERS,
            json={"navCollapsed": True},
        )
        assert offline_ok.status_code == 200, offline_ok.text

        adapter.offline = False
        adapter.reported_payloads.clear()
        assert stats_service.report_now(record) is True
        assert adapter.reported_payloads[0] == queued
        assert len(adapter.reported_payloads) >= 2
        assert stats_service.pending_count() == 0
        assert stats_service.pending_for(admin_id) is None

        updated = central.get(
            "/api/central/admin/stats/overview", headers=_admin_headers(central_admin)
        ).json()["data"]
        assert updated["workTotal"] == 1
        assert updated["lastReportedAt"] is not None

        adapter.events.clear()
        logged_out = client.post("/api/auth/logout", headers=BOOTSTRAP_HEADERS)
        assert logged_out.status_code == 200, logged_out.text
        assert "stats" in adapter.events and "logout" in adapter.events
        assert adapter.events.index("stats") < adapter.events.index("logout")
        assert stats_service.pending_count() == 0


def test_disabled_account_invalidates_local_session_and_offline_fallback(tmp_path: Path) -> None:
    central, client, client_app, adapter = _build_clients(tmp_path)
    with central, client:
        admin = _admin_session(central)
        writer = _create_central_user(central, admin, "writer1")
        writer_id = writer["id"]

        login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer1", "password": "initial-pass-1"},
        )
        assert login.status_code == 200, login.text
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 200

        # 中心暂时不可达时放行已登录的本地会话，保证离线可继续使用
        adapter.offline = True
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 200
        adapter.offline = False
        # 模拟中心恢复可达：清除离线冷却，使停用判定立即可见
        client_app.state.client_session_service.reset_remote_check_cooldown()

        # 管理员在后台停用账号
        disabled = central.patch(
            f"/api/central/admin/users/{writer_id}",
            headers=_admin_headers(admin),
            json={"status": "disabled"},
        )
        assert disabled.status_code == 200, disabled.text

        # 下一次本地请求立即被中间件拦截并清除本地会话
        blocked = client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS)
        assert blocked.status_code == 401
        assert blocked.json()["code"] == "SESSION_UNAUTHENTICATED"
        assert client_app.state.client_session_service.active_records() == []

        # 即使重新启用，旧本地会话也不会自动恢复，必须重新登录
        reenabled = central.patch(
            f"/api/central/admin/users/{writer_id}",
            headers=_admin_headers(admin),
            json={"status": "active"},
        )
        assert reenabled.status_code == 200
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 401

        relogin = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer1", "password": "initial-pass-1"},
        )
        assert relogin.status_code == 200, relogin.text
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 200

        # 停用状态下本地客户端登录返回 403
        central.patch(
            f"/api/central/admin/users/{writer_id}",
            headers=_admin_headers(admin),
            json={"status": "disabled"},
        )
        client.post("/api/auth/logout", headers=BOOTSTRAP_HEADERS)
        disabled_login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer1", "password": "initial-pass-1"},
        )
        assert disabled_login.status_code == 401
        assert disabled_login.json()["code"] == "AUTH_INVALID_CREDENTIALS"