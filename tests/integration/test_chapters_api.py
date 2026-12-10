import json
from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import create_project


def open_project(client: TestClient, headers: dict[str, str], root: Path):
    project = create_project(client, headers, root)
    session = client.post(
        f"/api/v1/projects/{project['projectId']}/sessions", headers=headers
    ).json()["data"]
    return project, {**headers, "X-Page-Token": session["pageToken"]}


def create_chapter(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    idempotency_key: str = "create-chapter-1",
):
    response = client.post(
        f"/api/v1/projects/{project_id}/chapters",
        headers={**headers, "Idempotency-Key": idempotency_key},
        json={"title": "第一章", "volume": "卷一"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def edit_payload(
    file_hash: str,
    text: str,
    revision: int = 0,
    start: int = 0,
    end: int = 0,
) -> dict:
    return {
        "baseFileHash": file_hash,
        "editorRevision": revision,
        "textOps": [{"start": start, "end": end, "text": text}],
        "provenanceOps": [
            {"origin": "human", "start": start, "end": end, "newEnd": start + len(text)}
        ],
    }


def test_chapter_edit_save_updates_body_and_provenance_in_one_transaction(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    edit_response = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": "edit-1", "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], "你好"),
    )
    assert edit_response.status_code == 201, edit_response.text
    save_response = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/saves",
        headers={**headers, "Idempotency-Key": "save-1", "If-Match": chapter["fileHash"]},
        json={},
    )
    assert save_response.status_code == 200, save_response.text

    markdown = (tmp_path / "作品" / chapter["relativePath"]).read_text("utf-8")
    provenance = json.loads((tmp_path / "作品" / "12-索引" / "ai-provenance.json").read_text("utf-8"))
    assert "你好" in markdown
    assert "lastAppliedSeq: 1" in markdown
    assert provenance["chapters"][chapter["id"]]["lastAppliedSeq"] == 1
    assert provenance["chapters"][chapter["id"]]["spans"][0]["origin"] == "human"


def test_chapter_edit_idempotent_retry_returns_same_seq(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    request = {
        "headers": {**headers, "Idempotency-Key": "edit-1", "If-Match": chapter["fileHash"]},
        "json": edit_payload(chapter["fileHash"], "你好"),
    }
    url = f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/edits"
    first = client.post(url, **request)
    second = client.post(url, **request)

    assert second.status_code == 201
    assert second.json()["data"]["seq"] == first.json()["data"]["seq"]


def test_chapter_external_change_save_returns_409_and_preserves_versions(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    edit_url = f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/edits"
    client.post(
        edit_url,
        headers={**headers, "Idempotency-Key": "edit-1", "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], "内存版本"),
    )
    chapter_path = tmp_path / "作品" / chapter["relativePath"]
    chapter_path.write_text(chapter_path.read_text("utf-8") + "外部版本", encoding="utf-8")

    response = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/saves",
        headers={**headers, "Idempotency-Key": "save-1", "If-Match": chapter["fileHash"]},
        json={},
    )

    assert response.status_code == 409
    assert "外部版本" in chapter_path.read_text("utf-8")
    assert len(list((tmp_path / "作品" / ".recovery" / "conflicts").glob("*.md"))) == 2


def test_recovery_candidate_requires_manual_adoption_before_disk_write(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": "edit-1", "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], "待恢复"),
    )

    candidates = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/recovery-candidates",
        headers=headers,
    )
    chapter_path = tmp_path / "作品" / chapter["relativePath"]
    assert candidates.status_code == 200, candidates.text
    assert len(candidates.json()["data"]) == 1
    assert "待恢复" not in chapter_path.read_text("utf-8")

    adopted = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/recovery-adoptions",
        headers={**headers, "Idempotency-Key": "adopt-1", "If-Match": chapter["fileHash"]},
        json={"confirmation": "确认恢复"},
    )

    assert adopted.status_code == 200, adopted.text
    assert "待恢复" in chapter_path.read_text("utf-8")
