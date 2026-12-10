from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domain.text import normalized_file_hash
from app.models import FileState, JournalOperation
from app.storage.journal import JournalStore
from tests.conftest import create_project
from tests.integration.test_chapters_api import open_project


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
