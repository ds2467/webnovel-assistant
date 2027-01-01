"""Regression tests for P0/P1 client-mode hardening."""

from __future__ import annotations

import json
import urllib.error
from pathlib import Path

from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.llm_credentials import CredentialStore
from app.llm_gateway import LLMRequest
from app.models import WorkbenchError
from app.use_cases.central_gateway import CentralGatewayClient
from app.use_cases.client_auth import ClientSessionService
from app.user_context import reset_current_user_id, set_current_user_id
from tests.integration.test_client_auth import BOOTSTRAP_HEADERS, _build_clients


class OfflineAdapter:
    """Simulate an unreachable central server and record probe timeouts."""

    def __init__(self, inner=None, status_code: int = 503, code: str = "CENTRAL_UNAVAILABLE"):
        self._inner = inner
        self.status_code = status_code
        self.code = code
        self.me_calls: list[float | None] = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def me(self, token: str, timeout: float | None = None) -> dict:
        self.me_calls.append(timeout)
        raise WorkbenchError("中心服务不可用", self.code, self.status_code)


def _local_session_dict(user_id: str = "u-test", username: str = "author") -> dict:
    return {
        "user": {
            "id": user_id,
            "username": username,
            "displayName": "石三",
            "role": "user",
            "status": "active",
            "mustChangePassword": False,
            "signupSource": "admin",
            "createdAt": "2026-12-24T00:00:00+00:00",
        },
        "token": "central-token",
        "csrfToken": "central-csrf",
        "expiresAt": "2099-01-01T00:00:00+00:00",
    }


# --- P1-1: offline short timeout, cooldown and middleware scope -----------


def test_resolve_checked_uses_short_timeout_and_cooldown(tmp_path: Path) -> None:
    service = ClientSessionService(tmp_path, "http://127.0.0.1:9")
    stub = OfflineAdapter()
    service._client = stub
    token, record = service._create_local_session(_local_session_dict())

    for _ in range(5):
        assert service.resolve_checked(token) == record
    assert len(stub.me_calls) == 1

    service.reset_remote_check_cooldown()
    assert service.resolve_checked(token) == record
    assert len(stub.me_calls) == 2

    # 401/403 invalidates the local session immediately, bypassing cooldown.
    stub.status_code = 401
    stub.code = "SESSION_UNAUTHENTICATED"
    service.reset_remote_check_cooldown()
    assert service.resolve_checked(token) is None
    assert service.resolve(token) is None


def test_client_middleware_skips_remote_check_for_static_and_status(tmp_path: Path) -> None:
    central, client = _build_clients(tmp_path)
    stub = OfflineAdapter(client.app.state.client_session_service._client)
    client.app.state.client_session_service._client = stub
    central_app = central.app
    with central, client:
        admin = central.post(
            "/api/central/auth/setup",
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        ).json()["data"]
        assert central_app.state.central_auth_service is not None
        assert admin["user"]["role"] == "admin"
        login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "password": "strong-pass-1"},
        )
        assert login.status_code == 200, login.text
        stub.me_calls.clear()

        assert client.get("/workbench.html").status_code == 200
        assert client.get("/api/auth/status").status_code == 200
        assert stub.me_calls == []

        # Business /api/v1 calls probe central at most once while cooling down.
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 200
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 200
        assert len(stub.me_calls) == 1


def test_central_client_probe_timeouts_are_short(monkeypatch) -> None:
    seen: list[float] = []

    class _FakeOpener:
        def open(self, request, timeout=None):
            seen.append(float(timeout or 0))
            raise urllib.error.URLError("unreachable")

    # Probes go through the shared no-redirect opener, so that is the seam to stub.
    monkeypatch.setattr("app.central_client._OPENER", _FakeOpener())
    from app.central_client import CentralClient

    central = CentralClient("http://127.0.0.1:9")
    for call in (central.health, central.config, lambda: central.me("tok")):
        try:
            call()
        except WorkbenchError as exc:
            assert exc.code == "CENTRAL_UNAVAILABLE"
    assert len(seen) == 3
    assert all(0 < value <= 2.0 for value in seen)


# --- P1-3: explicit client channel selection and per-user isolation -------


