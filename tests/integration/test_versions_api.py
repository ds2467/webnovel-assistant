from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time
from uuid import UUID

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


def test_snapshot_same_key_with_different_request_returns_409(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    create_snapshot(client, headers, project["projectId"], chapter["id"])

    response = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/snapshots",
        headers={**headers, "Idempotency-Key": "snapshot-1"},
        json={"reason": "different"},
    )

    assert response.status_code == 409


def test_snapshot_same_key_is_isolated_between_projects(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    first_project, first_headers = open_project(client, auth_headers, tmp_path / "作品A")
    first_chapter = create_chapter(client, first_headers, first_project["projectId"])
    first = create_snapshot(client, first_headers, first_project["projectId"], first_chapter["id"])
    second_root = tmp_path / "作品B"
    second_project, second_headers = open_project(client, auth_headers, second_root)
    second_chapter = create_chapter(client, second_headers, second_project["projectId"])

    second = create_snapshot(
        client, second_headers, second_project["projectId"], second_chapter["id"]
    )

    assert first["snapshotId"] != second["snapshotId"]
    assert second["chapterId"] == second_chapter["id"]
    assert (second_root / second["path"]).is_file()


def test_snapshot_and_rollback_can_reuse_key_in_separate_operation_namespaces(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    snapshot_response = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/snapshots",
        headers={**headers, "Idempotency-Key": "shared-operation"},
        json={"reason": "initial"},
    )
    snapshot = snapshot_response.json()["data"]
    saved = edit_and_save(
        client, headers, project["projectId"], chapter["id"], chapter["fileHash"],
        0, "后续正文", 0, 0, "before-rollback",
    )

    response = client.post(
        f"/api/v1/projects/{project['projectId']}/snapshot-rollbacks",
        headers={**headers, "Idempotency-Key": "shared-operation", "If-Match": saved["fileHash"]},
        json={"snapshotId": snapshot["snapshotId"], "confirmation": "确认回滚"},
    )

    assert response.status_code == 200, response.text
    current = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]
    assert current["body"] == ""


def test_snapshot_concurrent_same_key_executes_once(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path: Path,
    monkeypatch,
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    context = client.app.state.project_service.context_for(
        UUID(project["projectId"]), headers["X-Page-Token"]
    )
    service = client.app.state.version_service
    original = service._snapshots.create
    calls = 0

    def slow_create(*args):
        nonlocal calls
        calls += 1
        time.sleep(0.05)
        return original(*args)

    monkeypatch.setattr(service._snapshots, "create", slow_create)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(
            lambda _: service.create_snapshot(context, chapter["id"], "parallel", "parallel-key"),
            range(2),
        ))

    assert results[0].snapshot_id == results[1].snapshot_id
    assert calls == 1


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


def test_rename_snapshot_updates_manifest_and_compare_label(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    snapshot_created = create_snapshot(
        client, headers, project["projectId"], chapter["id"]
    )
    response = client.patch(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}"
        f"/snapshots/{snapshot_created['snapshotId']}",
        headers={**headers, "Idempotency-Key": "rename-1"},
        json={"name": "  初稿定版  "},
    )
    assert response.status_code == 200, response.text
    renamed = response.json()["data"]
    assert renamed["name"] == "初稿定版"
    assert renamed["reason"] == "manual"
    manifest = json.loads((root / "10-版本/快照清单.json").read_text("utf-8"))
    stored = manifest["snapshots"][0]
    assert stored["name"] == "初稿定版"
    assert stored["fileHash"] == snapshot_created["fileHash"]
    assert stored["segmentHashes"] == snapshot_created["segmentHashes"]
    listed = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/snapshots",
        headers=headers,
    ).json()["data"]
    assert listed[0]["name"] == "初稿定版"
    comparison = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/comparisons",
        headers=headers,
        params={"leftSnapshotId": snapshot_created["snapshotId"]},
    ).json()["data"]
    assert comparison["left"]["label"] == "快照：初稿定版"


def test_rename_snapshot_rejects_blank_cross_chapter_and_bad_key(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    other = create_chapter(client, headers, project["projectId"], "create-other")
    snapshot = create_snapshot(client, headers, project["projectId"], chapter["id"])
    base = (
        f"/api/v1/projects/{project['projectId']}/chapters/{{chapter_id}}"
        f"/snapshots/{snapshot['snapshotId']}"
    )
    blank = client.patch(
        base.format(chapter_id=chapter["id"]),
        headers={**headers, "Idempotency-Key": "rename-blank"},
        json={"name": "   "},
    )
    assert blank.status_code == 422
    empty = client.patch(
        base.format(chapter_id=chapter["id"]),
        headers={**headers, "Idempotency-Key": "rename-empty"},
        json={"name": ""},
    )
    assert empty.status_code == 400
    cross = client.patch(
        base.format(chapter_id=other["id"]),
        headers={**headers, "Idempotency-Key": "rename-cross"},
        json={"name": "错章"},
    )
    assert cross.status_code == 404
    first = client.patch(
        base.format(chapter_id=chapter["id"]),
        headers={**headers, "Idempotency-Key": "rename-reuse"},
        json={"name": "定稿"},
    )
    assert first.status_code == 200, first.text
    reused = client.patch(
        base.format(chapter_id=chapter["id"]),
        headers={**headers, "Idempotency-Key": "rename-reuse"},
        json={"name": "另一个名字"},
    )
    assert reused.status_code == 409
