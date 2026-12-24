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