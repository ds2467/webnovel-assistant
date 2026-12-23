"""Phase 3 client-mode AI service proxy and central gateway integration tests."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.llm_credentials import CredentialStore
from app.llm_gateway import LLMRequest, ModelGateway
from tests.integration.test_client_auth import (
    BOOTSTRAP_HEADERS,
    CSRF_TOKEN,
    STARTUP_TOKEN,
    CentralTestClientAdapter,
)
from tests.integration.test_central_models import (
    PROMPT_SECRET,
    SECRET_KEY,
    FakeTransport,
    _admin_headers,
    _bearer,
)


def _build(tmp_path: Path):
    transport = FakeTransport()
    central_app = create_app(
        app_mode="central",
        server_data_dir=tmp_path / "central",
        central_model_transport=transport,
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
    # 与真实机器上的本地凭据隔离，验证 client 模式不读取/不需要本地 Key
    isolated_store = CredentialStore(tmp_path / "client-llm-config.json")
    client_app.state.credential_store = isolated_store
    client_app.state.model_gateway._credentials = isolated_store
    client = TestClient(client_app, base_url="http://127.0.0.1")
    return central, client, client_app, transport


def _client_login(client: TestClient, username: str, password: str) -> None:
    response = client.post(
        "/api/auth/login",
        headers=BOOTSTRAP_HEADERS,
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text


def test_client_ai_service_request_and_gateway_delegation(tmp_path: Path) -> None:
    central, client, client_app, transport = _build(tmp_path)
    with central, client:
        admin_setup = client.post(
            "/api/auth/setup",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
        )
        assert admin_setup.status_code == 201, admin_setup.text
        admin_login = central.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
        ).json()["data"]

        writer_response = central.post(
            "/api/central/admin/users",
            headers=_admin_headers(admin_login),
            json={
                "username": "writer",
                "displayName": "写手甲",
                "password": "initial-pass-1",
                "role": "user",
                "mustChangePassword": False,
            },
        )
        assert writer_response.status_code == 201, writer_response.text
        writer_id = writer_response.json()["data"]["id"]
        channel_response = central.post(
            "/api/central/admin/models",
            headers=_admin_headers(admin_login),
            json={
                "name": "共享 DeepSeek",
                "provider": "deepseek",
                "baseUrl": "https://api.example.test/v1",
                "model": "deepseek-chat",
                "apiKey": SECRET_KEY,
                "priceIn": 500000,
                "priceOut": 500000,
            },
        )
        assert channel_response.status_code == 201, channel_response.text
        channel = channel_response.json()["data"]

        client.cookies.clear()
        _client_login(client, "writer", "initial-pass-1")

        service = client.get("/api/v1/ai/service", headers=BOOTSTRAP_HEADERS)
        assert service.status_code == 200, service.text
        assert service.json()["data"]["activeCount"] == 0
        assert len(service.json()["data"]["channels"]) == 1
        assert SECRET_KEY not in service.text
        assert "baseUrl" not in service.text

        # 未开通：模型检查返回明确失败原因，不访问上游
        before = client.post("/api/v1/model/check", headers=BOOTSTRAP_HEADERS)
        assert before.status_code == 200, before.text
        assert before.json()["data"]["ok"] is False
        assert before.json()["data"]["code"] == "MODEL_NOT_GRANTED"
        assert len(transport.calls) == 0

        requested = client.post(
            "/api/v1/ai/service/request",
            headers=BOOTSTRAP_HEADERS,
            json={"channelId": channel["id"]},
        )
        assert requested.status_code == 200, requested.text
        assert requested.json()["data"]["pendingCount"] == 1

        approve = central.post(
            f"/api/central/admin/model-requests/{writer_id}/{channel['id']}/approve",
            headers=_admin_headers(admin_login),
            json={"monthlyQuota": 5.0},
        )
        assert approve.status_code == 200, approve.text

        service = client.get("/api/v1/ai/service", headers=BOOTSTRAP_HEADERS).json()["data"]
        assert service["activeCount"] == 1
        assert service["channels"][0]["remainingQuota"] == 5.0

        config = client.get("/api/v1/model/config", headers=BOOTSTRAP_HEADERS)
        assert config.status_code == 200, config.text
        data = config.json()["data"]
        assert data["provider"] == "central"
        assert data["keyConfigured"] is True
        assert data["model"] == "deepseek-chat"
        assert data["keyLabel"] == "已开通 1 个模型"
        assert data["central"]["activeCount"] == 1
        assert data["baseUrl"] == ""
        assert SECRET_KEY not in config.text
        # 本地凭据库没有被写入任何共享 Key
        assert client_app.state.credential_store.has_key() is False

        # 客户端本地模型配置写入被拒绝，提示走中心 AI 服务
        rejected = client.put(
            "/api/v1/model/config",
            headers=BOOTSTRAP_HEADERS,
            json={
                "provider": "deepseek",
                "baseUrl": "https://api.example.test/v1",
                "model": "deepseek-chat",
                "apiKey": "sk-local-should-not-save",
            },
        )
        assert rejected.status_code == 422
        assert "AI 服务" in rejected.json()["message"]
        assert client_app.state.credential_store.has_key() is False

        # 连通性检查实际经中心网关转发：用量与费用由中心逐次记录
        checked = client.post("/api/v1/model/check", headers=BOOTSTRAP_HEADERS)
        assert checked.status_code == 200, checked.text
        result = checked.json()["data"]
        assert result["ok"] is True
        assert result["model"] == "deepseek-chat"
        assert len(transport.calls) == 1
        assert transport.calls[0]["headers"]["Authorization"] == f"Bearer {SECRET_KEY}"
        assert transport.calls[0]["body"]["messages"][0]["content"] == "只回复一个字：好"
        assert transport.calls[0]["body"]["max_tokens"] == 8

        usage = central.get(
            f"/api/central/admin/stats/usage?userId={writer_id}",
            headers=_bearer(admin_login),
        ).json()["data"]
        assert usage["summary"]["calls"] == 1
        assert usage["summary"]["totalTokens"] == 2
        assert usage["summary"]["cost"] == 1.0
        assert usage["records"][0]["operation"] == ""

        after = client.get("/api/v1/ai/service", headers=BOOTSTRAP_HEADERS).json()["data"]
        assert after["totalMonthCalls"] == 1
        assert after["totalMonthCost"] == 1.0
        assert after["channels"][0]["remainingQuota"] == 4.0

        # 提示词正文与上游 Key 均不出现在客户端配置接口响应中
        assert PROMPT_SECRET not in config.text

        # 个人单机模式仍可使用本地凭据与本地网关
        personal_store = CredentialStore(tmp_path / "personal-llm-config.json")
        from app.llm_credentials import ModelConfig

        personal_store.save(
            "sk-personal-key",
            ModelConfig.normalize("deepseek", "https://api.example.test/v1", "deepseek-chat"),
        )
        personal_transport = FakeTransport()
        gateway = ModelGateway(personal_store, transport=personal_transport)
        response = gateway.generate(
            LLMRequest(messages=[{"role": "user", "content": "你好"}], max_tokens=16)
        )
        assert response.text == "模型回复"
        assert len(personal_transport.calls) == 1
        assert personal_transport.calls[0]["headers"]["Authorization"] == "Bearer sk-personal-key"
        assert gateway.config_view()["provider"] == "deepseek"
        assert gateway.config_view()["keyConfigured"] is True


def test_ai_service_route_requires_login(tmp_path: Path) -> None:
    central, client, _app, _transport = _build(tmp_path)
    with central, client:
        response = client.get("/api/v1/ai/service", headers=BOOTSTRAP_HEADERS)
        assert response.status_code == 401
        assert response.json()["code"] == "SESSION_UNAUTHENTICATED"