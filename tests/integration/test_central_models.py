"""Phase 3 central model channels, grants, metered gateway and usage report."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.contracts.central_models import AiGenerateRequest
from app.models import WorkbenchError

SECRET_KEY = "sk-secret-upstream-1234"
PROMPT_SECRET = "正文秘密内容不应进入用量表"


def _admin_headers(session: dict) -> dict:
    return {
        "Authorization": f"Bearer {session['token']}",
        "X-CSRF-Token": session["csrfToken"],
    }


def _bearer(session: dict) -> dict:
    return {"Authorization": f"Bearer {session['token']}"}


class FakeTransport:
    def __init__(self):
        self.calls: list[dict] = []
        self.fail_status: int | None = None
        self.delay = 0.0
        self.omit_usage = False
        self.usage_override: dict | None = None
        self.text = "模型回复"

    def __call__(self, url: str, headers: dict, body: bytes, timeout: int):
        payload = json.loads(body.decode("utf-8"))
        self.calls.append({"url": url, "headers": headers, "body": payload, "timeout": timeout})
        if self.delay:
            time.sleep(self.delay)
        if self.fail_status is not None:
            return self.fail_status, json.dumps({"error": "upstream failed"})
        response = {
            "choices": [
                {"message": {"content": self.text}, "finish_reason": "stop"}
            ]
        }
        if not self.omit_usage:
            response["usage"] = self.usage_override or {"prompt_tokens": 1, "completion_tokens": 1}
        return 200, json.dumps(response, ensure_ascii=False)


def _build(tmp_path: Path):
    transport = FakeTransport()
    app = create_app(
        app_mode="central",
        server_data_dir=tmp_path / "central",
        central_model_transport=transport,
    )
    client = TestClient(app, base_url="http://127.0.0.1")
    return app, client, transport


def _setup(client: TestClient) -> dict:
    response = client.post(
        "/api/central/auth/setup",
        json={"username": "author", "displayName": "石三", "password": "strong-pass-1"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _create_user(client: TestClient, admin: dict, username: str = "writer") -> dict:
    response = client.post(
        "/api/central/admin/users",
        headers=_admin_headers(admin),
        json={
            "username": username,
            "displayName": "写手甲",
            "password": "initial-pass-1",
            "role": "user",
            "mustChangePassword": False,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _login(client: TestClient, username: str = "writer") -> dict:
    response = client.post(
        "/api/central/auth/login",
        json={"username": username, "password": "initial-pass-1"},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _create_channel(client: TestClient, admin: dict, **overrides) -> dict:
    body = {
        "name": "DeepSeek 共享通道",
        "provider": "deepseek",
        "baseUrl": "https://api.example.test/v1",
        "model": "deepseek-chat",
        "apiKey": SECRET_KEY,
        "active": True,
        # 便于测试额度：每 1 token = 0.5 元
        "priceIn": 500000,
        "priceOut": 500000,
    }
    body.update(overrides)
    response = client.post(
        "/api/central/admin/models", headers=_admin_headers(admin), json=body
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_channel_key_is_write_only_and_test_connection(tmp_path: Path) -> None:
    _app, client, transport = _build(tmp_path)
    with client:
        admin = _setup(client)
        channel = _create_channel(client, admin)
        assert channel["keyConfigured"] is True
        assert channel["keyHint"] == "****1234"
        assert SECRET_KEY not in json.dumps(channel, ensure_ascii=False)

        listing = client.get("/api/central/admin/models", headers=_bearer(admin))
        assert listing.status_code == 200
        assert SECRET_KEY not in listing.text
        audit = client.get("/api/central/admin/audit", headers=_bearer(admin))
        assert SECRET_KEY not in audit.text

        # 更新时不传 apiKey 保留原 Key；传空串也保留。
        updated = client.patch(
            f"/api/central/admin/models/{channel['id']}",
            headers=_admin_headers(admin),
            json={"name": "DeepSeek 通道 A", "apiKey": ""},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["data"]["name"] == "DeepSeek 通道 A"
        assert updated.json()["data"]["keyHint"] == "****1234"

        test = client.post(
            f"/api/central/admin/models/{channel['id']}/test",
            headers=_admin_headers(admin),
        )
        assert test.status_code == 200, test.text
        result = test.json()["data"]
        assert result["ok"] is True
        assert result["model"] == "deepseek-chat"
        assert transport.calls[-1]["url"] == "https://api.example.test/v1/chat/completions"
        assert transport.calls[-1]["headers"]["Authorization"] == f"Bearer {SECRET_KEY}"
        # 测试连接不写用量
        report = client.get(
            "/api/central/admin/stats/usage", headers=_bearer(admin)
        ).json()["data"]
        assert report["summary"]["calls"] == 0

        # 非管理员看不到通道管理接口，也拿不到通道/Key
        _create_user(client, admin)
        writer = _login(client)
        assert client.get("/api/central/admin/models", headers=_bearer(writer)).status_code == 403
        mine = client.get("/api/central/models/mine", headers=_bearer(writer))
        assert mine.status_code == 200
        assert SECRET_KEY not in mine.text
        assert "apiKey" not in mine.text
        assert "baseUrl" not in mine.text


def test_request_approve_generate_quota_and_usage_report(tmp_path: Path) -> None:
    _app, client, transport = _build(tmp_path)
    with client:
        admin = _setup(client)
        writer_user = _create_user(client, admin)
        writer = _login(client)
        channel = _create_channel(client, admin)

        # 未申请时调用被拦截，且不会请求上游
        before = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={"messages": [{"role": "user", "content": PROMPT_SECRET}]},
        )
        assert before.status_code == 403
        assert before.json()["code"] == "MODEL_NOT_GRANTED"
        assert len(transport.calls) == 0

        mine = client.get("/api/central/models/mine", headers=_bearer(writer)).json()["data"]
        assert mine["activeCount"] == 0
        assert len(mine["channels"]) == 1
        assert mine["channels"][0]["status"] is None
        assert mine["channels"][0]["channelId"] == channel["id"]
        # 模型介绍页需要向普通用户展示各通道的 token 单价与说明（不含 Key/接口地址）。
        assert mine["channels"][0]["description"] == ""
        assert mine["channels"][0]["priceIn"] == 500000
        assert mine["channels"][0]["priceOut"] == 500000

        requested = client.post(
            "/api/central/models/requests",
            headers=_admin_headers(writer),
            json={"channelId": channel["id"]},
        )
        assert requested.status_code == 200, requested.text
        assert requested.json()["data"]["pendingCount"] == 1
        pending_call = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={"messages": [{"role": "user", "content": PROMPT_SECRET}]},
        )
        assert pending_call.status_code == 403
        assert "审批" in pending_call.json()["message"]

        pending = client.get(
            "/api/central/admin/model-requests?status=pending", headers=_bearer(admin)
        ).json()["data"]
        assert len(pending) == 1
        assert pending[0]["username"] == "writer"
        assert pending[0]["channelName"] == "DeepSeek 共享通道"

        # 审批通过：月额度 1.0 元；单次调用 1+1 token = 1.0 元
        approved = client.post(
            f"/api/central/admin/model-requests/{writer_user['id']}/{channel['id']}/approve",
            headers=_admin_headers(admin),
            json={"monthlyQuota": 1.0},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["data"]["status"] == "active"
        assert approved.json()["data"]["monthlyQuota"] == 1.0
        assert approved.json()["data"]["approvedByUsername"] == "author"

        # 管理员不能跨用户看作品；账号列表能看到已开通模型数
        users = client.get("/api/central/admin/users", headers=_bearer(admin)).json()["data"]
        writer_entry = next(item for item in users if item["user"]["id"] == writer_user["id"])
        assert writer_entry["activeModelCount"] == 1

        paid = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={
                "messages": [{"role": "user", "content": PROMPT_SECRET}],
                "temperature": 0.5,
                "maxTokens": 64,
                "operation": "draft",
            },
        )
        assert paid.status_code == 200, paid.text
        result = paid.json()["data"]
        assert result["text"] == "模型回复"
        assert result["model"] == "deepseek-chat"
        assert result["channelId"] == channel["id"]
        assert result["promptTokens"] == 1
        assert result["completionTokens"] == 1
        assert result["totalTokens"] == 2
        assert result["estimatedCostCny"] == 1.0
        assert result["monthlyQuota"] == 1.0
        assert result["remainingQuota"] == 0.0
        assert result["usageReported"] is True
        assert SECRET_KEY not in paid.text
        assert transport.calls[-1]["body"]["messages"][0]["content"] == PROMPT_SECRET
        assert transport.calls[-1]["body"]["model"] == "deepseek-chat"

        # 额度用完：第二次调用在任何上游请求前被拦截
        call_count = len(transport.calls)
        blocked = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={"messages": [{"role": "user", "content": "再来一次"}]},
        )
        assert blocked.status_code == 429
        assert blocked.json()["code"] == "MODEL_QUOTA_EXCEEDED"
        assert len(transport.calls) == call_count

        mine = client.get("/api/central/models/mine", headers=_bearer(writer)).json()["data"]
        assert mine["activeCount"] == 1
        assert mine["totalMonthCalls"] == 1
        assert mine["totalMonthTokens"] == 2
        assert mine["totalMonthCost"] == 1.0
        entry = mine["channels"][0]
        assert entry["status"] == "active"
        assert entry["remainingQuota"] == 0.0

        # 管理员调整额度后恢复可用
        updated = client.put(
            f"/api/central/admin/users/{writer_user['id']}/model-grants/{channel['id']}",
            headers=_admin_headers(admin),
            json={"monthlyQuota": 5.0},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["data"]["monthlyQuota"] == 5.0
        again = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={"messages": [{"role": "user", "content": PROMPT_SECRET}]},
        )
        assert again.status_code == 200, again.text
        assert again.json()["data"]["remainingQuota"] == 3.0

        report = client.get(
            "/api/central/admin/stats/usage", headers=_bearer(admin)
        ).json()["data"]
        assert report["summary"]["calls"] == 2
        assert report["summary"]["failedCalls"] == 0
        assert report["summary"]["totalTokens"] == 4
        assert report["summary"]["cost"] == 2.0
        assert report["byUser"][0]["key"] == writer_user["id"]
        assert report["byUser"][0]["calls"] == 2
        assert report["byChannel"][0]["label"] == "DeepSeek 共享通道"
        assert len(report["records"]) == 2
        assert report["records"][0]["operation"] == ""
        assert report["records"][1]["operation"] == "draft"
        # 只记录计量，不记录提示词/回复正文
        assert PROMPT_SECRET not in json.dumps(report, ensure_ascii=False)
        assert "模型回复" not in json.dumps(report, ensure_ascii=False)

        exported = client.get(
            "/api/central/admin/stats/usage/export", headers=_bearer(admin)
        )
        assert exported.status_code == 200
        assert "text/csv" in exported.headers["content-type"]
        csv_text = exported.content.decode("utf-8-sig")
        assert "写手甲" in csv_text
        assert "DeepSeek 共享通道" in csv_text
        assert PROMPT_SECRET not in csv_text
        assert "模型回复" not in csv_text

        overview = client.get(
            "/api/central/admin/stats/overview", headers=_bearer(admin)
        ).json()["data"]
        assert overview["aiCallsMonth"] == 2
        assert overview["aiFailedMonth"] == 0
        assert overview["aiTokensMonth"] == 4
        assert overview["aiCostMonth"] == 2.0
        assert overview["aiCostToday"] == 2.0
        assert overview["aiCost7Days"] == 2.0


def test_reject_disable_and_failed_upstream_are_recorded(tmp_path: Path) -> None:
    _app, client, transport = _build(tmp_path)
    with client:
        admin = _setup(client)
        writer_user = _create_user(client, admin)
        writer = _login(client)
        channel = _create_channel(client, admin)

        client.post(
            "/api/central/models/requests",
            headers=_admin_headers(writer),
            json={"channelId": channel["id"]},
        )
        rejected = client.post(
            f"/api/central/admin/model-requests/{writer_user['id']}/{channel['id']}/reject",
            headers=_admin_headers(admin),
            json={"reason": "暂不开放"},
        )
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["data"]["status"] == "rejected"
        assert rejected.json()["data"]["note"] == "暂不开放"
        denied = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={"messages": [{"role": "user", "content": "hi"}]},
        )
        assert denied.status_code == 403

        # 重新申请 -> 审批 -> 上游失败记录失败调用与错误码（不扣费）
        client.post(
            "/api/central/models/requests",
            headers=_admin_headers(writer),
            json={"channelId": channel["id"]},
        )
        client.post(
            f"/api/central/admin/model-requests/{writer_user['id']}/{channel['id']}/approve",
            headers=_admin_headers(admin),
            json={"monthlyQuota": 10.0},
        )
        transport.fail_status = 500
        failed = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={"messages": [{"role": "user", "content": "hi"}]},
        )
        assert failed.status_code == 502
        assert failed.json()["code"] == "E_LLM_UNAVAILABLE"
        assert len(transport.calls) == 3  # 3 次重试后失败

        report = client.get(
            "/api/central/admin/stats/usage", headers=_bearer(admin)
        ).json()["data"]
        assert report["summary"]["calls"] == 1
        assert report["summary"]["failedCalls"] == 1
        assert report["summary"]["successRate"] == 0.0
        assert report["summary"]["cost"] == 0.0
        assert report["records"][0]["ok"] is False
        assert report["records"][0]["errorCode"] == "E_LLM_UNAVAILABLE"

        # 通道停用后，即使已授权也会被拦截
        transport.fail_status = None
        disabled = client.delete(
            f"/api/central/admin/models/{channel['id']}",
            headers=_admin_headers(admin),
        )
        assert disabled.status_code == 200
        assert disabled.json()["data"]["active"] is False
        blocked = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={"messages": [{"role": "user", "content": "hi"}]},
        )
        assert blocked.status_code == 403
        assert blocked.json()["code"] == "MODEL_CHANNEL_DISABLED"
        # 停用通道不再向普通用户展示为可申请
        mine = client.get("/api/central/models/mine", headers=_bearer(writer)).json()["data"]
        assert mine["channels"][0]["channelActive"] is False
        assert mine["activeCount"] == 0
        users = client.get("/api/central/admin/users", headers=_bearer(admin)).json()["data"]
        writer_entry = next(item for item in users if item["user"]["id"] == writer_user["id"])
        assert writer_entry["activeModelCount"] == 0
        # 管理员仍可查看并重新启用
        channels = client.get("/api/central/admin/models", headers=_bearer(admin)).json()["data"]
        assert channels[0]["active"] is False


def test_invalid_negative_and_infinite_usage_uses_positive_estimates(tmp_path: Path) -> None:
    _app, client, transport = _build(tmp_path)
    with client:
        admin = _setup(client)
        channel = _create_channel(client, admin)
        client.put(
            f"/api/central/admin/users/{admin['user']['id']}/model-grants/{channel['id']}",
            headers=_admin_headers(admin),
            json={"status": "active"},
        )
        for usage in (
            {"prompt_tokens": -100, "completion_tokens": 50},
            {"prompt_tokens": float("inf"), "completion_tokens": 50},
        ):
            transport.usage_override = usage
            result = client.post(
                "/api/central/ai/generate",
                headers=_admin_headers(admin),
                json={"messages": [{"role": "user", "content": "你好世界"}]},
            )
            assert result.status_code == 200, result.text
            data = result.json()["data"]
            assert data["usageReported"] is False
            assert data["promptTokens"] > 0
            assert data["completionTokens"] > 0
            assert data["totalTokens"] > 0
            assert data["estimatedCostCny"] >= 0


def test_missing_usage_falls_back_to_estimate(tmp_path: Path) -> None:
    _app, client, transport = _build(tmp_path)
    transport.omit_usage = True
    with client:
        admin = _setup(client)
        writer_user = _create_user(client, admin)
        writer = _login(client)
        channel = _create_channel(client, admin)
        client.put(
            f"/api/central/admin/users/{writer_user['id']}/model-grants/{channel['id']}",
            headers=_admin_headers(admin),
            json={"status": "active"},
        )
        result = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={"messages": [{"role": "user", "content": "你好世界"}]},
        )
        assert result.status_code == 200, result.text
        data = result.json()["data"]
        assert data["usageReported"] is False
        assert data["promptTokens"] > 0
        assert data["completionTokens"] > 0
        assert data["estimatedCostCny"] > 0
        assert data["monthlyQuota"] is None
        assert data["remainingQuota"] is None


def test_same_user_concurrent_calls_are_serialized_by_quota(tmp_path: Path) -> None:
    app, client, transport = _build(tmp_path)
    transport.delay = 0.05
    with client:
        admin = _setup(client)
        writer_user = _create_user(client, admin)
        channel = _create_channel(client, admin, name="并发测试通道")
        grant = client.put(
            f"/api/central/admin/users/{writer_user['id']}/model-grants/{channel['id']}",
            headers=_admin_headers(admin),
            json={"status": "active", "monthlyQuota": 1.0},
        )
        assert grant.status_code == 200, grant.text
        service = app.state.central_model_service
        payload = AiGenerateRequest(
            messages=[{"role": "user", "content": "并发调用"}],
            temperature=0.2,
            max_tokens=16,
        )
        results: list[object] = []
        barrier = threading.Barrier(2)

        def worker():
            barrier.wait()
            try:
                results.append(service.generate(writer_user["id"], payload))
            except WorkbenchError as exc:
                results.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        successes = [item for item in results if not isinstance(item, Exception)]
        errors = [item for item in results if isinstance(item, WorkbenchError)]
        assert len(successes) == 1
        assert len(errors) == 1
        assert errors[0].code == "MODEL_QUOTA_EXCEEDED"
        assert len(transport.calls) == 1
        report = client.get(
            "/api/central/admin/stats/usage?userId=" + writer_user["id"],
            headers=_bearer(admin),
        ).json()["data"]
        assert report["summary"]["calls"] == 1
        assert report["summary"]["cost"] == 1.0
        assert report["summary"]["cost"] <= 1.0


def test_disable_thinking_flag_is_stored_and_sent_upstream(tmp_path: Path) -> None:
    _app, client, transport = _build(tmp_path)
    with client:
        admin = _setup(client)
        writer_user = _create_user(client, admin)
        writer = _login(client)
        channel = _create_channel(client, admin, disableThinking=True)
        assert channel["disableThinking"] is True
        listing = client.get("/api/central/admin/models", headers=_bearer(admin)).json()["data"]
        assert listing[0]["disableThinking"] is True

        # 测试连接与正式调用都会携带关闭思考的开关
        test = client.post(
            f"/api/central/admin/models/{channel['id']}/test",
            headers=_admin_headers(admin),
        )
        assert test.status_code == 200 and test.json()["data"]["ok"] is True
        assert transport.calls[-1]["body"]["thinking"] == {"type": "disabled"}
        assert transport.calls[-1]["body"]["max_tokens"] == 64

        client.post(
            "/api/central/models/requests",
            headers=_admin_headers(writer),
            json={"channelId": channel["id"]},
        )
        client.post(
            f"/api/central/admin/model-requests/{writer_user['id']}/{channel['id']}/approve",
            headers=_admin_headers(admin),
            json={"monthlyQuota": 100.0},
        )
        paid = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={"messages": [{"role": "user", "content": "写一段"}]},
        )
        assert paid.status_code == 200, paid.text
        assert transport.calls[-1]["body"]["thinking"] == {"type": "disabled"}

        # 关闭开关后不再发送 thinking 字段
        patched = client.patch(
            f"/api/central/admin/models/{channel['id']}",
            headers=_admin_headers(admin),
            json={"disableThinking": False},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["data"]["disableThinking"] is False
        again = client.post(
            "/api/central/ai/generate",
            headers=_admin_headers(writer),
            json={"messages": [{"role": "user", "content": "再写一段"}]},
        )
        assert again.status_code == 200, again.text
        assert "thinking" not in transport.calls[-1]["body"]

        # 默认新建的通道不关闭思考
        other = _create_channel(client, admin, name="默认通道")
        assert other["disableThinking"] is False


def test_kimi_k3_omits_temperature_and_uses_thinking_budget_for_test(tmp_path: Path) -> None:
    _app, client, transport = _build(tmp_path)
    with client:
        admin = _setup(client)
        channel = _create_channel(
            client,
            admin,
            name="Kimi K3 Flash",
            provider="compatible",
            baseUrl="https://ark.example.test/api/v3",
            model="kimi-k3-2-flash-261221",
            disableThinking=True,
        )

        tested = client.post(
            f"/api/central/admin/models/{channel['id']}/test",
            headers=_admin_headers(admin),
        )
        assert tested.status_code == 200, tested.text
        assert tested.json()["data"]["ok"] is True
        body = transport.calls[-1]["body"]
        assert "temperature" not in body
        assert body["max_tokens"] == 256
        assert body["thinking"] == {"type": "disabled"}

        # 普通模型仍按请求携带 temperature 和原有的 64 token 测试预算
        other = _create_channel(client, admin, name="普通通道")
        tested = client.post(
            f"/api/central/admin/models/{other['id']}/test",
            headers=_admin_headers(admin),
        )
        assert tested.status_code == 200, tested.text
        body = transport.calls[-1]["body"]
        assert body["temperature"] == 0.0
        assert body["max_tokens"] == 64

        # 模型名大小写混写时仍按 Kimi K3 处理（省略温度并放宽探测预算）
        mixed = _create_channel(
            client,
            admin,
            name="Kimi K3 大写",
            provider="compatible",
            baseUrl="https://ark.example.test/api/v3",
            model="Kimi-K3-Flash",
            disableThinking=True,
        )
        tested = client.post(
            f"/api/central/admin/models/{mixed['id']}/test",
            headers=_admin_headers(admin),
        )
        assert tested.status_code == 200, tested.text
        body = transport.calls[-1]["body"]
        assert "temperature" not in body
        assert body["max_tokens"] == 256


def test_channel_description_is_saved_updated_and_cleared(tmp_path: Path) -> None:
    _app, client, _transport = _build(tmp_path)
    with client:
        admin = _setup(client)
        channel = _create_channel(
            client,
            admin,
            name="DS经济版",
            description="价格最低的一档，适合粗稿和大量试写",
        )
        assert channel["name"] == "DS经济版"
        assert channel["description"] == "价格最低的一档，适合粗稿和大量试写"

        mine = client.get("/api/central/models/mine", headers=_bearer(admin)).json()["data"]
        mine_channel = next(item for item in mine["channels"] if item["channelId"] == channel["id"])
        assert mine_channel["channelName"] == "DS经济版"
        assert mine_channel["description"] == "价格最低的一档，适合粗稿和大量试写"

        patched = client.patch(
            f"/api/central/admin/models/{channel['id']}",
            headers=_admin_headers(admin),
            json={"description": "  新的特点说明  "},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["data"]["description"] == "新的特点说明"

        # 不传 description 时保留原说明，传空串才清空
        name_only = client.patch(
            f"/api/central/admin/models/{channel['id']}",
            headers=_admin_headers(admin),
            json={"name": "DS省钱版"},
        )
        assert name_only.json()["data"]["description"] == "新的特点说明"
        cleared = client.patch(
            f"/api/central/admin/models/{channel['id']}",
            headers=_admin_headers(admin),
            json={"description": ""},
        )
        assert cleared.json()["data"]["description"] == ""


def test_legacy_central_db_gains_disable_thinking_column(tmp_path: Path) -> None:
    import sqlite3

    from app.storage.central_db import CentralDB

    path = tmp_path / "legacy.db"
    con = sqlite3.connect(str(path))
    con.execute("CREATE TABLE model_channels (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
    con.execute("INSERT INTO model_channels (id, name) VALUES ('mc-1', '旧通道')")
    con.commit()
    con.close()

    db = CentralDB(path)
    with db.read() as conn:
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(model_channels)")
        }
        row = conn.execute(
            "SELECT disable_thinking, description FROM model_channels WHERE id = 'mc-1'"
        ).fetchone()
    assert "disable_thinking" in columns
    assert "description" in columns
    assert row["disable_thinking"] == 0
    assert row["description"] == ""