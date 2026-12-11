import json
from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import (
    create_chapter,
    edit_payload,
    open_project,
)


def edit_and_save(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    chapter_id: str,
    file_hash: str,
    revision: int,
    text: str,
    start: int,
    end: int,
    key_prefix: str,
):
    edit = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/edits",
        headers={**headers, "Idempotency-Key": f"{key_prefix}-edit", "If-Match": file_hash},
        json=edit_payload(file_hash, text, revision, start, end),
    )
    assert edit.status_code == 201, edit.text
    saved = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/saves",
        headers={**headers, "Idempotency-Key": f"{key_prefix}-save", "If-Match": file_hash},
        json={},
    )
    assert saved.status_code == 200, saved.text
    return saved.json()["data"]


def create_snapshot(client: TestClient, headers: dict[str, str], project_id: str, chapter_id: str):
    response = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/snapshots",
        headers={**headers, "Idempotency-Key": "snapshot-1"},
        json={"reason": "manual"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_snapshot_rollback_restores_only_target_chapter(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    first_body = "甲\n\n乙"
    first_save = edit_and_save(
        client, headers, project["projectId"], chapter["id"], chapter["fileHash"], 0,
        first_body, 0, 0, "first",
    )
    snapshot = create_snapshot(client, headers, project["projectId"], chapter["id"])
    other = create_chapter(client, headers, project["projectId"], "create-chapter-2")
    edit_and_save(
        client, headers, project["projectId"], other["id"], other["fileHash"], 0,
        "不动", 0, 0, "other",
    )
    addition = "\n\n丙"
    second_save = edit_and_save(
        client, headers, project["projectId"], chapter["id"], first_save["fileHash"], 1,
        addition, len(first_body), len(first_body), "second",
    )

    rolled_back = client.post(
        f"/api/v1/projects/{project['projectId']}/snapshot-rollbacks",
        headers={**headers, "Idempotency-Key": "rollback-1", "If-Match": second_save["fileHash"]},
        json={"snapshotId": snapshot["snapshotId"], "confirmation": "确认回滚"},
    )

    assert rolled_back.status_code == 200, rolled_back.text
    first_now = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]
    other_now = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{other['id']}", headers=headers
    ).json()["data"]
    assert first_now["body"] == first_body
    assert other_now["body"] == "不动"
    assert len(snapshot["segmentHashes"]) == 2
    snapshot_path = tmp_path / "作品" / snapshot["path"]
    assert snapshot_path.is_file()
    manifest = json.loads((tmp_path / "作品" / "10-版本" / "快照清单.json").read_text("utf-8"))
    assert manifest["snapshots"][0]["txId"]


def test_snapshot_rollback_stale_hash_returns_409_without_write(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    snapshot = create_snapshot(client, headers, project["projectId"], chapter["id"])
    chapter_path = tmp_path / "作品" / chapter["relativePath"]
    chapter_path.write_text(chapter_path.read_text("utf-8") + "外部修改", encoding="utf-8")

    response = client.post(
        f"/api/v1/projects/{project['projectId']}/snapshot-rollbacks",
        headers={**headers, "Idempotency-Key": "rollback-stale", "If-Match": chapter["fileHash"]},
        json={"snapshotId": snapshot["snapshotId"], "confirmation": "确认回滚"},
    )

    assert response.status_code == 409
    assert "外部修改" in chapter_path.read_text("utf-8")


def test_snapshot_rollback_unsaved_candidate_returns_409(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    snapshot = create_snapshot(client, headers, project["projectId"], chapter["id"])
    client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": "unsaved-edit", "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], "未保存"),
    )

    response = client.post(
        f"/api/v1/projects/{project['projectId']}/snapshot-rollbacks",
        headers={**headers, "Idempotency-Key": "rollback-unsaved", "If-Match": chapter["fileHash"]},
        json={"snapshotId": snapshot["snapshotId"], "confirmation": "确认回滚"},
    )

    assert response.status_code == 409
    assert "未保存" not in (tmp_path / "作品" / chapter["relativePath"]).read_text("utf-8")


def test_list_snapshots_filters_by_chapter_and_orders_newest_first(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    other = create_chapter(client, headers, project["projectId"], "create-other")
    create_snapshot(client, headers, project["projectId"], chapter["id"])
    client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{other['id']}/snapshots",
        headers={**headers, "Idempotency-Key": "snapshot-other"},
        json={"reason": "other"},
    )
    client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/snapshots",
        headers={**headers, "Idempotency-Key": "snapshot-second"},
        json={"reason": "second"},
    )

    listed = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/snapshots",
        headers=headers,
    )

    assert listed.status_code == 200, listed.text
    data = listed.json()["data"]
    assert len(data) == 2
    assert {item["chapterId"] for item in data} == {chapter["id"]}
    timestamps = [item["timestamp"] for item in data]
    assert timestamps == sorted(timestamps, reverse=True)
    other_listed = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{other['id']}/snapshots",
        headers=headers,
    ).json()["data"]
    assert len(other_listed) == 1


def test_list_snapshots_returns_empty_when_none_exist(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])

    listed = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/snapshots",
        headers=headers,
    )

    assert listed.status_code == 200, listed.text
    assert listed.json()["data"] == []
