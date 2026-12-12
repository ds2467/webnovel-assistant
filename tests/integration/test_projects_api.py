from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import create_app

from app.storage.paths import AuthorizationError
from tests.conftest import create_project


def test_create_project_valid_request_returns_uuid_and_201(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project = create_project(client, auth_headers, tmp_path / "作品1")

    assert project["projectId"]
    assert project["schemaVersion"] == 2
    assert (tmp_path / "作品1" / "project.json").is_file()
    assert (tmp_path / "作品1" / ".recovery").is_dir()


def test_create_project_missing_token_returns_401(tmp_path: Path):
    app = create_app(startup_token="required", csrf_token="csrf")
    with TestClient(app, base_url="http://127.0.0.1") as anonymous_client:
        response = anonymous_client.post(
            "/api/v1/projects",
            json={"root": str(tmp_path / "作品"), "name": "作品", "platform": "番茄"},
        )

    assert response.status_code == 401
    assert response.json()["code"] == "SESSION_UNAUTHENTICATED"


def test_open_existing_project_reopen_returns_same_project_id(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    root = tmp_path / "作品1"
    first = create_project(client, auth_headers, root)
    second = create_project(client, auth_headers, root)

    assert second["projectId"] == first["projectId"]


def test_project_discovery_rebuilds_registered_roots_after_restart(
    auth_headers: dict[str, str], tmp_path: Path
):
    """Restore the project list from selected roots while project.json stays authoritative."""

    registry = tmp_path / "应用缓存" / "projects.json"
    root = tmp_path / "作品"
    first_app = create_app(
        startup_token="test-startup-token",
        csrf_token="test-csrf-token",
        project_registry_path=registry,
    )
    with TestClient(first_app, base_url="http://127.0.0.1") as first_client:
        created = create_project(first_client, auth_headers, root)

    second_app = create_app(
        startup_token="test-startup-token",
        csrf_token="test-csrf-token",
        project_registry_path=registry,
    )
    with TestClient(second_app, base_url="http://127.0.0.1") as second_client:
        response = second_client.get("/api/v1/projects", headers=auth_headers)

    assert response.status_code == 200, response.text
    projects = response.json()["data"]
    assert len(projects) == 1
    assert projects[0]["projectId"] == created["projectId"]
    assert projects[0]["name"] == created["name"]
    assert projects[0]["root"] == str(root.resolve())


def test_switch_project_old_page_token_returns_403(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    first = create_project(client, auth_headers, tmp_path / "作品1")
    second = create_project(client, auth_headers, tmp_path / "作品2")
    first_session = client.post(
        f"/api/v1/projects/{first['projectId']}/sessions", headers=auth_headers
    ).json()["data"]
    client.post(f"/api/v1/projects/{second['projectId']}/sessions", headers=auth_headers)

    with pytest.raises(AuthorizationError) as error:
        client.app.state.project_service.context_for(first["projectId"], first_session["pageToken"])

    assert error.value.status_code == 403
