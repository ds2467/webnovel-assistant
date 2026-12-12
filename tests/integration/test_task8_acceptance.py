import ast
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.models import GrantKind
from tests.conftest import CSRF_TOKEN, STARTUP_TOKEN, create_project
from tests.integration.test_chapters_api import (
    create_chapter,
    edit_payload,
    open_project,
)
from tests.integration.test_transfers_api import (
    create_backup,
    export_payload,
    issue_export_grant,
    issue_target_grant,
    post_export,
    post_restore,
)
from tests.integration.test_versions_api import create_snapshot, edit_and_save


FIRST_BODY = "恢复正文"
SECOND_BODY = "后续正文"


def test_s0_api_full_journey(client: TestClient, auth_headers: dict[str, str], tmp_path: Path):
    """Run the complete S0 journey through HTTP, including a process restart."""

    project_root = tmp_path / "作品"
    original, chapter = _create_unsaved_recovery(client, auth_headers, project_root)
    restarted_app = create_app(startup_token=STARTUP_TOKEN, csrf_token=CSRF_TOKEN)
    with TestClient(restarted_app, base_url="http://127.0.0.1") as restarted:
        reopened, headers, first_save = _reopen_and_adopt(
            restarted, auth_headers, project_root, chapter
        )
        assert reopened["projectId"] == original["projectId"]
        _snapshot_change_and_rollback(restarted, headers, reopened["projectId"], chapter, first_save)
        _export_backup_and_restore(restarted, headers, reopened["projectId"], chapter, tmp_path)


def _create_unsaved_recovery(client, headers, root: Path):
    """Create a durable edit candidate without saving it to the chapter."""

    project, page_headers = open_project(client, headers, root)
    chapter = create_chapter(client, page_headers, project["projectId"])
    response = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/edits",
        headers={**page_headers, "Idempotency-Key": "journey-edit", "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], FIRST_BODY),
    )
    assert response.status_code == 201, response.text
    assert FIRST_BODY not in (root / chapter["relativePath"]).read_text("utf-8")
    return project, chapter


def _reopen_and_adopt(client, auth_headers, root: Path, chapter: dict):
    """Reopen the project after restart and explicitly adopt its recovery candidate."""

    project = create_project(client, auth_headers, root)
    session_response = client.post(
        f"/api/v1/projects/{project['projectId']}/sessions", headers=auth_headers
    )
    assert session_response.status_code == 201, session_response.text
    session = session_response.json()["data"]
    headers = {**auth_headers, "X-Page-Token": session["pageToken"]}
    candidates = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/recovery-candidates",
        headers=headers,
    )
    assert candidates.status_code == 200, candidates.text
    assert len(candidates.json()["data"]) == 1
    adopted = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/recovery-adoptions",
        headers={**headers, "Idempotency-Key": "journey-adopt", "If-Match": chapter["fileHash"]},
        json={"confirmation": "确认恢复"},
    )
    assert adopted.status_code == 200, adopted.text
    return project, headers, adopted.json()["data"]


def _snapshot_change_and_rollback(client, headers, project_id: str, chapter: dict, first_save: dict):
    """Create a snapshot, save a later version, and roll back to the snapshot."""

    snapshot = create_snapshot(client, headers, project_id, chapter["id"])
    second_save = edit_and_save(
        client,
        headers,
        project_id,
        chapter["id"],
        first_save["fileHash"],
        0,
        SECOND_BODY,
        0,
        len(FIRST_BODY),
        "journey-second",
    )
    rolled_back = client.post(
        f"/api/v1/projects/{project_id}/snapshot-rollbacks",
        headers={**headers, "Idempotency-Key": "journey-rollback", "If-Match": second_save["fileHash"]},
        json={"snapshotId": snapshot["snapshotId"], "confirmation": "确认回滚"},
    )
    assert rolled_back.status_code == 200, rolled_back.text
    current = client.get(
        f"/api/v1/projects/{project_id}/chapters/{chapter['id']}", headers=headers
    )
    assert current.status_code == 200, current.text
    assert current.json()["data"]["body"] == FIRST_BODY


def _export_backup_and_restore(client, headers, project_id: str, chapter: dict, tmp_path: Path):
    """Export Markdown and restore a full/incremental backup chain to a new root."""

    destination = tmp_path / "导出" / "作品.md"
    export_grant = issue_export_grant(client, headers, project_id, destination)
    exported = post_export(
        client,
        headers,
        project_id,
        export_payload([chapter["id"]], destination, export_grant),
        "journey-export",
    )
    assert exported.status_code == 201, exported.text
    assert FIRST_BODY in destination.read_text("utf-8")
    backup_target = tmp_path / "备份"
    full, _ = create_backup(
        client, headers, project_id, backup_target, "full", None, "journey-backup-full"
    )
    added = create_chapter(client, headers, project_id, "journey-chapter-after-full")
    incremental, _ = create_backup(
        client, headers, project_id, backup_target, "incremental", full["backupId"],
        "journey-backup-incremental",
    )
    restore_root = tmp_path / "新目录恢复"
    restore_grant = issue_target_grant(
        client, headers, project_id, GrantKind.RESTORE, restore_root
    )
    restored = post_restore(
        client, headers, project_id, backup_target, incremental["backupId"], restore_root,
        restore_grant, "journey-restore",
    )
    assert restored.status_code == 201, restored.text
    assert restored.json()["data"]["verified"] is True
    assert FIRST_BODY in (restore_root / chapter["relativePath"]).read_text("utf-8")
    assert (restore_root / added["relativePath"]).is_file()