def test_client_preferred_channel_and_gateway_payload(tmp_path: Path) -> None:
    central, client = _build_clients(tmp_path)
    with central, client:
        admin = central.post(
            "/api/central/auth/setup",
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        ).json()["data"]
        headers = {
            "Authorization": f"Bearer {admin['token']}",
            "X-CSRF-Token": admin["csrfToken"],
        }
        channels = []
        for name, model in (("通道甲", "deepseek-chat"), ("通道乙", "glm-5-3-flash")):
            channels.append(
                central.post(
                    "/api/central/admin/models",
                    headers=headers,
                    json={
                        "name": name, "provider": "deepseek",
                        "baseUrl": "https://api.example.test/v1", "model": model,
                        "apiKey": "sk-test", "active": True,
                    },
                ).json()["data"]
            )
            assert central.post(
                f"/api/central/admin/model-requests/{admin['user']['id']}/{channels[-1]['id']}/approve",
                headers=headers,
                json={"monthlyQuota": 10},
            ).status_code == 200
        assert client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "password": "strong-pass-1"},
        ).status_code == 200

        initial = client.get("/api/v1/ai/service/channel", headers=BOOTSTRAP_HEADERS)
        assert initial.status_code == 200
        assert initial.json()["data"]["channelId"] == ""

        selected = client.put(
            "/api/v1/ai/service/channel",
            headers={**BOOTSTRAP_HEADERS, "Idempotency-Key": "select-channel-1"},
            json={"channelId": channels[1]["id"]},
        )
        assert selected.status_code == 200, selected.text
        assert selected.json()["data"]["channelId"] == channels[1]["id"]
        assert client.get(
            "/api/v1/ai/service/channel", headers=BOOTSTRAP_HEADERS
        ).json()["data"]["channelId"] == channels[1]["id"]
        assert client.get(
            "/api/v1/model/config", headers=BOOTSTRAP_HEADERS
        ).json()["data"]["activeProfileId"] == channels[1]["id"]
        selected_config = client.get(
            "/api/v1/model/config", headers=BOOTSTRAP_HEADERS
        ).json()["data"]
        assert selected_config["model"] == "glm-5-3-flash"
        assert selected_config["activeProfileId"] == channels[1]["id"]

        invalid = client.put(
            "/api/v1/ai/service/channel",
            headers={**BOOTSTRAP_HEADERS, "Idempotency-Key": "select-channel-2"},
            json={"channelId": "channel-not-granted"},
        )
        assert invalid.status_code == 403

        captured: list[dict] = []
        service = client.app.state.client_session_service

        def capture(payload, idempotency_key=None):
            captured.append({"payload": payload, "idempotency_key": idempotency_key})
            return {
                "text": "模型回复", "model": "deepseek-chat",
                "promptTokens": 1, "completionTokens": 1, "totalTokens": 2,
                "latencyMs": 1, "attempts": 1, "estimatedCostCny": 0.0,
            }

        service.ai_generate = capture
        gateway = CentralGatewayClient(service)
        ctx = set_current_user_id(admin["user"]["id"])
        try:
            gateway.generate(LLMRequest(messages=[{"role": "user", "content": "写一段"}]))
            gateway.generate(LLMRequest(messages=[{"role": "user", "content": "写一段"}]))
            assert service.preferred_channel_id() == channels[1]["id"]
        finally:
            reset_current_user_id(ctx)
        assert captured[0]["payload"]["channelId"] == channels[1]["id"]
        assert captured[0]["idempotency_key"].startswith("client-")
        assert captured[1]["idempotency_key"] != captured[0]["idempotency_key"]

        # Another account on the same machine does not inherit this selection.
        context = set_current_user_id("u-another")
        try:
            assert client.app.state.client_session_service.preferred_channel_id() == ""
        finally:
            reset_current_user_id(context)


# --- P1-4: client-to-central deterministic idempotency --------------------


def test_client_gateway_retry_replays_without_second_billing(tmp_path: Path) -> None:
    central, client = _build_clients(tmp_path)

    class FixedTransport:
        calls: list[dict] = []

        def __call__(self, url, headers, body, timeout):
            self.calls.append(json.loads(body.decode("utf-8")))
            payload = json.loads(body.decode("utf-8"))
            return 200, json.dumps({
                "choices": [{"message": {"content": "模型回复"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 0},
            })

    transport = FixedTransport()
    central.app.state.central_model_service._transport = transport
    with central, client:
        admin = central.post(
            "/api/central/auth/setup",
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        ).json()["data"]
        channel = central.post(
            "/api/central/admin/models",
            headers={
                "Authorization": f"Bearer {admin['token']}",
                "X-CSRF-Token": admin["csrfToken"],
            },
            json={
                "name": "共享通道", "provider": "deepseek",
                "baseUrl": "https://api.example.test/v1", "model": "deepseek-chat",
                "apiKey": "sk-test", "active": True, "priceIn": 0, "priceOut": 0,
            },
        ).json()["data"]
        assert central.post(
            f"/api/central/admin/model-requests/{admin['user']['id']}/{channel['id']}/approve",
            headers={
                "Authorization": f"Bearer {admin['token']}",
                "X-CSRF-Token": admin["csrfToken"],
            },
            json={"monthlyQuota": 10},
        ).status_code == 200
        assert client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "password": "strong-pass-1"},
        ).status_code == 200
        request = LLMRequest(messages=[{"role": "user", "content": "同一请求重试"}])
        ctx = set_current_user_id(admin["user"]["id"])
        try:
            first = client.app.state.model_gateway.generate(request)
            replay = client.app.state.model_gateway.generate(request)
        finally:
            reset_current_user_id(ctx)
        assert first.text == replay.text == "模型回复"
        assert len(transport.calls) == 1
        usage = central.get(
            "/api/central/admin/stats/usage",
            headers={
                "Authorization": f"Bearer {admin['token']}",
                "X-CSRF-Token": admin["csrfToken"],
            },
        ).json()["data"]
        assert usage["summary"]["calls"] == 1


