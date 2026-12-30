"""B1: central metered gateway SSE passthrough and client-mode streaming."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.contracts.central_models import AiGenerateRequest
from app.llm_credentials import CredentialStore
from app.llm_gateway import LLMRequest
from app.streaming import current_delta_sink, delta_sink, generation_events
from tests.integration.test_central_models import (
    PROMPT_SECRET,
    _admin_headers,
    _bearer,
    _create_channel,
    _create_user,
    _login,
    _setup,
)
from tests.integration.test_client_auth import (
    BOOTSTRAP_HEADERS,
    CSRF_TOKEN,
    STARTUP_TOKEN,
    CentralTestClientAdapter,
)


class FakeStreamTransport:
    """OpenAI-style SSE stream: text deltas, one usage chunk, then [DONE]."""

    def __init__(self):
        self.calls: list[dict] = []
        self.pieces = ["模型", "回复"]
        self.usage: dict | None = {"prompt_tokens": 4, "completion_tokens": 3}
        self.fail_status: int | None = None
        self.piece_delay = 0.0
        self.statuses: list[int] = []

    def __call__(self, url, headers, body, timeout, on_data):
        payload = json.loads(body.decode("utf-8"))
        self.calls.append({"url": url, "headers": headers, "body": payload, "timeout": timeout})
        if self.statuses:
            status = self.statuses.pop(0)
        else:
            status = self.fail_status
        if status is not None and status != 200:
            return status
        for piece in self.pieces:
            if self.piece_delay:
                time.sleep(self.piece_delay)
            on_data(json.dumps({"choices": [{"delta": {"content": piece}}]}, ensure_ascii=False))
        if self.usage is not None:
            on_data(json.dumps({"choices": [], "usage": self.usage}))
        on_data("[DONE]")
        return 200


def parse_sse(body: str) -> list[tuple[str, dict]]:
    frames: list[tuple[str, dict]] = []
    for block in body.split("\n\n"):
        block = block.strip()
        if not block or block.startswith(":"):
            continue
        event = ""
        data = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data = line[5:].strip()
        if event and data:
            frames.append((event, json.loads(data)))
    return frames


def _build(tmp_path: Path):
    stream = FakeStreamTransport()
    app = create_app(
        app_mode="central",
        server_data_dir=tmp_path / "central",
        central_model_transport=lambda *a: (200, "{}"),
        central_model_stream_transport=stream,
    )
    client = TestClient(app, base_url="http://127.0.0.1")
    return app, client, stream


def _granted_writer(client: TestClient, admin: dict, channel: dict, quota: float = 5.0) -> dict:
    writer_user = _create_user(client, admin)
    requested = client.post(
        "/api/central/models/requests",
        headers=_admin_headers(admin),
        json={"channelId": channel["id"]},
    )
    assert requested.status_code == 200, requested.text
    approved = client.post(
        f"/api/central/admin/model-requests/{writer_user['id']}/{channel['id']}/approve",
        headers=_admin_headers(admin),
        json={"monthlyQuota": quota},
    )
    assert approved.status_code == 200, approved.text
    writer = _login(client)
    return writer


def _stream_headers(session: dict, key: str = "stream-1") -> dict:
    return {
        "Authorization": f"Bearer {session['token']}",
        "X-CSRF-Token": session["csrfToken"],
        "Idempotency-Key": key,
    }


def test_stream_forwards_deltas_and_books_exact_usage(tmp_path: Path) -> None:
    _app, client, stream = _build(tmp_path)
    with client:
        admin = _setup(client)
        channel = _create_channel(client, admin)
        writer = _granted_writer(client, admin, channel)

        response = client.post(
            "/api/central/ai/generate/stream",
            headers=_stream_headers(writer),
            json={"messages": [{"role": "user", "content": PROMPT_SECRET}], "operation": "draft"},
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers.get("x-accel-buffering") == "no"

        frames = parse_sse(response.text)
        assert [event for event, _ in frames] == ["delta", "delta", "done"]
        assert frames[0][1] == {"text": "模型"}
        assert frames[1][1] == {"text": "回复"}
        result = frames[2][1]["result"]
        assert result["text"] == "模型回复"
        assert result["model"] == "deepseek-chat"
        assert result["promptTokens"] == 4
        assert result["completionTokens"] == 3
        assert result["totalTokens"] == 7
        assert result["usageReported"] is True
        assert result["estimatedCostCny"] == 3.5  # (4 + 3) tokens * 0.5 元

        sent = stream.calls[0]
        assert sent["url"] == "https://api.example.test/v1/chat/completions"
        assert sent["body"]["stream"] is True
        assert sent["body"]["stream_options"] == {"include_usage": True}
        assert sent["body"]["messages"][0]["content"] == PROMPT_SECRET
        assert "sk-secret" not in response.text

        report = client.get(
            "/api/central/admin/stats/usage", headers=_bearer(admin)
        ).json()["data"]
        assert report["summary"]["calls"] == 1
        assert report["summary"]["totalTokens"] == 7
        assert report["summary"]["cost"] == 3.5


def test_stream_without_usage_chunk_falls_back_to_estimates(tmp_path: Path) -> None:
    _app, client, stream = _build(tmp_path)
    stream.usage = None
    with client:
        admin = _setup(client)
        channel = _create_channel(client, admin)
        writer = _granted_writer(client, admin, channel)
        response = client.post(
            "/api/central/ai/generate/stream",
            headers=_stream_headers(writer),
            json={"messages": [{"role": "user", "content": "写"}]},
        )
        frames = parse_sse(response.text)
        result = frames[-1][1]["result"]
        assert result["usageReported"] is False
        assert result["totalTokens"] > 0
        assert result["estimatedCostCny"] > 0


def test_stream_retries_without_stream_options_on_400(tmp_path: Path) -> None:
    _app, client, stream = _build(tmp_path)
    stream.statuses = [400]  # first attempt rejected, then default success
    with client:
        admin = _setup(client)
        channel = _create_channel(client, admin)
        writer = _granted_writer(client, admin, channel)
        response = client.post(
            "/api/central/ai/generate/stream",
            headers=_stream_headers(writer),
            json={"messages": [{"role": "user", "content": "写"}]},
        )
        frames = parse_sse(response.text)
        assert frames[-1][0] == "done"
        assert len(stream.calls) == 2
        assert "stream_options" in stream.calls[0]["body"]
        assert "stream_options" not in stream.calls[1]["body"]


def test_stream_idempotent_replay_reemits_cached_answer_without_new_charge(tmp_path: Path) -> None:
    _app, client, stream = _build(tmp_path)
    with client:
        admin = _setup(client)
        channel = _create_channel(client, admin)
        writer = _granted_writer(client, admin, channel)
        payload = {"messages": [{"role": "user", "content": "写"}]}
        first = client.post(
            "/api/central/ai/generate/stream", headers=_stream_headers(writer, "same-key"), json=payload
        )
        replay = client.post(
            "/api/central/ai/generate/stream", headers=_stream_headers(writer, "same-key"), json=payload
        )
        assert first.status_code == 200 and replay.status_code == 200
        frames = parse_sse(replay.text)
        assert [event for event, _ in frames] == ["delta", "done"]
        assert frames[0][1] == {"text": "模型回复"}
        assert frames[1][1]["result"]["text"] == "模型回复"
        assert len(stream.calls) == 1  # upstream was not called twice
        report = client.get("/api/central/admin/stats/usage", headers=_bearer(admin)).json()["data"]
        assert report["summary"]["calls"] == 1


def test_stream_quota_exceeded_is_an_error_frame(tmp_path: Path) -> None:
    _app, client, stream = _build(tmp_path)
    with client:
        admin = _setup(client)
        channel = _create_channel(client, admin)
        writer = _granted_writer(client, admin, channel, quota=3.5)  # one call costs 3.5
        first = client.post(
            "/api/central/ai/generate/stream",
            headers=_stream_headers(writer, "quota-1"),
            json={"messages": [{"role": "user", "content": "写"}]},
        )
        assert parse_sse(first.text)[-1][0] == "done"
        response = client.post(
            "/api/central/ai/generate/stream",
            headers=_stream_headers(writer, "quota-2"),
            json={"messages": [{"role": "user", "content": "写"}]},
        )
        assert response.status_code == 200
        frames = parse_sse(response.text)
        event, data = frames[0]
        assert event == "error"
        assert data["code"] == "MODEL_QUOTA_EXCEEDED"
        assert data["status"] == 429
        assert "额度" in data["message"]
        assert len(stream.calls) == 1  # blocked before any new upstream request


def test_stream_upstream_failure_records_failed_usage(tmp_path: Path) -> None:
    app, client, stream = _build(tmp_path)
    stream.fail_status = 500
    with client:
        admin = _setup(client)
        channel = _create_channel(client, admin)
        writer = _granted_writer(client, admin, channel)
        response = client.post(
            "/api/central/ai/generate/stream",
            headers=_stream_headers(writer),
            json={"messages": [{"role": "user", "content": "写"}]},
        )
        frames = parse_sse(response.text)
        event, data = frames[-1]
        assert event == "error"
        assert data["code"] == "E_LLM_UNAVAILABLE"
        assert data["status"] == 502
        with app.state.central_db.read() as conn:
            rows = conn.execute("SELECT ok, error_code, total_tokens FROM model_usage").fetchall()
        assert len(rows) == 1
        assert rows[0]["ok"] == 0
        assert rows[0]["error_code"] == "E_LLM_UNAVAILABLE"
        assert rows[0]["total_tokens"] == 0


def test_stream_requires_authentication(tmp_path: Path) -> None:
    _app, client, _stream = _build(tmp_path)
    with client:
        response = client.post(
            "/api/central/ai/generate/stream",
            json={"messages": [{"role": "user", "content": "写"}]},
        )
        assert response.status_code == 401


def test_cancelled_stream_bills_partial_usage_and_saves_no_cache(tmp_path: Path) -> None:
    app, client, stream = _build(tmp_path)
    stream.pieces = [f"字{i}" for i in range(60)]
    stream.piece_delay = 0.005
    with client:
        admin = _setup(client)
        channel = _create_channel(client, admin)
        writer = _granted_writer(client, admin, channel)
        service = app.state.central_model_service
        payload = AiGenerateRequest(messages=[{"role": "user", "content": "写"}], operation="draft")

        def run():
            return service.generate(
                writer["user"]["id"],
                payload,
                idempotency_key="cancel-key",
                sink=current_delta_sink(),
            )

        async def take_first_delta():
            generator = generation_events(run, heartbeat=1)
            first = await generator.__anext__()
            await generator.aclose()
            return first

        first = asyncio.run(take_first_delta())
        assert first.startswith("event: delta")

        rows = []
        deadline = time.time() + 5
        while time.time() < deadline:
            with app.state.central_db.read() as conn:
                rows = conn.execute("SELECT * FROM model_usage").fetchall()
                cached = conn.execute(
                    "SELECT COUNT(*) AS c FROM ai_generate_idempotency"
                ).fetchone()["c"]
            if rows:
                break
            time.sleep(0.02)
        assert len(rows) == 1
        row = rows[0]
        assert row["ok"] == 1
        assert row["error_code"] == "E_STREAM_CANCELLED"
        assert row["usage_reported"] == 0
        assert row["completion_tokens"] > 0
        assert row["cost"] > 0
        assert cached == 0  # nothing cached: a retry must not replay half an answer
        assert len(stream.calls) == 1


def test_client_gateway_streams_through_central_sse(tmp_path: Path) -> None:
    """Client mode: ModelGateway → CentralGatewayClient → central SSE route."""

    stream = FakeStreamTransport()
    central_app = create_app(
        app_mode="central",
        server_data_dir=tmp_path / "central",
        central_model_transport=lambda *a: (200, "{}"),
        central_model_stream_transport=stream,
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
    isolated_store = CredentialStore(tmp_path / "client-llm-config.json")
    client_app.state.credential_store = isolated_store
    client_app.state.model_gateway._credentials = isolated_store
    client = TestClient(client_app, base_url="http://127.0.0.1")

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
        writer = _create_user(central, admin_login)
        channel = _create_channel(central, admin_login)
        client.cookies.clear()
        login = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "writer", "password": "initial-pass-1"},
        )
        assert login.status_code == 200, login.text
        assert (
            client.post(
                "/api/v1/ai/service/request",
                headers=BOOTSTRAP_HEADERS,
                json={"channelId": channel["id"]},
            ).status_code
            == 200
        )
        assert (
            central.post(
                f"/api/central/admin/model-requests/{writer['id']}/{channel['id']}/approve",
                headers=_admin_headers(admin_login),
                json={"monthlyQuota": 5.0},
            ).status_code
            == 200
        )

        seen: list[str] = []
        gateway = client_app.state.model_gateway
        from app.user_context import reset_current_user_id, set_current_user_id

        user_ctx = set_current_user_id(writer["id"])
        try:
            with delta_sink(seen.append):
                response = gateway.generate(
                    LLMRequest(
                        messages=[{"role": "user", "content": "续写一段"}],
                        max_tokens=64,
                    )
                )
        finally:
            reset_current_user_id(user_ctx)
        assert seen == ["模型", "回复"]
        assert response.text == "模型回复"
        assert response.total_tokens == 7
        assert response.usage_reported is True
        assert response.model == "deepseek-chat"
        assert len(stream.calls) == 1

        usage = central.get(
            f"/api/central/admin/stats/usage?userId={writer['id']}",
            headers=_bearer(admin_login),
        ).json()["data"]
        assert usage["summary"]["calls"] == 1
        assert usage["summary"]["totalTokens"] == 7
        assert usage["summary"]["cost"] == 3.5