def test_old_page_token_cannot_write_after_project_switch(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Reject a revoked page token through the HTTP boundary."""

    first, first_headers = open_project(client, auth_headers, tmp_path / "作品1")
    second = create_project(client, auth_headers, tmp_path / "作品2")
    switched = client.post(
        f"/api/v1/projects/{second['projectId']}/sessions", headers=auth_headers
    )
    assert switched.status_code == 201, switched.text
    response = client.post(
        f"/api/v1/projects/{first['projectId']}/chapters",
        headers={**first_headers, "Idempotency-Key": "revoked-page"},
        json={"title": "不应写入", "volume": "卷一"},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "WRITE_NOT_AUTHORIZED"


def test_cross_project_page_token_returns_403(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Reject one project's page token on another project's resource."""

    _, first_headers = open_project(client, auth_headers, tmp_path / "作品1")
    second = create_project(client, auth_headers, tmp_path / "作品2")
    response = client.get(
        f"/api/v1/projects/{second['projectId']}/chapters/any-chapter",
        headers=first_headers,
    )
    assert response.status_code == 403
    assert response.json()["code"] == "WRITE_NOT_AUTHORIZED"


def test_idempotency_key_reuse_with_different_request_returns_409(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Reject an idempotency key replay with a different request fingerprint."""

    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    create_chapter(client, headers, project["projectId"], "shared-create-key")
    response = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters",
        headers={**headers, "Idempotency-Key": "shared-create-key"},
        json={"title": "不同章节", "volume": "卷一"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "STALE_FILE"


def test_same_chapter_create_key_is_isolated_between_projects(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Reuse one client key safely in independent project namespaces."""

    first, first_headers = open_project(client, auth_headers, tmp_path / "作品1")
    first_chapter = create_chapter(client, first_headers, first["projectId"], "shared-key")
    second, second_headers = open_project(client, auth_headers, tmp_path / "作品2")
    second_chapter = create_chapter(client, second_headers, second["projectId"], "shared-key")

    assert first_chapter["id"] != second_chapter["id"]


def test_missing_idempotency_key_returns_400(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Require idempotency keys on project-scoped write operations."""

    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    response = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters",
        headers=headers,
        json={"title": "第一章", "volume": "卷一"},
    )
    assert response.status_code == 400
    assert response.json() == {
        "code": "VALIDATION_FAILED",
        "message": "Missing required header: Idempotency-Key",
        "data": None,
    }


@pytest.mark.parametrize(
    "request_headers",
    [{"Host": "example.com"}, {"Origin": "https://example.com"}],
)
def test_non_loopback_request_metadata_returns_401(
    client: TestClient, auth_headers: dict[str, str], request_headers: dict[str, str]
):
    """Reject non-loopback Host and Origin values before resource parsing."""

    response = client.get(
        "/api/v1/projects/not-a-uuid/chapters/any-chapter",
        headers={**auth_headers, **request_headers},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "SESSION_UNAUTHENTICATED"


def test_domain_and_storage_do_not_import_upper_layers():
    """Enforce dependency direction without waiting for the future AI modules."""

    app_root = Path(__file__).resolve().parents[2] / "app"
    for layer in ("domain", "storage"):
        for source in (app_root / layer).glob("*.py"):
            imports = _python_imports(source)
            forbidden = {"app.api", "app.desktop", "app.ui", "app.use_cases"}
            if layer == "domain":
                forbidden.add("app.storage")
            assert not any(
                module == prefix or module.startswith(f"{prefix}.")
                for module in imports
                for prefix in forbidden
            ), source.name


def test_api_does_not_import_storage_implementations():
    """Keep HTTP routes dependent on contracts and application use cases only."""

    source = Path(__file__).resolve().parents[2] / "app" / "api.py"
    assert not any(
        module == "app.storage" or module.startswith("app.storage.")
        for module in _python_imports(source)
    )


def test_unknown_route_returns_shared_404_envelope(
    client: TestClient, auth_headers: dict[str, str]
):
    """Return the shared response envelope for framework-level 404 errors."""

    response = client.get("/api/v1/not-a-route", headers=auth_headers)
    assert response.status_code == 404
    assert response.json() == {
        "code": "RESOURCE_NOT_FOUND",
        "message": "Resource not found",
        "data": None,
    }


def test_unexpected_error_returns_sanitized_500_envelope(tmp_path: Path):
    """Hide exception details, paths, and stack traces from unexpected failures."""

    app = create_app(startup_token=STARTUP_TOKEN, csrf_token=CSRF_TOKEN)
    sensitive_detail = f"{tmp_path / '其他作品'}::正文"

    @app.get("/api/v1/test-unexpected-error")
    def raise_unexpected_error():
        raise RuntimeError(sensitive_detail)

    with TestClient(
        app, base_url="http://127.0.0.1", raise_server_exceptions=False
    ) as failing_client:
        response = failing_client.get(
            "/api/v1/test-unexpected-error",
            headers={"Authorization": f"Bearer {STARTUP_TOKEN}"},
        )
    assert response.status_code == 500
    assert response.json() == {
        "code": "INTERNAL_ERROR",
        "message": "Internal server error",
        "data": None,
    }
    assert sensitive_detail not in response.text
    assert "Traceback" not in response.text


def _python_imports(source: Path) -> set[str]:
    """Collect absolute imports for lightweight architecture boundary tests."""

    tree = ast.parse(source.read_text("utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
        elif isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
    return modules
