"""Local client login proxy, per-user data isolation and legacy migration tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.contracts.base import Platform
from app.models import WorkbenchError
from app.storage.repositories import ProjectRepository

STARTUP_TOKEN = "client-startup-token"
CSRF_TOKEN = "client-csrf-token"
BOOTSTRAP_HEADERS = {
    "Authorization": f"Bearer {STARTUP_TOKEN}",
    "X-CSRF-Token": CSRF_TOKEN,
}


class CentralTestClientAdapter:
    """Adapt a central TestClient to the CentralClient interface."""

    def __init__(self, central: TestClient):
        self._central = central

    def _call(
        self, method: str, path: str, payload=None, token=None, csrf=None,
        extra_headers: dict | None = None,
    ):
        headers = dict(extra_headers or {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if csrf:
            headers["X-CSRF-Token"] = csrf
        response = self._central.request(method, path, headers=headers, json=payload)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400:
            raise WorkbenchError(
                str(body.get("code") or "CENTRAL_REQUEST_FAILED"),
                str(body.get("message") or "中心服务请求失败"),
                response.status_code,
            )
        return body.get("data")

    def health(self) -> dict:
        return self._call("GET", "/api/central/health") or {}

    def config(self) -> dict:
        return self._call("GET", "/api/central/auth/config") or {}

    def setup(self, payload: dict) -> dict:
        return self._call("POST", "/api/central/auth/setup", payload) or {}

    def login(self, payload: dict) -> dict:
        return self._call("POST", "/api/central/auth/login", payload) or {}

    def register(self, payload: dict) -> dict:
        return self._call("POST", "/api/central/auth/register", payload) or {}

    def logout(self, token: str, csrf: str) -> None:
        self._call("POST", "/api/central/auth/logout", {}, token=token, csrf=csrf)

    def me(self, token: str) -> dict:
        return self._call("GET", "/api/central/auth/me", token=token) or {}

    def admin_ticket(self, token: str, csrf: str) -> dict:
        return (
            self._call(
                "POST", "/api/central/auth/admin-ticket", {}, token=token, csrf=csrf
            )
            or {}
        )

    def change_password(self, token: str, csrf: str, payload: dict) -> dict:
        return (
            self._call("POST", "/api/central/auth/password", payload, token=token, csrf=csrf)
            or {}
        )

    def report_stats(self, token: str, csrf: str, payload: dict) -> dict:
        return (
            self._call(
                "POST",
                "/api/central/client/stats",
                payload,
                token=token,
                csrf=csrf,
            )
            or {}
        )

    def model_mine(self, token: str) -> dict:
        return self._call("GET", "/api/central/models/mine", token=token) or {}

    def request_model(self, token: str, csrf: str, channel_id: str) -> dict:
        return (
            self._call(
                "POST",
                "/api/central/models/requests",
                {"channelId": channel_id},
                token=token,
                csrf=csrf,
            )
            or {}
        )

    def ai_generate(
        self, token: str, csrf: str, payload: dict, idempotency_key: str | None = None
    ) -> dict:
        extra = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        return (
            self._call(
                "POST",
                "/api/central/ai/generate",
                payload,
                token=token,
                csrf=csrf,
                extra_headers=extra,
            )
            or {}
        )


def _build_clients(tmp_path: Path, *, standalone: bool = False):
    central_app = create_app(
        app_mode="central",
        server_data_dir=tmp_path / "central",
        central_standalone=standalone,
    )
    central = TestClient(central_app, base_url="http://127.0.0.1")
    client_app = create_app(
        startup_token=STARTUP_TOKEN,
        csrf_token=CSRF_TOKEN,
        app_mode="client",
        app_data_dir=tmp_path / "client-data",
        project_registry_path=tmp_path / "projects.json",
        central_url="http://central.test",
    )
    client_app.state.client_session_service._client = CentralTestClientAdapter(central)
    client = TestClient(client_app, base_url="http://127.0.0.1")
    return central, client


def _admin_session(central: TestClient) -> dict:
    response = central.post(
        "/api/central/auth/setup",
        json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _create_central_user(central: TestClient, admin: dict, username: str) -> dict:
    response = central.post(
        "/api/central/admin/users",
        headers={
            "Authorization": f"Bearer {admin['token']}",
            "X-CSRF-Token": admin["csrfToken"],
        },
        json={
            "username": username,
            "displayName": f"{username}-display",
            "password": "initial-pass-1",
            "role": "user",
            "mustChangePassword": False,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_client_requires_login_and_proxies_account_flow(tmp_path: Path) -> None:
    central, client = _build_clients(tmp_path)
    with central, client:
        status = client.get("/api/auth/status").json()["data"]
        assert status["appMode"] == "client"
        assert status["authenticated"] is False
        assert status["initialized"] is False
        assert status["centralAvailable"] is True

        # 未登录时所有本地数据接口被守卫拦截
        blocked = client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS)
        assert blocked.status_code == 401
        assert blocked.json()["code"] == "SESSION_UNAUTHENTICATED"

        # 本地初始化管理员：代理到中心并写入本地 Cookie
        setup = client.post(
            "/api/auth/setup",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        )
        assert setup.status_code == 201, setup.text
        assert setup.json()["data"]["role"] == "admin"
        assert "shimo_local_session" in client.cookies

        status = client.get("/api/auth/status").json()["data"]
        assert status["authenticated"] is True
        assert status["user"]["username"] == "author"
        assert status["initialized"] is True

        projects = client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS)
        assert projects.status_code == 200
        assert projects.json()["data"] == []

        # 管理员通过中心后台开号后，本地可登录、可改密
        admin_session = central.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
        ).json()["data"]
        _create_central_user(central, admin_session, "writer1")

        logout = client.post("/api/auth/logout", headers=BOOTSTRAP_HEADERS)
        assert logout.status_code == 200
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 401

        login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer1", "password": "initial-pass-1"},
        )
        assert login.status_code == 200, login.text
        assert login.json()["data"]["role"] == "user"
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 200

        changed = client.post(
            "/api/auth/password",
            headers=BOOTSTRAP_HEADERS,
            json={"oldPassword": "initial-pass-1", "newPassword": "new-pass-123"},
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["data"]["mustChangePassword"] is False

        # 退出后旧密码失效，新密码可登录
        client.post("/api/auth/logout", headers=BOOTSTRAP_HEADERS)
        old_login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer1", "password": "initial-pass-1"},
        )
        assert old_login.status_code == 401
        new_login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer1", "password": "new-pass-123"},
        )
        assert new_login.status_code == 200


def test_client_migrates_legacy_admin_data_and_isolates_users(tmp_path: Path) -> None:
    base_dir = tmp_path / "client-data"
    legacy_root = tmp_path / "legacy-book"
    ProjectRepository().create_or_load(legacy_root, "旧作品", Platform.TOMATO)
    # 旧版登记格式只有 roots，没有 ownerId
    (tmp_path / "projects.json").write_text(
        '{"roots": ["' + str(legacy_root).replace("\\", "\\\\") + '"]}',
        encoding="utf-8",
    )
    base_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "preferences.json").write_text(
        '{"schemaVersion": 1, "navCollapsed": true}', encoding="utf-8"
    )
    (base_dir / "shelf.json").write_text('{"schemaVersion": 1}', encoding="utf-8")

    central, client = _build_clients(tmp_path)
    with central, client:
        setup = client.post(
            "/api/auth/setup",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        )
        assert setup.status_code == 201, setup.text
        admin_id = setup.json()["data"]["id"]

        # 旧数据已移入管理员目录，旧作品已归属管理员
        assert not (base_dir / "preferences.json").exists()
        assert (base_dir / "users" / admin_id / "preferences.json").is_file()
        assert (base_dir / "users" / admin_id / "shelf.json").is_file()
        profile = (base_dir / "client_profile.json").read_text("utf-8")
        assert admin_id in profile

        admin_projects = client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS)
        assert admin_projects.status_code == 200
        names = [item["name"] for item in admin_projects.json()["data"]]
        assert names == ["旧作品"]

        admin_prefs = client.get("/api/v1/preferences", headers=BOOTSTRAP_HEADERS).json()["data"]
        assert admin_prefs["navCollapsed"] is True

        # 管理员在中心后台开号，普通用户在本机登录后看不到管理员作品与偏好
        admin_session = central.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
        ).json()["data"]
        _create_central_user(central, admin_session, "writer2")

        client.post("/api/auth/logout", headers=BOOTSTRAP_HEADERS)
        login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer2", "password": "initial-pass-1"},
        )
        assert login.status_code == 200, login.text
        writer_id = login.json()["data"]["id"]

        writer_projects = client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS)
        assert writer_projects.status_code == 200
        assert writer_projects.json()["data"] == []

        # 普通用户不能把管理员的旧目录登记为自己的作品
        hijack = client.post(
            "/api/v1/projects",
            headers=BOOTSTRAP_HEADERS,
            json={"root": str(legacy_root), "name": "抢占", "platform": "番茄"},
        )
        assert hijack.status_code == 403

        # 普通用户自己的作品与偏好写入自己的目录，管理员数据不受影响
        writer_root = tmp_path / "writer-book"
        created = client.post(
            "/api/v1/projects",
            headers=BOOTSTRAP_HEADERS,
            json={"root": str(writer_root), "name": "新作", "platform": "番茄"},
        )
        assert created.status_code == 201, created.text
        saved = client.put(
            "/api/v1/preferences",
            headers=BOOTSTRAP_HEADERS,
            json={"navCollapsed": False},
        )
        assert saved.status_code == 200, saved.text
        assert (base_dir / "users" / writer_id / "preferences.json").is_file()
        writer_prefs = client.get("/api/v1/preferences", headers=BOOTSTRAP_HEADERS).json()["data"]
        assert writer_prefs["navCollapsed"] is False
        # 管理员偏好仍为迁移时的 true
        admin_again = client.post(
            "/api/auth/logout", headers=BOOTSTRAP_HEADERS
        )
        assert admin_again.status_code == 200
        relogin = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "password": "strong-pass-1"},
        )
        assert relogin.status_code == 200
        admin_prefs_after = client.get(
            "/api/v1/preferences", headers=BOOTSTRAP_HEADERS
        ).json()["data"]
        assert admin_prefs_after["navCollapsed"] is True


def test_client_invite_registration_and_must_change_password(tmp_path: Path) -> None:
    central, client = _build_clients(tmp_path)
    with central, client:
        central_admin = _admin_session(central)
        invite = central.post(
            "/api/central/admin/invitations",
            headers={
                "Authorization": f"Bearer {central_admin['token']}",
                "X-CSRF-Token": central_admin["csrfToken"],
            },
            json={"maxUses": 1, "note": "本地注册"},
        )
        assert invite.status_code == 201, invite.text
        code = invite.json()["data"]["code"]

        register = client.post(
            "/api/auth/register",
            headers=BOOTSTRAP_HEADERS,
            json={
                "username": "invited1",
                "displayName": "受邀作者",
                "password": "invite-pass-1",
                "inviteCode": code,
            },
        )
        assert register.status_code == 201, register.text
        assert register.json()["data"]["signupSource"] == "invite"
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 200

        # 管理员创建强制改密账号，本地登录后可改密
        admin_session = central.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
        ).json()["data"]
        created = central.post(
            "/api/central/admin/users",
            headers={
                "Authorization": f"Bearer {admin_session['token']}",
                "X-CSRF-Token": admin_session["csrfToken"],
            },
            json={
                "username": "forced1",
                "displayName": "强制改密",
                "password": "initial-pass-1",
                "role": "user",
                "mustChangePassword": True,
            },
        )
        assert created.status_code == 201, created.text

        client.post("/api/auth/logout", headers=BOOTSTRAP_HEADERS)
        login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "forced1", "password": "initial-pass-1"},
        )
        assert login.status_code == 200, login.text
        assert login.json()["data"]["mustChangePassword"] is True
        wrong = client.post(
            "/api/auth/password",
            headers=BOOTSTRAP_HEADERS,
            json={"oldPassword": "wrong-pass-1", "newPassword": "forced-pass-2"},
        )
        assert wrong.status_code == 422
        changed = client.post(
            "/api/auth/password",
            headers=BOOTSTRAP_HEADERS,
            json={"oldPassword": "initial-pass-1", "newPassword": "forced-pass-2"},
        )
        assert changed.status_code == 200
        assert changed.json()["data"]["mustChangePassword"] is False


def test_client_version_compatibility_blocks_old_client(tmp_path: Path, monkeypatch) -> None:
    central, client = _build_clients(tmp_path)
    with central, client:
        _admin_session(central)
        status = client.get("/api/auth/status").json()["data"]
        assert status["clientSupported"] is True
        assert status["clientVersion"]
        assert status["minClientVersion"] == "2.0.0"
        assert status["upgradeMessage"] == ""

        monkeypatch.setenv("SHIMO_MIN_CLIENT_VERSION", "9.0.0")
        blocked_status = client.get("/api/auth/status").json()["data"]
        assert blocked_status["centralAvailable"] is True
        assert blocked_status["clientSupported"] is False
        assert blocked_status["minClientVersion"] == "9.0.0"
        assert "9.0.0" in blocked_status["upgradeMessage"]

        login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "password": "strong-pass-1"},
        )
        assert login.status_code == 426
        assert login.json()["code"] == "CLIENT_VERSION_TOO_OLD"

        register = client.post(
            "/api/auth/register",
            headers=BOOTSTRAP_HEADERS,
            json={
                "username": "newbie",
                "displayName": "新人",
                "password": "initial-pass-1",
            },
        )
        assert register.status_code == 426


def test_client_reports_central_unavailable(tmp_path: Path) -> None:
    for index, central_url in enumerate(["http://127.0.0.1:9", "127.0.0.1:9"]):
        app = create_app(
            startup_token=STARTUP_TOKEN,
            csrf_token=CSRF_TOKEN,
            app_mode="client",
            app_data_dir=tmp_path / f"client-data-{index}",
            central_url=central_url,
        )
        with TestClient(app, base_url="http://127.0.0.1") as client:
            status = client.get("/api/auth/status").json()["data"]
            assert status["appMode"] == "client"
            assert status["centralAvailable"] is False
            login = client.post(
                "/api/auth/login",
                headers=BOOTSTRAP_HEADERS,
                json={"username": "author", "password": "strong-pass-1"},
            )
            assert login.status_code == 503
            assert login.json()["code"] == "CENTRAL_UNAVAILABLE"


def test_per_user_store_fails_closed_without_login_context(tmp_path: Path) -> None:
    from app.storage.local_library import LocalLibraryStore

    store = LocalLibraryStore(tmp_path / "app-data", per_user=True)
    try:
        store.root
    except Exception as exc:  # noqa: BLE001 - assert the fail-closed error type
        assert getattr(exc, "status_code", None) == 401
    else:
        raise AssertionError("per-user store must not fall back to the shared root")


def test_personal_mode_remains_login_free(tmp_path: Path) -> None:
    app = create_app(
        startup_token=STARTUP_TOKEN,
        csrf_token=CSRF_TOKEN,
        app_mode="personal",
        app_data_dir=tmp_path / "personal-data",
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        status = client.get("/api/auth/status")
        assert status.status_code == 200
        data = status.json()["data"]
        assert data["appMode"] == "personal"
        assert data["authenticated"] is True
        me = client.get("/api/auth/me", headers=BOOTSTRAP_HEADERS)
        assert me.status_code == 200
        assert me.json()["data"] is None
        projects = client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS)
        assert projects.status_code == 200


def test_client_standalone_fresh_install_only_registers_normal_user(tmp_path: Path) -> None:
    central, client = _build_clients(tmp_path, standalone=True)
    with central, client:
        status = client.get("/api/auth/status").json()["data"]
        assert status["initialized"] is False
        assert status["registrationMode"] == "open"
        assert status["setupAllowed"] is False

        blocked = client.post(
            "/api/auth/setup",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "owner", "displayName": "管理员", "password": "admin-pass-1"},
        )
        assert blocked.status_code == 403
        assert blocked.json()["code"] == "AUTH_SETUP_FORBIDDEN"

        registered = client.post(
            "/api/auth/register",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "reader", "displayName": "普通作者", "password": "reader-pass-1"},
        )
        assert registered.status_code == 201, registered.text
        assert registered.json()["data"]["role"] == "user"
        assert registered.json()["data"]["signupSource"] == "open"

        status = client.get("/api/auth/status").json()["data"]
        assert status["authenticated"] is True
        assert status["user"]["role"] == "user"
        assert status["setupAllowed"] is False

        # 普通用户不能进入管理后台或获取后台票据
        ticket = client.post("/api/auth/admin-ticket", headers=BOOTSTRAP_HEADERS)
        assert ticket.status_code == 403
