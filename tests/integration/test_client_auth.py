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

    # --- B4: online skill marketplace ------------------------------------

    def market_list(
        self, query: str = "", tag: str = "", sort: str = "hot", token: str | None = None
    ) -> dict:
        from urllib.parse import urlencode

        params = urlencode({"query": query, "tag": tag, "sort": sort})
        return self._call("GET", f"/api/central/market/packs?{params}", token=token) or {}

    def market_detail(self, pack_id: str, token: str | None = None) -> dict:
        return self._call("GET", f"/api/central/market/packs/{pack_id}", token=token) or {}

    def market_publish(self, token: str, csrf: str, package: dict) -> dict:
        return (
            self._call(
                "POST", "/api/central/market/packs", {"package": package},
                token=token, csrf=csrf,
            )
            or {}
        )

    def market_download(self, token: str, csrf: str, pack_id: str) -> dict:
        return (
            self._call(
                "POST", f"/api/central/market/packs/{pack_id}/downloads", {},
                token=token, csrf=csrf,
            )
            or {}
        )

    def market_rate(self, token: str, csrf: str, pack_id: str, payload: dict) -> dict:
        return (
            self._call(
                "POST", f"/api/central/market/packs/{pack_id}/ratings", payload,
                token=token, csrf=csrf,
            )
            or {}
        )

    def market_unpublish(self, token: str, csrf: str, pack_id: str) -> dict:
        return (
            self._call(
                "DELETE", f"/api/central/market/packs/{pack_id}", {},
                token=token, csrf=csrf,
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

    def ai_generate_stream(
        self,
        token: str,
        csrf: str,
        payload: dict,
        on_delta,
        timeout: float = 180.0,
        idempotency_key: str | None = None,
    ) -> dict:
        """Exercise the SSE gateway route through the in-process TestClient."""

        import json as _json

        extra = {
            "Authorization": f"Bearer {token}",
            "X-CSRF-Token": csrf,
            "Accept": "text/event-stream",
            "Idempotency-Key": (idempotency_key or "").strip() or "test-stream-key",
        }
        response = self._central.post(
            "/api/central/ai/generate/stream", headers=extra, json=payload
        )
        if response.status_code >= 400:
            try:
                body = response.json()
            except ValueError:
                body = {}
            raise WorkbenchError(
                str(body.get("code") or "CENTRAL_REQUEST_FAILED"),
                str(body.get("message") or "中心服务请求失败"),
                response.status_code,
            )
        event = ""
        result = None
        for line in response.text.splitlines():
            if not line:
                event = ""
                continue
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                event = line[6:].strip()
                continue
            if not line.startswith("data:"):
                continue
            frame = _json.loads(line[5:].strip())
            if event == "delta" and isinstance(frame.get("text"), str):
                on_delta(frame["text"])
            elif event == "done":
                result = frame.get("result")
            elif event == "error":
                raise WorkbenchError(
                    str(frame.get("code") or "CENTRAL_REQUEST_FAILED"),
                    str(frame.get("message") or "中心服务请求失败"),
                    int(frame.get("status") or 502),
                )
        if not isinstance(result, dict):
            raise WorkbenchError(
                "CENTRAL_INVALID_RESPONSE", "中心服务返回了无法识别的响应", 502
            )
        return result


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


AUTO_LOGIN_COOKIE = "shimo_auto_login"


def _replace_auto_login_cookie(client: TestClient, value: str) -> None:
    target = next(
        (cookie for cookie in client.cookies.jar if cookie.name == AUTO_LOGIN_COOKIE),
        None,
    )
    client.cookies.set(
        AUTO_LOGIN_COOKIE,
        value,
        domain=target.domain if target else "127.0.0.1",
        path=target.path if target else "/",
    )


def test_auto_login_cookie_reuses_same_account_and_switches_account(tmp_path: Path) -> None:
    central, client = _build_clients(tmp_path)
    with central, client:
        setup = client.post(
            "/api/auth/setup",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        )
        assert setup.status_code == 201, setup.text
        assert AUTO_LOGIN_COOKIE in client.cookies
        admin_session = central.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
        ).json()["data"]
        _create_central_user(central, admin_session, "writer1")

        login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer1", "password": "initial-pass-1"},
        )
        assert login.status_code == 200, login.text
        set_cookie = " ".join(login.headers.get_list("set-cookie"))
        assert AUTO_LOGIN_COOKIE in set_cookie
        assert "HttpOnly" in set_cookie
        assert "initial-pass-1" not in set_cookie

        # 模拟重启：本机会话清空，WebView 仍保留自动登录 cookie。
        client.app.state.client_session_service.clear_local_sessions()
        status = client.get("/api/auth/status").json()["data"]
        assert status["authenticated"] is False
        assert status["autoLoginAvailable"] is True

        resumed = client.post("/api/auth/auto-login", headers=BOOTSTRAP_HEADERS)
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["data"]["username"] == "writer1"
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 200
        status = client.get("/api/auth/status").json()["data"]
        assert status["authenticated"] is True
        assert status["user"]["username"] == "writer1"

        # 手动切换账号后 cookie 覆盖为新账号，只保留最近一次成功登录的账号。
        switch = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "password": "strong-pass-1"},
        )
        assert switch.status_code == 200, switch.text
        client.app.state.client_session_service.clear_local_sessions()
        resumed = client.post("/api/auth/auto-login", headers=BOOTSTRAP_HEADERS)
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["data"]["username"] == "author"


