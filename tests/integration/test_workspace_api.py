from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.domain.text import normalized_file_hash
from app.models import FileState, JournalOperation
from app.storage.journal import JournalStore
from tests.conftest import create_project
from tests.integration.test_chapters_api import create_chapter, edit_payload, open_project


class SimulatedCrash(BaseException):
    """Represent a process crash during a journal write."""


def test_chapter_list_returns_sorted_metadata_without_body(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Return a lightweight chapter catalog in volume and order sequence."""

    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    for title, volume, key in (
        ("第一章", "卷一", "chapter-1"),
        ("第二章", "卷一", "chapter-2"),
        ("序章", "卷零", "chapter-0"),
    ):
        response = client.post(
            f"/api/v1/projects/{project['projectId']}/chapters",
            headers={**headers, "Idempotency-Key": key},
            json={"title": title, "volume": volume},
        )
        assert response.status_code == 201, response.text

    response = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters", headers=headers
    )

    assert response.status_code == 200, response.text
    chapters = response.json()["data"]
    assert [chapter["title"] for chapter in chapters] == ["第一章", "第二章", "序章"]
    assert all("body" not in chapter for chapter in chapters)
    assert all(chapter["id"] for chapter in chapters)


def test_open_session_recovers_interrupted_journal(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Recover durable journals before issuing a writable project session."""

    root = tmp_path / "作品"
    project = create_project(client, auth_headers, root)
    chapter_path = root / "05-正文/卷一/中断.md"
    after_content = "中断正文\n"
    operation = JournalOperation(
        op="create",
        path="05-正文/卷一/中断.md",
        before_state=FileState.ABSENT,
        after_state=FileState.PRESENT,
        after_content=after_content,
        after_hash=normalized_file_hash(after_content),
    )
    store = JournalStore(root, fault_point=_crash_after_write())

    with pytest.raises(SimulatedCrash):
        store.execute([operation])
    assert chapter_path.is_file()

    response = client.post(
        f"/api/v1/projects/{project['projectId']}/sessions", headers=auth_headers
    )

    assert response.status_code == 201, response.text
    assert not chapter_path.exists()


def test_open_session_health_error_enables_server_read_only_gate(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Keep a damaged project readable while rejecting ordinary project writes."""

    root = tmp_path / "作品"
    project, _ = open_project(client, auth_headers, root)
    (root / "圣经.md").write_text("不是合法圣经\n## 坏标题\n", encoding="utf-8")

    response = client.post(
        f"/api/v1/projects/{project['projectId']}/sessions", headers=auth_headers
    )
    session = response.json()["data"]
    headers = {**auth_headers, "X-Page-Token": session["pageToken"]}
    blocked = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters",
        headers={**headers, "Idempotency-Key": "blocked-by-health"},
        json={"title": "不应创建", "volume": "卷一"},
    )
    health = client.get(
        f"/api/v1/projects/{project['projectId']}/health", headers=headers
    )

    assert response.status_code == 201, response.text
    assert session["readOnly"] is True
    assert "BIBLE_INVALID" in session["readOnlyReasons"]
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "PROJECT_READ_ONLY"
    assert health.status_code == 200
    assert "BIBLE_INVALID" in {
        issue["code"] for issue in health.json()["data"]["issues"]
    }


def test_open_session_detects_recovery_invalidates_buffers_and_allows_adoption(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Allow recovery adoption but no ordinary writes until the candidate is resolved."""

    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    edited = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": "pending-edit", "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], "待恢复正文"),
    )
    assert edited.status_code == 201, edited.text

    reopened = client.post(
        f"/api/v1/projects/{project['projectId']}/sessions", headers=auth_headers
    )
    session = reopened.json()["data"]
    headers = {**auth_headers, "X-Page-Token": session["pageToken"]}
    assert session["readOnly"] is True
    assert session["recoveryCandidates"] == 1
    assert (project["projectId"], chapter["id"]) not in client.app.state.chapter_service._buffers

    blocked = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters",
        headers={**headers, "Idempotency-Key": "blocked-by-recovery"},
        json={"title": "不应创建", "volume": "卷一"},
    )
    assert blocked.status_code == 409
    adopted = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/recovery-adoptions",
        headers={**headers, "Idempotency-Key": "adopt-pending", "If-Match": chapter["fileHash"]},
        json={"confirmation": "确认恢复"},
    )
    assert adopted.status_code == 200, adopted.text
    created = create_chapter(client, headers, project["projectId"], "after-recovery")
    assert created["title"] == "第一章"
    context = client.app.state.project_service.context_for(
        UUID(project["projectId"]), session["pageToken"]
    )
    assert context.read_only is False


def test_workbench_shell_is_public_without_embedding_credentials(client: TestClient):
    """Serve the built shell without putting process credentials into its HTML."""

    response = client.get("/workbench.html")

    assert response.status_code == 200, response.text
    assert 'id="root"' in response.text
    assert client.app.state.startup_token not in response.text
    assert client.app.state.csrf_token not in response.text


def _crash_after_write():
    """Inject one process crash after the target file is replaced."""

    fired = False

    def fail(point: str):
        nonlocal fired
        if point == "operation_written" and not fired:
            fired = True
            raise SimulatedCrash()

    return fail
