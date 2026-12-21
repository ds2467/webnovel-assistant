from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import create_app


STARTUP_TOKEN = "test-startup-token"
CSRF_TOKEN = "test-csrf-token"


@pytest.fixture(autouse=True)
def _isolate_idempotency_store(tmp_path: Path):
    """Keep durable idempotency results out of the real app data directory.

    Importing ``app.bootstrap`` builds the module-level ``app`` against the
    default LOCALAPPDATA path; every test gets a throwaway store instead unless
    ``client`` explicitly mounts one under ``tmp_path / "app-data"``.
    """

    from app.storage.idempotency import IdempotencyStore
    from app.use_cases.execution import configure_default_idempotency_store

    configure_default_idempotency_store(IdempotencyStore(tmp_path / "isolated-idempotency"))
    try:
        yield
    finally:
        configure_default_idempotency_store(None)


@pytest.fixture()
def client(tmp_path: Path):
    app = create_app(
        startup_token=STARTUP_TOKEN,
        csrf_token=CSRF_TOKEN,
        app_data_dir=tmp_path / "app-data",
    )
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


@pytest.fixture()
def auth_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {STARTUP_TOKEN}",
        "X-CSRF-Token": CSRF_TOKEN,
    }


def create_project(
    client: TestClient,
    headers: dict[str, str],
    root: Path,
    name: str = "测试作品",
) -> dict:
    response = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"root": str(root), "name": name, "platform": "番茄"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]