def test_auto_login_cookie_cleared_on_logout_password_change_and_failure(
    tmp_path: Path,
) -> None:
    central, client = _build_clients(tmp_path)
    with central, client:
        setup = client.post(
            "/api/auth/setup",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        )
        assert setup.status_code == 201, setup.text
        admin_session = central.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
        ).json()["data"]
        _create_central_user(central, admin_session, "writer1")

        login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer1", "password": "initial-pass-1"},
        )
        assert login.status_code == 200, login.text
        old_cookie = client.cookies.get(AUTO_LOGIN_COOKIE)
        assert old_cookie

        # 修改密码同步更新 cookie；旧 cookie（旧密码）失效时被清除。
        changed = client.post(
            "/api/auth/password",
            headers=BOOTSTRAP_HEADERS,
            json={"oldPassword": "initial-pass-1", "newPassword": "new-pass-123"},
        )
        assert changed.status_code == 200, changed.text
        new_cookie = client.cookies.get(AUTO_LOGIN_COOKIE)
        assert new_cookie and new_cookie != old_cookie

        client.app.state.client_session_service.clear_local_sessions()
        _replace_auto_login_cookie(client, old_cookie)
        failed = client.post("/api/auth/auto-login", headers=BOOTSTRAP_HEADERS)
        assert failed.status_code == 401
        assert failed.json()["code"] == "AUTO_LOGIN_UNAVAILABLE"
        assert AUTO_LOGIN_COOKIE not in client.cookies
        assert client.get("/api/auth/status").json()["data"]["autoLoginAvailable"] is False

        # 更新后的新 cookie 可正常自动登录。
        _replace_auto_login_cookie(client, new_cookie)
        resumed = client.post("/api/auth/auto-login", headers=BOOTSTRAP_HEADERS)
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["data"]["username"] == "writer1"

        # 损坏的 cookie 视为失效并清除。
        _replace_auto_login_cookie(client, "broken-cookie")
        broken = client.post("/api/auth/auto-login", headers=BOOTSTRAP_HEADERS)
        assert broken.status_code == 401
        assert broken.json()["code"] == "AUTO_LOGIN_UNAVAILABLE"
        assert AUTO_LOGIN_COOKIE not in client.cookies

        # 退出登录删除 cookie，之后不再自动登录。
        login_again = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer1", "password": "new-pass-123"},
        )
        assert login_again.status_code == 200, login_again.text
        assert AUTO_LOGIN_COOKIE in client.cookies
        logout = client.post("/api/auth/logout", headers=BOOTSTRAP_HEADERS)
        assert logout.status_code == 200, logout.text
        assert AUTO_LOGIN_COOKIE not in client.cookies
        status = client.get("/api/auth/status").json()["data"]
        assert status["autoLoginAvailable"] is False
        denied = client.post("/api/auth/auto-login", headers=BOOTSTRAP_HEADERS)
        assert denied.status_code == 401
        assert denied.json()["code"] == "AUTO_LOGIN_UNAVAILABLE"


def test_auto_login_cookie_lifetime_and_attributes_follow_env(
    tmp_path: Path, monkeypatch
) -> None:
    """自动登录 cookie 的有效期与权限属性来自配置，而非写死。"""

    monkeypatch.setenv("SHIMO_AUTO_LOGIN_DAYS", "7")
    monkeypatch.setenv("SHIMO_AUTO_LOGIN_SAMESITE", "lax")
    monkeypatch.setenv("SHIMO_AUTO_LOGIN_SECURE", "always")

    central, client = _build_clients(tmp_path)
    with central, client:
        setup = client.post(
            "/api/auth/setup",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        )
        assert setup.status_code == 201, setup.text
        line = next(
            value for value in setup.headers.get_list("set-cookie")
            if value.startswith(f"{AUTO_LOGIN_COOKIE}=")
        )
        lowered = line.lower()
        assert "max-age=604800" in lowered
        assert "httponly" in lowered
        assert "samesite=lax" in lowered
        assert "secure" in lowered
        assert "path=/" in lowered
