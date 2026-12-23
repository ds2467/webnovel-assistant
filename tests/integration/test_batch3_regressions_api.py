"""Batch-3 regressions: cloud-sync pull grant gate and bounded editor buffers."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import (
    create_chapter,
    edit_payload,
    open_project,
)
from tests.integration.test_grants_api import issue_grant


def _push_one_backup(client: TestClient, headers: dict, pid: str, tmp_path: Path):
    sync_dir = tmp_path / "OneDrive" / "拾墨同步"
    grant = issue_grant(client, headers, pid, "backup", sync_dir)
    assert grant.status_code == 201, grant.text
    configured = client.put(
        f"/api/v1/projects/{pid}/cloud-sync/config",
        headers=headers,
        json={"directory": str(sync_dir), "oneTimeGrant": grant.json()["data"]["token"]},
    )
    assert configured.status_code == 200, configured.text
    pushed = client.post(f"/api/v1/projects/{pid}/cloud-sync/push", headers=headers)
    assert pushed.status_code == 201, pushed.text
    return sync_dir


def test_cloud_sync_pull_requires_matching_restore_grant(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "云同步授权作品")
    pid = project["projectId"]
    create_chapter(client, headers, pid)
    _push_one_backup(client, headers, pid, tmp_path)
    destination = tmp_path / "恢复到本地" / "授权检查"

    missing = client.post(
        f"/api/v1/projects/{pid}/cloud-sync/pull",
        headers=headers,
        json={"destination": str(destination)},
    )
    assert missing.status_code == 400, missing.text
    assert missing.json()["code"] == "VALIDATION_FAILED"

    forged = client.post(
        f"/api/v1/projects/{pid}/cloud-sync/pull",
        headers=headers,
        json={"destination": str(destination), "oneTimeGrant": "forged-token"},
    )
    assert forged.status_code == 403, forged.text
    assert not destination.exists()

    wrong_kind = issue_grant(client, headers, pid, "backup", destination)
    assert wrong_kind.status_code == 201, wrong_kind.text
    refused_kind = client.post(
        f"/api/v1/projects/{pid}/cloud-sync/pull",
        headers=headers,
        json={"destination": str(destination), "oneTimeGrant": wrong_kind.json()["data"]["token"]},
    )
    assert refused_kind.status_code == 403, refused_kind.text
    assert not destination.exists()

    other_dir = tmp_path / "恢复到本地" / "别处"
    wrong_scope = issue_grant(client, headers, pid, "restore", other_dir)
    assert wrong_scope.status_code == 201, wrong_scope.text
    refused_scope = client.post(
        f"/api/v1/projects/{pid}/cloud-sync/pull",
        headers=headers,
        json={"destination": str(destination), "oneTimeGrant": wrong_scope.json()["data"]["token"]},
    )
    assert refused_scope.status_code == 403, refused_scope.text
    assert not destination.exists()

    grant = issue_grant(client, headers, pid, "restore", destination)
    assert grant.status_code == 201, grant.text
    token = grant.json()["data"]["token"]
    pulled = client.post(
        f"/api/v1/projects/{pid}/cloud-sync/pull",
        headers=headers,
        json={"destination": str(destination), "oneTimeGrant": token},
    )
    assert pulled.status_code == 201, pulled.text
    assert (destination / "project.json").is_file()

    # One-time grant is consumed only after a successful restore.
    second_dir = tmp_path / "恢复到本地" / "第二次"
    replay = client.post(
        f"/api/v1/projects/{pid}/cloud-sync/pull",
        headers=headers,
        json={"destination": str(second_dir), "oneTimeGrant": token},
    )
    assert replay.status_code == 403, replay.text
    assert not second_dir.exists()


def _edit(client: TestClient, headers: dict, pid: str, chapter: dict, key: str, text: str, revision: int = 0):
    response = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": key, "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], text, revision=revision),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _save(client: TestClient, headers: dict, pid: str, chapter: dict, key: str):
    response = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/saves",
        headers={**headers, "Idempotency-Key": key, "If-Match": chapter["fileHash"]},
        json={},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_editor_buffer_cache_is_bounded_and_keeps_dirty_buffers(
    client: TestClient, auth_headers, tmp_path: Path, monkeypatch
):
    import app.use_cases.chapters as chapters_module

    monkeypatch.setattr(chapters_module, "BUFFER_CACHE_LIMIT", 2)
    project, headers = open_project(client, auth_headers, tmp_path / "缓冲上限")
    pid = project["projectId"]
    chapters = [
        create_chapter(client, headers, pid, idempotency_key=f"buffer-create-{index}")
        for index in range(5)
    ]
    service = client.app.state.chapter_service

    for index in range(3):
        _edit(client, headers, pid, chapters[index], f"buffer-edit-{index}", f"第{index}章")
        _save(client, headers, pid, chapters[index], f"buffer-save-{index}")
    # Three clean buffers exist but the bound keeps at most two.
    assert len(service._buffers) <= 2

    _edit(client, headers, pid, chapters[3], "buffer-edit-3", "第四章草稿")
    _edit(client, headers, pid, chapters[4], "buffer-edit-4", "第五章草稿")

    keys = {key[1] for key in service._buffers}
    assert len(service._buffers) == 2
    assert chapters[3]["id"] in keys and chapters[4]["id"] in keys
    assert all(buffer.dirty for buffer in service._buffers.values())
    # The dirty buffer survived eviction pressure, so a second edit still applies.
    receipt = _edit(client, headers, pid, chapters[3], "buffer-edit-3b", "继续", revision=1)
    assert receipt["seq"] == 2