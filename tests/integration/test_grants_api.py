"""HTTP coverage for issuing one-time write grants before target operations."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient

from app.models import GrantKind
from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_versions_api import edit_and_save


def issue_grant(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    kind: str,
    root: Path,
):
    return client.post(
        f"/api/v1/projects/{project_id}/grants",
        headers=headers,
        json={"kind": kind, "root": str(root)},
    )


def test_issue_export_grant_enables_http_export(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    edit_and_save(
        client, headers, project["projectId"], chapter["id"], chapter["fileHash"],
        0, "正文", 0, 0, "save-grant",
    )
    destination = tmp_path / "导出" / "作品.md"

    grant_response = issue_grant(
        client, headers, project["projectId"], "export", destination.parent
    )
    assert grant_response.status_code == 201, grant_response.text
    token = grant_response.json()["data"]["token"]
    assert token

    exported = client.post(
        f"/api/v1/projects/{project['projectId']}/exports",
        headers={**headers, "Idempotency-Key": "export-via-grant"},
        json={
            "chapterIds": [chapter["id"]],
            "destination": str(destination),
            "oneTimeGrant": token,
        },
    )

    assert exported.status_code == 201, exported.text
    assert "正文" in destination.read_text("utf-8")


def test_grant_without_csrf_is_rejected(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    without_csrf = {k: v for k, v in headers.items() if k != "X-CSRF-Token"}

    response = issue_grant(
        client, without_csrf, project["projectId"], "export", tmp_path / "导出"
    )

    assert response.status_code == 401


def test_grant_unknown_kind_fails_validation(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")

    response = issue_grant(
        client, headers, project["projectId"], "project", tmp_path / "导出"
    )

    assert response.status_code == 400


def test_grant_file_root_is_rejected(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    file_root = tmp_path / "不是目录.txt"
    file_root.write_text("blocked", encoding="utf-8")

    response = issue_grant(client, headers, project["projectId"], "export", file_root)

    assert response.status_code == 403


def test_revoked_grant_returns_204_then_cannot_authorize_export(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    destination = tmp_path / "导出"
    token = issue_grant(
        client, headers, project["projectId"], "export", destination
    ).json()["data"]["token"]

    revoked = client.request(
        "DELETE",
        f"/api/v1/projects/{project['projectId']}/grants",
        headers={**headers, "Idempotency-Key": "revoke-grant"},
        json={"token": token},
    )
    repeated_revoke = client.request(
        "DELETE",
        f"/api/v1/projects/{project['projectId']}/grants",
        headers={**headers, "Idempotency-Key": "revoke-grant"},
        json={"token": token},
    )
    exported = client.post(
        f"/api/v1/projects/{project['projectId']}/exports",
        headers={**headers, "Idempotency-Key": "export-after-revoke"},
        json={
            "chapterIds": ["c-revoked-grant-check"],
            "destination": str(destination / "作品.md"),
            "oneTimeGrant": token,
        },
    )

    assert revoked.status_code == 204
    assert revoked.content == b""
    assert repeated_revoke.status_code == 204
    assert exported.status_code == 403
    assert token not in client.app.state.project_service._one_time_grants


def test_expired_grant_is_purged_at_the_next_authorization_boundary(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    token = issue_grant(
        client, headers, project["projectId"], "export", tmp_path / "旧授权"
    ).json()["data"]["token"]
    service = client.app.state.project_service
    context = service.context_for(UUID(project["projectId"]), headers["X-Page-Token"])
    grant = service.one_time_grant_for(context, token, GrantKind.EXPORT)
    grant.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)

    issue_grant(client, headers, project["projectId"], "export", tmp_path / "新授权")

    assert token not in service._one_time_grants