# --- P1-5: client-mode guard and per-user credential isolation ------------


def test_client_mode_blocks_all_local_model_profile_mutations(tmp_path: Path) -> None:
    central, client = _build_clients(tmp_path)
    with central, client:
        central.post(
            "/api/central/auth/setup",
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        )
        assert client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "password": "strong-pass-1"},
        ).status_code == 200
        store = client.app.state.credential_store
        store.save_profile("p1", "个人配置", store.load()[0], "sk-personal")

        blocked = [
            client.put(
                "/api/v1/model/config",
                headers=BOOTSTRAP_HEADERS,
                json={"provider": "deepseek", "baseUrl": "https://api.example.test/v1",
                      "model": "deepseek-chat", "apiKey": "sk-new"},
            ),
            client.put(
                "/api/v1/model/profiles/p1",
                headers=BOOTSTRAP_HEADERS,
                json={"name": "改名", "provider": "deepseek",
                      "baseUrl": "https://api.example.test/v1", "model": "deepseek-chat"},
            ),
            client.post("/api/v1/model/profiles/p1/activate", headers=BOOTSTRAP_HEADERS),
            client.delete("/api/v1/model/profiles/p1", headers=BOOTSTRAP_HEADERS),
        ]
        assert all(response.status_code == 422 for response in blocked)
        assert store.load()[1] == "sk-personal"

    personal = create_app(
        startup_token="client-startup-token",
        csrf_token="client-csrf-token",
        app_mode="personal",
        app_data_dir=tmp_path / "personal-data",
        project_registry_path=tmp_path / "personal-projects.json",
    )
    personal.state.credential_store = CredentialStore(tmp_path / "personal-llm.json")
    personal.state.credential_store.save_profile(
        "p1", "个人配置", personal.state.credential_store.load()[0], "sk-personal"
    )
    personal.state.credential_store.save_profile(
        "p2", "备用配置", personal.state.credential_store.load()[0], "sk-personal-2"
    )
    with TestClient(personal, base_url="http://127.0.0.1") as local:
        assert local.post(
            "/api/v1/model/profiles/p2/activate", headers=BOOTSTRAP_HEADERS
        ).status_code == 200
        assert local.delete(
            "/api/v1/model/profiles/p1", headers=BOOTSTRAP_HEADERS
        ).status_code == 200


def test_credential_store_isolates_keys_per_user(tmp_path: Path) -> None:
    store = CredentialStore(base_dir=tmp_path, per_user=True)
    from app.llm_credentials import ModelConfig

    config = ModelConfig.normalize("deepseek", "https://api.example.test/v1", "deepseek-chat")
    ctx_a = set_current_user_id("u-aaa")
    try:
        store.save("sk-aaa-1234", config)
    finally:
        reset_current_user_id(ctx_a)
    ctx_b = set_current_user_id("u-bbb")
    try:
        store.save("sk-bbb-5678", config)
        assert store.load()[1] == "sk-bbb-5678"
    finally:
        reset_current_user_id(ctx_b)
    ctx_a = set_current_user_id("u-aaa")
    try:
        assert store.load()[1] == "sk-aaa-1234"
    finally:
        reset_current_user_id(ctx_a)
    assert (tmp_path / "users" / "u-aaa" / "llm-config.json").is_file()
    assert (tmp_path / "users" / "u-bbb" / "llm-config.json").is_file()
    assert not (tmp_path / "llm-config.json").exists()


# --- P1-6: server-side forced password change -----------------------------


def test_forced_password_change_blocks_v1_until_changed(tmp_path: Path) -> None:
    central, client = _build_clients(tmp_path)
    with central, client:
        admin = central.post(
            "/api/central/auth/setup",
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        ).json()["data"]
        created = central.post(
            "/api/central/admin/users",
            headers={
                "Authorization": f"Bearer {admin['token']}",
                "X-CSRF-Token": admin["csrfToken"],
            },
            json={
                "username": "tempuser", "displayName": "临时账号",
                "password": "initial-pass-1", "role": "user",
                "mustChangePassword": True,
            },
        ).json()["data"]
        assert created["mustChangePassword"] is True
        assert client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "tempuser", "password": "initial-pass-1"},
        ).status_code == 200

        blocked = client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS)
        assert blocked.status_code == 403
        assert blocked.json()["code"] == "PASSWORD_CHANGE_REQUIRED"

        changed = client.post(
            "/api/auth/password",
            headers=BOOTSTRAP_HEADERS,
            json={"oldPassword": "initial-pass-1", "newPassword": "final-pass-123"},
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["data"]["mustChangePassword"] is False
        assert client.get("/api/v1/projects", headers=BOOTSTRAP_HEADERS).status_code == 200
