"""Regression tests for P2 hardening items."""

from __future__ import annotations

import csv
import io
import json
import os
import stat
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.bootstrap as bootstrap_module
import app.desktop as desktop
from app.bootstrap import create_app
from app.contracts.central_models import AiGenerateRequest
from app.models import BusinessRuleError
from app.upstream_guard import validate_upstream_url
from app.use_cases.client_auth import OFFLINE_GRACE_SECONDS, _iso, _utc_now
from tests.integration.test_central_security_p0p1 import RecordingTransport, _admin_headers

ROOT = Path(__file__).resolve().parents[2]
SETUP_PAYLOAD = {
    "username": "author",
    "displayName": "石三",
    "password": "strong-pass-1",
}


def _central(tmp_path: Path, **kwargs):
    return create_app(app_mode="central", server_data_dir=tmp_path / "central", **kwargs)


def _setup_admin(client: TestClient) -> dict:
    response = client.post("/api/central/auth/setup", json=SETUP_PAYLOAD)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _create_active_channel(
    client: TestClient,
    admin: dict,
    *,
    name: str = "共享通道",
    model: str = "deepseek-chat",
    base_url: str = "https://api.example.test/v1",
    price_in: float = 500,
    price_out: float = 500,
) -> dict:
    channel = client.post(
        "/api/central/admin/models",
        headers=_admin_headers(admin),
        json={
            "name": name, "provider": "deepseek", "baseUrl": base_url,
            "model": model, "apiKey": "sk-test", "active": True,
            "priceIn": price_in, "priceOut": price_out,
        },
    )
    assert channel.status_code == 201, channel.text
    return channel.json()["data"]


def _approve(client: TestClient, admin: dict, channel_id: str, **payload) -> dict:
    response = client.post(
        f"/api/central/admin/model-requests/{admin['user']['id']}/{channel_id}/approve",
        headers=_admin_headers(admin),
        json=payload,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


# --- P2-1: CSV formula injection ----------------------------------------


def test_usage_csv_neutralizes_formula_cells(tmp_path: Path) -> None:
    transport = RecordingTransport(prompt_tokens=100, completion_tokens=100)
    with TestClient(_central(tmp_path, central_model_transport=transport),
                    base_url="http://127.0.0.1") as client:
        admin = _setup_admin(client)
        display_name = '=HYPERLINK("http://evil","点我")'
        assert client.patch(
            f"/api/central/admin/users/{admin['user']['id']}",
            headers=_admin_headers(admin),
            json={"displayName": display_name},
        ).status_code == 200
        channel = _create_active_channel(
            client, admin, name="+cmd|'/c calc'!A0", model="@SUM(1+1)"
        )
        _approve(client, admin, channel["id"], monthlyQuota=None)

        result = client.app.state.central_model_service.generate(
            admin["user"]["id"],
            AiGenerateRequest(
                messages=[{"role": "user", "content": "写一段"}],
                operation="-2+3",
            ),
            idempotency_key="csv-injection",
        )
        assert result.ok if hasattr(result, "ok") else True
        csv_text = client.app.state.central_model_service.usage_csv()
        rows = list(csv.reader(io.StringIO(csv_text.lstrip("\ufeff"))))
        assert rows[0][0] == "时间"
        assert len(rows) == 2
        row = rows[1]
        assert row[1] == "'" + display_name
        assert row[3] == "'+cmd|'/c calc'!A0"
        assert row[4] == "'@SUM(1+1)"
        assert row[5] == "'-2+3"
        assert row[6] == "100"  # numeric cells stay clean
        assert row[7] == "100"
        assert row[8] == "200"


# --- P2-2: upstream SSRF guard ------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://api.deepseek.com/v1",
        "https://api.example.test/v1",
        "http://127.0.0.1:11434/v1",
        "http://localhost:11434/v1",
        "http://[::1]:11434/v1",
    ],
)
def test_upstream_guard_allows_public_https_and_explicit_loopback(url: str) -> None:
    assert validate_upstream_url(url) == url.rstrip("/")


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data",
        "https://169.254.169.254/v1",
        "https://10.0.0.5/v1",
        "https://192.168.1.10/v1",
        "https://[fe80::1]/v1",
        "https://metadata.google.internal/v1",
        "https://model.internal/v1",
        "http://api.example.test/v1",
        "https://user:pass@api.example.test/v1",
        "file:///etc/passwd",
    ],
)
def test_upstream_guard_blocks_private_metadata_and_insecure_urls(url: str) -> None:
    with pytest.raises(BusinessRuleError):
        validate_upstream_url(url)


def test_upstream_guard_checks_dns_resolution(monkeypatch) -> None:
    import socket

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))],
    )
    with pytest.raises(BusinessRuleError):
        validate_upstream_url("https://rebind.example.test/v1")


