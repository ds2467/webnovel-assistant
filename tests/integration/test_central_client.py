"""Real HTTP smoke test for the stdlib central client (phase 1)."""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from app.bootstrap import create_app
from app.central_client import CentralClient
from app.models import WorkbenchError


def test_central_client_talks_to_real_central_http_service(tmp_path: Path) -> None:
    app = create_app(app_mode="central", server_data_dir=tmp_path / "central")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(32)
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [listener]}, daemon=True
    )
    thread.start()
    try:
        deadline = time.time() + 10
        while not server.started and time.time() < deadline:
            time.sleep(0.05)
        assert server.started, "central test server did not start"
        client = CentralClient(f"http://127.0.0.1:{port}", timeout=5)
        assert client.config() == {"initialized": False, "registrationMode": "invite", "setupAllowed": True}

        session = client.setup(
            {"username": "author", "displayName": "石三", "password": "strong-pass-1"}
        )
        assert session["user"]["role"] == "admin"
        me = client.me(session["token"])
        assert me["username"] == "author"

        with pytest.raises(WorkbenchError) as bad_login:
            client.login({"username": "author", "password": "wrong-pass-1"})
        assert bad_login.value.code == "AUTH_INVALID_CREDENTIALS"
        assert bad_login.value.status_code == 401

        client.logout(session["token"], session["csrfToken"])
        with pytest.raises(WorkbenchError) as expired:
            client.me(session["token"])
        assert expired.value.status_code == 401
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()


class _SlowStreamTransport:
    """Real-time SSE upstream: each piece is emitted with a small delay."""

    def __init__(self, pieces: list[str], delay: float = 0.03):
        self.pieces = pieces
        self.delay = delay
        self.calls = 0

    def __call__(self, url, headers, body, timeout, on_data):
        import json as _json

        self.calls += 1
        for piece in self.pieces:
            time.sleep(self.delay)
            on_data(_json.dumps({"choices": [{"delta": {"content": piece}}]}, ensure_ascii=False))
        on_data(_json.dumps({"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 4}}))
        on_data("[DONE]")
        return 200


def _admin_post(client: CentralClient, session: dict, path: str, payload: dict) -> dict:
    return client._request(
        "POST", path, payload, token=session["token"], csrf=session["csrfToken"]
    ) or {}


def test_central_client_streams_sse_over_real_http_and_cancels(tmp_path: Path) -> None:
    from app.streaming import StreamCancelled

    pieces = ["一", "二", "三", "四", "五", "六"]
    upstream = _SlowStreamTransport(pieces, delay=0.03)
    app = create_app(
        app_mode="central",
        server_data_dir=tmp_path / "central",
        central_model_stream_transport=upstream,
    )
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(32)
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.time() + 10
        while not server.started and time.time() < deadline:
            time.sleep(0.05)
        assert server.started
        client = CentralClient(f"http://127.0.0.1:{port}", timeout=10)
        session = client.setup(
            {"username": "author", "displayName": "石三", "password": "strong-pass-1"}
        )
        channel = _admin_post(client, session, "/api/central/admin/models", {
            "name": "SSE 通道",
            "provider": "deepseek",
            "baseUrl": "https://api.example.test/v1",
            "model": "deepseek-chat",
            "apiKey": "sk-sse-secret-9999",
            "active": True,
            "priceIn": 100000,
            "priceOut": 200000,
        })
        user_id = session["user"]["id"]
        granted = _admin_post(
            client, session,
            f"/api/central/admin/model-requests/{user_id}/{channel['id']}/approve",
            {"monthlyQuota": 2.0},
        )
        assert granted["status"] == "active"

        # 1) Normal stream: deltas arrive incrementally, result matches.
        seen: list[str] = []
        stamps: list[float] = []

        def on_delta(text: str) -> None:
            seen.append(text)
            stamps.append(time.monotonic())

        result = client.ai_generate_stream(
            session["token"], session["csrfToken"],
            {"messages": [{"role": "user", "content": "写"}], "operation": "draft"},
            on_delta, idempotency_key="sse-real-1",
        )
        assert seen == pieces
        assert result["text"] == "".join(pieces)
        assert result["totalTokens"] == 7
        assert result["usageReported"] is True
        # Incremental delivery: the first delta is observed well before the last.
        assert stamps[-1] - stamps[0] >= 0.08
        assert upstream.calls == 1

        # 2) Disconnect mid-stream: client raises, server cancels and bills part.
        def cancel_after_two(text: str) -> None:
            seen.append(text)
            if len(seen) == 2:
                raise StreamCancelled()

        seen.clear()
        with pytest.raises(StreamCancelled):
            client.ai_generate_stream(
                session["token"], session["csrfToken"],
                {"messages": [{"role": "user", "content": "写"}], "operation": "draft"},
                cancel_after_two, idempotency_key="sse-real-cancel",
            )

        rows = []
        wait_until = time.time() + 5
        while time.time() < wait_until:
            with app.state.central_db.read() as conn:
                rows = conn.execute(
                    "SELECT ok, error_code, total_tokens, cost, usage_reported FROM model_usage ORDER BY id"
                ).fetchall()
            if len(rows) >= 2:
                break
            time.sleep(0.05)
        assert len(rows) == 2
        cancelled_row = rows[1]
        assert cancelled_row["ok"] == 1
        assert cancelled_row["error_code"] == "E_STREAM_CANCELLED"
        assert cancelled_row["usage_reported"] == 0
        assert cancelled_row["total_tokens"] > 0
        assert cancelled_row["cost"] > 0

        # 3) Quota exhaustion surfaces as a typed WorkbenchError from the SSE error frame.
        for _ in range(4):
            try:
                client.ai_generate_stream(
                    session["token"], session["csrfToken"],
                    {"messages": [{"role": "user", "content": "写"}]},
                    lambda _text: None,
                )
            except WorkbenchError as exc:
                assert exc.code == "MODEL_QUOTA_EXCEEDED"
                assert exc.status_code == 429
                break
        else:  # pragma: no cover
            pytest.fail("quota was never exhausted")
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()