"""Regression tests for P0/P1 central-service hardening."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app.bootstrap import create_app

ROOT = Path(__file__).resolve().parents[2]
SETUP_PAYLOAD = {
    "username": "author",
    "displayName": "石三",
    "password": "strong-pass-1",
}


class RecordingTransport:
    """Deterministic upstream transport with per-token cost control."""

    def __init__(self, prompt_tokens: int = 100, completion_tokens: int = 100):
        self.calls: list[dict] = []
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens

    def __call__(self, url: str, headers: dict, body: bytes, timeout: int):
        payload = json.loads(body.decode("utf-8"))
        self.calls.append({"url": url, "headers": headers, "body": payload})
        response = {
            "choices": [{"message": {"content": "模型回复"}, "finish_reason": "stop"}],
            "usage": {
                "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
            },
        }
        return 200, json.dumps(response, ensure_ascii=False)


def _central(
    tmp_path: Path,
    *,
    client: tuple[str, int] = ("testclient", 50000),
    setup_token: str = "",
    proxy_headers: bool = False,
    trusted_proxies: list[str] | None = None,
    transport=None,
) -> TestClient:
    app = create_app(
        app_mode="central",
        server_data_dir=tmp_path / "central",
        setup_token=setup_token,
        proxy_headers=proxy_headers,
        trusted_proxies=trusted_proxies,
        central_model_transport=transport,
    )
    return TestClient(app, client=client, base_url="http://127.0.0.1")


def _setup_admin(client: TestClient) -> dict:
    response = client.post("/api/central/auth/setup", json=SETUP_PAYLOAD)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _admin_headers(session: dict) -> dict:
    return {
        "Authorization": f"Bearer {session['token']}",
        "X-CSRF-Token": session["csrfToken"],
    }


def _bearer(session: dict) -> dict:
    return {"Authorization": f"Bearer {session['token']}"}


# --- P0-1: initial admin takeover and reverse-proxy trust ----------------


def test_setup_rejects_non_loopback_without_token(tmp_path: Path) -> None:
    with _central(tmp_path, client=("203.0.113.10", 5000)) as remote:
        blocked = remote.post("/api/central/auth/setup", json=SETUP_PAYLOAD)
        assert blocked.status_code == 403
        assert blocked.json()["code"] == "AUTH_SETUP_FORBIDDEN"
        assert remote.app.state.central_auth_service.has_admin() is False

    with _central(tmp_path, client=("127.0.0.1", 5000)) as local:
        ok = local.post("/api/central/auth/setup", json=SETUP_PAYLOAD)
        assert ok.status_code == 201, ok.text
        assert ok.json()["data"]["user"]["role"] == "admin"
        # Loopback HTTP has no Secure flag; HTTPS reverse-proxy case is tested below.
        assert "HttpOnly" in ok.headers.get("set-cookie", "")
        assert "Secure" not in ok.headers.get("set-cookie", "")
        # Setup is permanently closed after initialisation.
        again = local.post("/api/central/auth/setup", json=SETUP_PAYLOAD)
        assert again.status_code == 409


def test_setup_requires_token_when_configured(tmp_path: Path) -> None:
    with _central(tmp_path, setup_token="one-time-setup-secret") as client:
        missing = client.post("/api/central/auth/setup", json=SETUP_PAYLOAD)
        assert missing.status_code == 403
        wrong = client.post(
            "/api/central/auth/setup",
            json=SETUP_PAYLOAD,
            headers={"X-Setup-Token": "wrong"},
        )
        assert wrong.status_code == 403
        ok = client.post(
            "/api/central/auth/setup",
            json=SETUP_PAYLOAD,
            headers={"X-Setup-Token": "one-time-setup-secret"},
        )
        assert ok.status_code == 201, ok.text


def test_proxy_headers_only_trusted_with_secure_cookie_and_real_ip(tmp_path: Path) -> None:
    with _central(
        tmp_path,
        client=("127.0.0.1", 40000),
        setup_token="setup-token",
        proxy_headers=True,
    ) as client:
        proxied = client.post(
            "/api/central/auth/setup",
            json=SETUP_PAYLOAD,
            headers={
                "X-Setup-Token": "setup-token",
                "X-Forwarded-Proto": "https",
                "X-Forwarded-For": "203.0.113.7, 127.0.0.1",
            },
        )
        assert proxied.status_code == 201, proxied.text
        set_cookie = proxied.headers.get("set-cookie", "")
        assert "Secure" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "max-age=" in proxied.headers.get("strict-transport-security", "")

        failed = client.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "wrong-pass"},
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-For": "203.0.113.7, 127.0.0.1",
            },
        )
        assert failed.status_code == 401
        audit = client.app.state.central_auth_service.list_login_audit(limit=10)
        assert audit.items[0].ip == "203.0.113.7"

    # A direct untrusted connection must not be able to spoof forwarded headers.
    direct = tmp_path / "direct"
    with _central(direct, client=("198.51.100.9", 40001), proxy_headers=True) as client:
        try:
            client.post(
                "/api/central/auth/setup",
                json=SETUP_PAYLOAD,
                headers={
                    "X-Forwarded-Proto": "https",
                    "X-Forwarded-For": "127.0.0.1",
                },
            )
        except Exception:  # noqa: BLE001 - setup may be rejected before cookie
            pass
        # The audit service is uninitialised here; verify header parsing directly.
        from app.api_routes.central import _client_ip, _is_https

        from starlette.requests import Request

        scope = {
            "type": "http",
            "app": client.app,
            "client": ("198.51.100.9", 40001),
            "headers": [
                (b"x-forwarded-proto", b"https"),
                (b"x-forwarded-for", b"127.0.0.1"),
            ],
            "scheme": "http",
            "path": "/",
            "method": "POST",
            "query_string": b"",
            "server": ("127.0.0.1", 80),
            "root_path": "",
        }
        request = Request(scope)
        assert _client_ip(request) == "198.51.100.9"
        assert _is_https(request) is False


# --- P0-2: public repository secret hygiene ------------------------------


def test_gitignore_and_collab_doc_block_secret_commits() -> None:
    sensitive = [
        "central.db",
        "central.db.before-restore-20261224",
        "llm-config.json",
        "client_sessions.json",
        "client_stats_queue.json",
        "client_profile.json",
        "central.log",
    ]
    for name in sensitive:
        result = subprocess.run(
            ["git", "check-ignore", "-q", name],
            cwd=ROOT,
            check=False,
            capture_output=True,
        )
        assert result.returncode == 0, f"{name} is not ignored by .gitignore"
    collab = (ROOT / "多机协同与云电脑说明.md").read_text(encoding="utf-8")
    assert re.search(r"^\s*git add -A", collab, re.MULTILINE) is None
    assert "git add -u" in collab


# --- P1-2: rate-limit exactness and uniform auth failures ----------------


def test_login_rate_limit_by_ip_across_usernames(tmp_path: Path) -> None:
    with _central(tmp_path, client=("127.0.0.1", 50000), proxy_headers=True) as client:
        _setup_admin(client)
        for index in range(5):
            response = client.post(
                "/api/central/auth/login",
                json={"username": f"ghost{index}", "password": "wrong-pass"},
                headers={"X-Forwarded-For": "203.0.113.20"},
            )
            assert response.status_code == 401
        limited = client.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
            headers={"X-Forwarded-For": "203.0.113.20"},
        )
        assert limited.status_code == 429
        assert limited.json()["code"] == "AUTH_RATE_LIMITED"
        # Other IPs remain unaffected.
        other = client.post(
            "/api/central/auth/login",
            json={"username": "author", "password": "strong-pass-1"},
            headers={"X-Forwarded-For": "203.0.113.21"},
        )
        assert other.status_code == 200


def test_registration_and_setup_rate_limits(tmp_path: Path) -> None:
    with _central(tmp_path, setup_token="setup-token") as client:
        for _ in range(5):
            bad = client.post(
                "/api/central/auth/setup",
                json=SETUP_PAYLOAD,
                headers={"X-Setup-Token": "wrong"},
            )
            assert bad.status_code == 403
        limited = client.post(
            "/api/central/auth/setup",
            json=SETUP_PAYLOAD,
            headers={"X-Setup-Token": "setup-token"},
        )
        assert limited.status_code == 429
        assert limited.json()["code"] == "AUTH_SETUP_RATE_LIMITED"

    with _central(tmp_path / "register") as client:
        admin = client.post("/api/central/auth/setup", json=SETUP_PAYLOAD).json()["data"]
        for index in range(5):
            bad = client.post(
                "/api/central/auth/register",
                json={
                    "username": f"user{index}",
                    "displayName": "测试",
                    "password": "pass-12345",
                    "inviteCode": "INVALID1",
                },
            )
            assert bad.status_code == 422
        invite = client.post(
            "/api/central/admin/invitations",
            headers=_admin_headers(admin),
            json={"maxUses": 1},
        ).json()["data"]
        limited = client.post(
            "/api/central/auth/register",
            json={
                "username": "latecomer",
                "displayName": "测试",
                "password": "pass-12345",
                "inviteCode": invite["code"],
            },
        )
        assert limited.status_code == 429
        assert limited.json()["code"] == "AUTH_REGISTRATION_RATE_LIMITED"


def test_disabled_account_login_is_uniform_but_audited(tmp_path: Path) -> None:
    with _central(tmp_path) as client:
        admin = client.post("/api/central/auth/setup", json=SETUP_PAYLOAD).json()["data"]
        created = client.post(
            "/api/central/admin/users",
            headers=_admin_headers(admin),
            json={
                "username": "writer",
                "displayName": "写手",
                "password": "writer-pass-1",
                "role": "user",
            },
        ).json()["data"]
        assert client.patch(
            f"/api/central/admin/users/{created['id']}",
            headers=_admin_headers(admin),
            json={"status": "disabled"},
        ).status_code == 200
        disabled = client.post(
            "/api/central/auth/login",
            json={"username": "writer", "password": "writer-pass-1"},
        )
        unknown = client.post(
            "/api/central/auth/login",
            json={"username": "nosuchuser", "password": "writer-pass-1"},
        )
        assert disabled.status_code == unknown.status_code == 401
        assert disabled.json()["code"] == unknown.json()["code"] == "AUTH_INVALID_CREDENTIALS"
        audit = client.app.state.central_auth_service.list_login_audit(limit=10)
        assert audit.items[0].reason == "bad_credentials"
        assert audit.items[1].reason == "disabled"


# --- P1-3 / P1-4: explicit channels, user quota and gateway idempotency ---


def test_stable_default_channel_and_explicit_channel_id(tmp_path: Path) -> None:
    transport = RecordingTransport()
    with _central(tmp_path, transport=transport) as client:
        admin = client.post("/api/central/auth/setup", json=SETUP_PAYLOAD).json()["data"]
        user = client.post(
            "/api/central/admin/users",
            headers=_admin_headers(admin),
            json={
                "username": "writer",
                "displayName": "写手",
                "password": "writer-pass-1",
                "role": "user",
            },
        ).json()["data"]
        first = client.post(
            "/api/central/admin/models",
            headers=_admin_headers(admin),
            json={
                "name": "通道甲", "provider": "deepseek", "baseUrl": "https://a.example/v1",
                "model": "model-a", "apiKey": "sk-a", "active": True,
                "priceIn": 0, "priceOut": 0,
            },
        ).json()["data"]
        second = client.post(
            "/api/central/admin/models",
            headers=_admin_headers(admin),
            json={
                "name": "通道乙", "provider": "deepseek", "baseUrl": "https://b.example/v1",
                "model": "model-b", "apiKey": "sk-b", "active": True,
                "priceIn": 0, "priceOut": 0,
            },
        ).json()["data"]
        for channel in (first, second):
            assert client.post(
                f"/api/central/admin/model-requests/{user['id']}/{channel['id']}/approve",
                headers=_admin_headers(admin),
                json={"monthlyQuota": 100},
            ).status_code == 200
        writer = client.post(
            "/api/central/auth/login",
            json={"username": "writer", "password": "writer-pass-1"},
        ).json()["data"]
        headers = {**_admin_headers(writer), "Idempotency-Key": "k-default"}
        default = client.post(
            "/api/central/ai/generate",
            headers=headers,
            json={"messages": [{"role": "user", "content": "写一段"}]},
        )
        assert default.status_code == 200, default.text
        assert default.json()["data"]["channelId"] == first["id"]

        # Editing the second channel must not silently change the default.
        assert client.patch(
            f"/api/central/admin/models/{second['id']}",
            headers=_admin_headers(admin),
            json={"name": "通道乙改名"},
        ).status_code == 200
        still_default = client.post(
            "/api/central/ai/generate",
            headers={**headers, "Idempotency-Key": "k-default-2"},
            json={"messages": [{"role": "user", "content": "写一段"}]},
        )
        assert still_default.json()["data"]["channelId"] == first["id"]

        assert client.patch(
            f"/api/central/admin/models/{first['id']}",
            headers=_admin_headers(admin),
            json={"active": False},
        ).status_code == 200
        fallback = client.post(
            "/api/central/ai/generate",
            headers={**headers, "Idempotency-Key": "k-default-active"},
            json={"messages": [{"role": "user", "content": "写一段"}]},
        )
        assert fallback.status_code == 200, fallback.text
        assert fallback.json()["data"]["channelId"] == second["id"]

        assert client.patch(
            f"/api/central/admin/models/{first['id']}",
            headers=_admin_headers(admin),
            json={"active": True},
        ).status_code == 200
        assert client.post(
            f"/api/central/admin/model-requests/{user['id']}/{first['id']}/approve",
            headers=_admin_headers(admin),
            json={"monthlyQuota": 200},
        ).status_code == 200
        stable_after_grant_update = client.post(
            "/api/central/ai/generate",
            headers={**headers, "Idempotency-Key": "k-default-grant-update"},
            json={"messages": [{"role": "user", "content": "写一段"}]},
        )
        assert stable_after_grant_update.json()["data"]["channelId"] == first["id"]

        explicit = client.post(
            "/api/central/ai/generate",
            headers={**headers, "Idempotency-Key": "k-explicit"},
            json={
                "messages": [{"role": "user", "content": "写一段"}],
                "channelId": second["id"],
            },
        )
        assert explicit.status_code == 200, explicit.text
        assert explicit.json()["data"]["channelId"] == second["id"]
        assert transport.calls[-1]["url"].startswith("https://b.example/v1")


def test_gateway_idempotency_replays_without_double_billing(tmp_path: Path) -> None:
    transport = RecordingTransport()
    with _central(tmp_path, transport=transport) as client:
        admin = client.post("/api/central/auth/setup", json=SETUP_PAYLOAD).json()["data"]
        channel = client.post(
            "/api/central/admin/models",
            headers=_admin_headers(admin),
            json={
                "name": "共享通道", "provider": "deepseek", "baseUrl": "https://api.example/v1",
                "model": "deepseek-chat", "apiKey": "sk-test", "active": True,
                "priceIn": 10, "priceOut": 10,
            },
        ).json()["data"]
        assert client.post(
            f"/api/central/admin/model-requests/{admin['user']['id']}/{channel['id']}/approve",
            headers=_admin_headers(admin),
            json={"monthlyQuota": 100},
        ).status_code == 200
        headers = {**_admin_headers(admin), "Idempotency-Key": "retry-key-1"}
        body = {"messages": [{"role": "user", "content": "重试测试"}]}
        first = client.post("/api/central/ai/generate", headers=headers, json=body)
        replay = client.post("/api/central/ai/generate", headers=headers, json=body)
        assert first.status_code == replay.status_code == 200
        assert replay.json() == first.json()
        assert len(transport.calls) == 1
        with client.app.state.central_db.write() as conn:
            conn.execute(
                "UPDATE ai_generate_idempotency SET created_at = ?",
                ("2000-01-01T00:00:00+00:00",),
            )
        expired = client.post("/api/central/ai/generate", headers=headers, json=body)
        assert expired.status_code == 200, expired.text
        assert len(transport.calls) == 2
        usage = client.get(
            "/api/central/admin/stats/usage", headers=_admin_headers(admin)
        ).json()["data"]
        assert usage["summary"]["calls"] == 2

        conflict = client.post(
            "/api/central/ai/generate",
            headers=headers,
            json={"messages": [{"role": "user", "content": "不同内容"}]},
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"


def test_user_level_monthly_quota_caps_multiple_channels(tmp_path: Path) -> None:
    # 100 prompt + 100 completion tokens at 500/M = ¥0.1 per call.
    transport = RecordingTransport()
    with _central(tmp_path, transport=transport) as client:
        admin = client.post("/api/central/auth/setup", json=SETUP_PAYLOAD).json()["data"]
        channels = []
        for name in ("甲", "乙", "丙"):
            channels.append(
                client.post(
                    "/api/central/admin/models",
                    headers=_admin_headers(admin),
                    json={
                        "name": name, "provider": "deepseek", "baseUrl": "https://api.example/v1",
                        "model": "deepseek-chat", "apiKey": "sk-test", "active": True,
                        "priceIn": 500, "priceOut": 500,
                    },
                ).json()["data"]
            )
        # Each channel allows ¥0.25, but the explicit user-level cap is ¥0.25.
        for channel in channels:
            assert client.post(
                f"/api/central/admin/model-requests/{admin['user']['id']}/{channel['id']}/approve",
                headers=_admin_headers(admin),
                json={"monthlyQuota": 0.25},
            ).status_code == 200
        assert client.app.state.central_model_service.set_user_monthly_quota(0.25) == 0.25
        for index, channel in enumerate(channels):
            response = client.post(
                "/api/central/ai/generate",
                headers={
                    **_admin_headers(admin),
                    "Idempotency-Key": f"user-quota-{index}",
                },
                json={
                    "messages": [{"role": "user", "content": "调用"}],
                    "channelId": channel["id"],
                },
            )
            assert response.status_code == 200, response.text
        # Every channel still has ¥0.15 of its own quota, but the user cap is exhausted.
        fourth = client.post(
            "/api/central/ai/generate",
            headers={**_admin_headers(admin), "Idempotency-Key": "user-quota-over"},
            json={
                "messages": [{"role": "user", "content": "超额调用"}],
                "channelId": channels[0]["id"],
            },
        )
        assert fourth.status_code == 429
        assert fourth.json()["code"] == "MODEL_QUOTA_EXCEEDED"
        assert "总额度" in fourth.json()["message"]