def test_central_channel_create_rejects_metadata_url(tmp_path: Path) -> None:
    with TestClient(_central(tmp_path), base_url="http://127.0.0.1") as client:
        admin = _setup_admin(client)
        response = client.post(
            "/api/central/admin/models",
            headers=_admin_headers(admin),
            json={
                "name": "坏通道", "provider": "compatible",
                "baseUrl": "http://169.254.169.254/latest/meta-data",
                "model": "m", "apiKey": "sk-test", "active": True,
            },
        )
        assert response.status_code == 422
        assert "内网" in response.json()["message"] or "HTTPS" in response.json()["message"]


def test_default_transports_disable_redirects() -> None:
    import app.central_client as central_client
    from app.upstream_guard import NoRedirectHandler

    assert NoRedirectHandler().redirect_request(
        None, None, 302, "Found", {}, "https://evil.test"
    ) is None
    # Both transports share the handler; the central client must not fall back to
    # the default redirecting urlopen.
    assert any(
        isinstance(handler, NoRedirectHandler)
        for handler in central_client._OPENER.handlers
    )


# --- P2-3: admin console SSO ticket -------------------------------------


def test_admin_ticket_exchange_is_single_use_and_admin_only(tmp_path: Path) -> None:
    with TestClient(_central(tmp_path), base_url="http://127.0.0.1") as client:
        admin = _setup_admin(client)
        # Non-admin cannot mint a ticket.
        user = client.post(
            "/api/central/admin/users",
            headers=_admin_headers(admin),
            json={"username": "writer1", "displayName": "作者一", "password": "strong-pass-2"},
        ).json()["data"]
        user_session = client.post(
            "/api/central/auth/login",
            json={"username": "writer1", "password": "strong-pass-2"},
        ).json()["data"]
        denied = client.post(
            "/api/central/auth/admin-ticket", headers=_admin_headers(user_session)
        )
        assert denied.status_code == 403

        ticket_response = client.post(
            "/api/central/auth/admin-ticket", headers=_admin_headers(admin)
        )
        assert ticket_response.status_code == 200
        ticket = ticket_response.json()["data"]["ticket"]
        assert ticket

        exchanged = client.post(
            "/api/central/auth/admin-ticket/exchange", json={"ticket": ticket}
        )
        assert exchanged.status_code == 200, exchanged.text
        session = exchanged.json()["data"]
        assert session["user"]["role"] == "admin"
        assert session["user"]["id"] == admin["user"]["id"]
        assert "Secure" not in exchanged.headers.get("set-cookie", "")
        assert "shimo_session=" in exchanged.headers.get("set-cookie", "")

        # Replay fails; admin API works with the exchanged session.
        replay = client.post(
            "/api/central/auth/admin-ticket/exchange", json={"ticket": ticket}
        )
        assert replay.status_code == 401
        overview = client.get(
            "/api/central/admin/stats/overview", headers=_admin_headers(session)
        )
        assert overview.status_code == 200


def test_client_admin_ticket_endpoint_proxies_central(tmp_path: Path) -> None:
    from tests.integration.test_client_auth import BOOTSTRAP_HEADERS, _build_clients

    central, client = _build_clients(tmp_path)
    with central, client:
        session = _setup_admin(central)
        local_session = client.post(
            "/api/auth/login",
            headers=BOOTSTRAP_HEADERS,
            json={"username": "author", "password": "strong-pass-1"},
        )
        assert local_session.status_code == 200
        response = client.post("/api/auth/admin-ticket", headers=BOOTSTRAP_HEADERS)
        assert response.status_code == 200, response.text
        ticket = response.json()["data"]["ticket"]
        exchanged = central.post(
            "/api/central/auth/admin-ticket/exchange", json={"ticket": ticket}
        )
        assert exchanged.status_code == 200
        assert exchanged.json()["data"]["user"]["role"] == "admin"
        assert session["user"]["id"] == exchanged.json()["data"]["user"]["id"]


# --- P2-4: offline grace and private session file -----------------------


def test_offline_grace_invalidates_stale_session_and_hardens_file(monkeypatch, tmp_path: Path) -> None:
    from app.use_cases.client_auth import ClientSessionService

    class UnreachableClient:
        def me(self, token):
            raise OSError("network down")

    service = ClientSessionService(tmp_path / "data", "http://central.test", client=UnreachableClient())
    local_token, record = service._create_local_session({
        "token": "central-token", "csrfToken": "csrf",
        "expiresAt": _iso(_utc_now() + timedelta(days=7)),
        "user": {"id": "u-1", "username": "author"},
    })
    assert service.offline_grace_seconds == OFFLINE_GRACE_SECONDS
    assert service.resolve_checked(local_token)["user"]["id"] == "u-1"
    if os.name != "nt":
        mode = stat.S_IMODE(service.sessions_path.stat().st_mode)
        assert mode & 0o077 == 0

    raw = json.loads(service.sessions_path.read_text("utf-8"))
    key = next(iter(raw["sessions"]))
    raw["sessions"][key]["lastOnlineAt"] = _iso(
        _utc_now() - timedelta(seconds=OFFLINE_GRACE_SECONDS + 60)
    )
    service.sessions_path.write_text(json.dumps(raw), "utf-8")

    assert service.resolve_checked(local_token) is None
    assert service.resolve(local_token) is None


