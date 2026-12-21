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


def chapter_url(project: dict, chapter_id: str) -> str:
    return f"/api/v1/projects/{project['projectId']}/chapters/{chapter_id}"


def save_chapter_with_body(
    client: TestClient,
    headers: dict[str, str],
    project: dict,
    chapter: dict,
    text: str,
) -> dict:
    """Append one edit and save it, returning the fresh chapter view."""

    url = chapter_url(project, chapter["id"])
    client.post(
        f"{url}/edits",
        headers={**headers, "Idempotency-Key": "edit-1", "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], text),
    )
    saved = client.post(
        f"{url}/saves",
        headers={**headers, "Idempotency-Key": "save-1", "If-Match": chapter["fileHash"]},
        json={},
    )
    assert saved.status_code == 200, saved.text
    return client.get(url, headers=headers).json()["data"]


def test_chapter_rename_updates_title_and_preserves_body(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    current = save_chapter_with_body(client, headers, project, chapter, "你好")

    renamed = client.patch(
        chapter_url(project, chapter["id"]),
        headers={
            **headers,
            "Idempotency-Key": "rename-1",
            "If-Match": current["fileHash"],
        },
        json={"title": "  雨夜归人  "},
    )

    assert renamed.status_code == 200, renamed.text
    data = renamed.json()["data"]
    assert data["title"] == "雨夜归人"
    assert data["body"] == "你好"
    assert data["relativePath"] == chapter["relativePath"]
    assert data["fileHash"] != current["fileHash"]
    catalog = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters", headers=headers
    ).json()["data"]
    assert catalog[0]["title"] == "雨夜归人"


def test_chapter_rename_stale_hash_returns_409(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])

    renamed = client.patch(
        chapter_url(project, chapter["id"]),
        headers={
            **headers,
            "Idempotency-Key": "rename-stale",
            "If-Match": "0" * 64,
        },
        json={"title": "新标题"},
    )

    assert renamed.status_code == 409
    chapter_path = tmp_path / "作品" / chapter["relativePath"]
    assert "第一章" in chapter_path.read_text("utf-8")


def test_chapter_delete_removes_file_provenance_and_recovery_artifacts(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    current = save_chapter_with_body(client, headers, project, chapter, "待删除正文")
    root = tmp_path / "作品"
    chapter_path = root / chapter["relativePath"]
    recovery_log = root / ".recovery" / f"{chapter['id']}.log"
    checkpoint = root / ".recovery" / f"{chapter['id']}.checkpoint.json"
    assert chapter_path.is_file() and recovery_log.is_file() and checkpoint.is_file()

    deleted = client.request(
        "DELETE",
        chapter_url(project, chapter["id"]),
        headers={
            **headers,
            "Idempotency-Key": "delete-1",
            "If-Match": current["fileHash"],
        },
        json={"confirmation": "确认删除"},
    )

    assert deleted.status_code == 200, deleted.text
    entry = deleted.json()["data"]
    assert entry["kind"] == "chapter" and entry["chapterId"] == chapter["id"]
    assert entry["trashId"] and entry["title"] == chapter["title"]
    assert not chapter_path.exists()
    assert not recovery_log.exists()
    assert not checkpoint.exists()
    provenance = json.loads((root / "12-索引" / "ai-provenance.json").read_text("utf-8"))
    assert chapter["id"] not in provenance["chapters"]
    assert client.get(chapter_url(project, chapter["id"]), headers=headers).status_code == 404
    assert client.get(
        f"/api/v1/projects/{project['projectId']}/chapters", headers=headers
    ).json()["data"] == []


def test_chapter_delete_rejects_pending_recovery(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    client.post(
        f"{chapter_url(project, chapter['id'])}/edits",
        headers={
            **headers,
            "Idempotency-Key": "edit-1",
            "If-Match": chapter["fileHash"],
        },
        json=edit_payload(chapter["fileHash"], "未保存内容"),
    )

    deleted = client.request(
        "DELETE",
        chapter_url(project, chapter["id"]),
        headers={
            **headers,
            "Idempotency-Key": "delete-pending",
            "If-Match": chapter["fileHash"],
        },
        json={"confirmation": "确认删除"},
    )

    assert deleted.status_code == 422
    assert (tmp_path / "作品" / chapter["relativePath"]).is_file()


def test_chapter_list_reports_recovery_candidate_flag(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    first = create_chapter(client, headers, project["projectId"])
    second = create_chapter(client, headers, project["projectId"], "create-chapter-2")
    client.post(
        f"{chapter_url(project, second['id'])}/edits",
        headers={
            **headers,
            "Idempotency-Key": "edit-flag",
            "If-Match": second["fileHash"],
        },
        json=edit_payload(second["fileHash"], "未保存草稿"),
    )

    catalog = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters", headers=headers
    ).json()["data"]
    flags = {item["id"]: item["hasRecoveryCandidate"] for item in catalog}

    assert flags[first["id"]] is False
    assert flags[second["id"]] is True


def test_chapter_delete_requires_explicit_confirmation(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])

    deleted = client.request(
        "DELETE",
        chapter_url(project, chapter["id"]),
        headers={
            **headers,
            "Idempotency-Key": "delete-unconfirmed",
            "If-Match": chapter["fileHash"],
        },
        json={"confirmation": "删除"},
    )

    assert deleted.status_code == 422
    assert (tmp_path / "作品" / chapter["relativePath"]).is_file()