# --- P2-5 / P2-6: desktop interpreter and bootstrap import side effect ---


def test_central_interpreter_resolves_override_and_packaged_exe(monkeypatch, tmp_path: Path) -> None:
    venv_python = tmp_path / ".venv" / "Scripts" / "python.exe"
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("", encoding="utf-8")
    monkeypatch.delenv("SHIMO_CENTRAL_PYTHON", raising=False)
    monkeypatch.setattr(desktop.sys, "executable", str(tmp_path / "ShimoWorkbench.exe"))
    monkeypatch.setattr(desktop, "PROJECT_ROOT", tmp_path)
    assert desktop._central_interpreter() == venv_python

    monkeypatch.setenv("SHIMO_CENTRAL_PYTHON", str(venv_python))
    assert desktop._central_interpreter() == venv_python
    monkeypatch.setenv("SHIMO_CENTRAL_PYTHON", str(tmp_path / "missing.exe"))
    assert desktop._central_interpreter() is None


def test_importing_bootstrap_has_no_app_construction_side_effect() -> None:
    code = (
        "import app.bootstrap as b; "
        "assert 'app' not in vars(b); "
        "from fastapi import FastAPI; "
        "assert isinstance(getattr(b, 'app'), FastAPI)"
    )
    env = dict(os.environ, APP_MODE="client")
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


# --- P2-7: setup audit IP ------------------------------------------------


def test_setup_audit_records_trusted_forwarded_ip(tmp_path: Path) -> None:
    with TestClient(
        _central(tmp_path, proxy_headers=True, trusted_proxies=["127.0.0.1/32"],
                 setup_token="setup-secret"),
        client=("127.0.0.1", 50000),
        base_url="http://127.0.0.1",
    ) as client:
        response = client.post(
            "/api/central/auth/setup",
            json=SETUP_PAYLOAD,
            headers={"X-Forwarded-For": "203.0.113.44", "X-Setup-Token": "setup-secret"},
        )
        assert response.status_code == 201, response.text
        audit = client.app.state.central_auth_service.list_login_audit(limit=10)
        assert audit.items[0].reason == "setup"
        assert audit.items[0].ip == "203.0.113.44"


# --- P2-8: prepaid balance deduction ------------------------------------


def test_prepaid_balance_is_deducted_and_blocks_when_exhausted(tmp_path: Path) -> None:
    # 100 prompt + 100 completion tokens at 500 CNY/M = ¥0.1 per call.
    transport = RecordingTransport(prompt_tokens=100, completion_tokens=100)
    with TestClient(
        _central(tmp_path, central_model_transport=transport),
        base_url="http://127.0.0.1",
    ) as client:
        admin = _setup_admin(client)
        channel = _create_active_channel(client, admin, price_in=500, price_out=500)
        grant = _approve(client, admin, channel["id"], monthlyQuota=None, balance=0.15)
        assert grant["balance"] == 0.15

        service = client.app.state.central_model_service
        first = client.post(
            "/api/central/ai/generate",
            headers={**_admin_headers(admin), "Idempotency-Key": "balance-1"},
            json={"messages": [{"role": "user", "content": "第一次"}], "channelId": channel["id"]},
        )
        assert first.status_code == 200, first.text
        grants = service.list_grants(user_id=admin["user"]["id"])
        assert grants[0].balance == pytest.approx(0.05)

        second = client.post(
            "/api/central/ai/generate",
            headers={**_admin_headers(admin), "Idempotency-Key": "balance-2"},
            json={"messages": [{"role": "user", "content": "第二次"}], "channelId": channel["id"]},
        )
        assert second.status_code == 200, second.text
        grants = service.list_grants(user_id=admin["user"]["id"])
        assert grants[0].balance == 0.0

        third = client.post(
            "/api/central/ai/generate",
            headers={**_admin_headers(admin), "Idempotency-Key": "balance-3"},
            json={"messages": [{"role": "user", "content": "第三次"}], "channelId": channel["id"]},
        )
        assert third.status_code == 429
        assert third.json()["code"] == "MODEL_BALANCE_EXCEEDED"
