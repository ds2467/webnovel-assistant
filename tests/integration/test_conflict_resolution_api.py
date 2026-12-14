"""A conflicted chapter must always have an explicit, evidence-preserving exit."""

import shutil
import tempfile
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import (
    create_chapter,
    edit_payload,
    open_project,
)
from tests.integration.test_transfers_api import create_backup, read_manifest

CONFIRM_OVERWRITE = "确认以内存稿覆盖"
CONFIRM_QUARANTINE = "确认清理隔离区"


def _edit(client, headers, project_id, chapter, text, key="edit-1"):
    response = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": key, "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], text),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _resolve(client, headers, project_id, chapter_id, payload, key="resolve-1"):
    return client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/conflict-resolutions",
        headers={**headers, "Idempotency-Key": key},
        json=payload,
    )


def _external_edit(root: Path, chapter: dict, text: str) -> None:
    path = root / chapter["relativePath"]
    path.write_text(path.read_text("utf-8") + text, encoding="utf-8")


def _current_hash(client, headers, project_id, chapter_id) -> str:
    response = client.get(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["fileHash"]


def test_keep_disk_clears_read_only_trap_without_touching_markdown(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    project_id = project["projectId"]
    chapter = create_chapter(client, headers, project_id)
    _edit(client, headers, project_id, chapter, "内存版本")
    _external_edit(root, chapter, "外部版本")

    # 重新评估访问权限后，过期日志把整本书锁成只读——这正是原来的死锁现场。
    session = client.post(f"/api/v1/projects/{project_id}/sessions", headers=headers)
    assert session.status_code == 201, session.text
    assert session.json()["data"]["readOnly"] is True
    headers = {**headers, "X-Page-Token": session.json()["data"]["pageToken"]}

    response = _resolve(
        client, headers, project_id, chapter["id"],
        {"resolution": "keep_disk", "expectedFileHash": "", "confirmation": ""},
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["resolution"] == "keep_disk"
    assert data["readOnly"] is False
    # 证据被移走而不是删除，正文一个字节都没动
    assert data["quarantinedFiles"]
    assert "外部版本" in (root / chapter["relativePath"]).read_text("utf-8")

    quarantine = client.get(
        f"/api/v1/projects/{project_id}/recovery-quarantine", headers=headers
    )
    assert quarantine.status_code == 200, quarantine.text
    items = quarantine.json()["data"]
    assert [item["chapterId"] for item in items] == [chapter["id"]]
    for name in items[0]["files"]:
        assert (root / ".recovery" / "quarantine" / items[0]["folder"] / name).exists()

    # 解锁之后必须真的能继续写，否则只是把死锁换了个位置
    fresh = client.get(
        f"/api/v1/projects/{project_id}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]
    _edit(client, headers, project_id, fresh, "续写", key="edit-2")
    save = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter['id']}/saves",
        headers={**headers, "Idempotency-Key": "save-after-keep-disk",
                 "If-Match": fresh["fileHash"]},
        json={},
    )
    assert save.status_code == 200, save.text


def test_keep_memory_requires_confirmation_and_current_hash_then_archives_disk_copy(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    project_id = project["projectId"]
    chapter = create_chapter(client, headers, project_id)
    _edit(client, headers, project_id, chapter, "内存版本")
    _external_edit(root, chapter, "外部版本")
    current = _current_hash(client, headers, project_id, chapter["id"])

    stale = _resolve(
        client, headers, project_id, chapter["id"],
        {"resolution": "keep_memory", "expectedFileHash": chapter["fileHash"],
         "confirmation": CONFIRM_OVERWRITE},
        key="resolve-stale",
    )
    assert stale.status_code == 409

    unconfirmed = _resolve(
        client, headers, project_id, chapter["id"],
        {"resolution": "keep_memory", "expectedFileHash": current, "confirmation": ""},
        key="resolve-unconfirmed",
    )
    assert unconfirmed.status_code == 422
    assert "外部版本" in (root / chapter["relativePath"]).read_text("utf-8")

    response = _resolve(
        client, headers, project_id, chapter["id"],
        {"resolution": "keep_memory", "expectedFileHash": current,
         "confirmation": CONFIRM_OVERWRITE},
        key="resolve-overwrite",
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["resolution"] == "keep_memory"
    assert data["chapter"]["body"] == "内存版本"
    assert "内存版本" in (root / chapter["relativePath"]).read_text("utf-8")
    # 被覆盖的磁盘版本先留档，作者永远能找回另一版
    assert len(data["preservedFiles"]) == 1
    preserved = root / data["preservedFiles"][0]
    assert preserved.exists()
    assert "外部版本" in preserved.read_text("utf-8")

    listed = client.get(
        f"/api/v1/projects/{project_id}/conflict-copies", headers=headers
    ).json()["data"]
    assert {item["kind"] for item in listed} == {"chapter"}
    readable = client.get(
        f"/api/v1/projects/{project_id}/conflict-copies/{preserved.name}", headers=headers
    )
    assert readable.status_code == 200, readable.text
    assert "外部版本" in readable.json()["data"]["body"]


def test_keep_memory_still_works_when_project_is_already_read_only(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    project_id = project["projectId"]
    chapter = create_chapter(client, headers, project_id)
    _edit(client, headers, project_id, chapter, "内存版本")
    _external_edit(root, chapter, "外部版本")

    context = client.app.state.project_service.context_for(
        UUID(project_id), headers["X-Page-Token"]
    )
    client.app.state.workspace_service.refresh_access(context)
    assert context.read_only is True

    # 内存草稿还在时，只读标记不能把「用我的版本覆盖」也一起锁死。
    current = _current_hash(client, headers, project_id, chapter["id"])
    response = _resolve(
        client, headers, project_id, chapter["id"],
        {"resolution": "keep_memory", "expectedFileHash": current,
         "confirmation": CONFIRM_OVERWRITE},
    )

    assert response.status_code == 200, response.text
    assert response.json()["data"]["chapter"]["body"] == "内存版本"
    assert response.json()["data"]["readOnly"] is False


def test_quarantine_disposal_needs_confirmation_and_removes_evidence_only(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    project_id = project["projectId"]
    chapter = create_chapter(client, headers, project_id)
    folder = f"20260101T000000000000Z-{chapter['id']}"
    evidence = root / ".recovery" / "quarantine" / folder
    evidence.mkdir(parents=True)
    (evidence / f"{chapter['id']}.log").write_text("{}", encoding="utf-8")
    (evidence / f"{chapter['id']}.checkpoint.json").write_text("{}", encoding="utf-8")

    listed = client.get(
        f"/api/v1/projects/{project_id}/recovery-quarantine", headers=headers
    ).json()["data"]
    assert [item["folder"] for item in listed] == [folder]
    assert listed[0]["createdAt"].startswith("2026-01-01")
    assert set(listed[0]["files"]) == {
        f"{chapter['id']}.log", f"{chapter['id']}.checkpoint.json",
    }

    rejected = client.post(
        f"/api/v1/projects/{project_id}/recovery-quarantine/disposal",
        headers=headers,
        json={"confirmation": "no", "folders": [folder]},
    )
    assert rejected.status_code == 422
    assert evidence.exists()

    disposed = client.post(
        f"/api/v1/projects/{project_id}/recovery-quarantine/disposal",
        headers=headers,
        json={"confirmation": CONFIRM_QUARANTINE, "folders": [folder]},
    )
    assert disposed.status_code == 200, disposed.text
    assert disposed.json()["data"]["removed"] == [f"quarantine/{folder}"]
    assert disposed.json()["data"]["remaining"] == 0
    assert not evidence.exists()
    assert (root / chapter["relativePath"]).exists()


def test_backup_carries_conflict_and_quarantine_evidence(
    client: TestClient, auth_headers: dict[str, str]
):
    # 备份包会在项目根下再嵌一层 payload 目录；Windows 有 MAX_PATH 限制，这里用
    # 浅目录验证「证据进备份」本身，而不是 pytest 临时目录的深度。
    root = Path(tempfile.mkdtemp(prefix="wb-"))
    target = Path(tempfile.mkdtemp(prefix="bk-"))
    try:
        project, headers = open_project(client, auth_headers, root / "作品")
        project_id = project["projectId"]
        chapter = create_chapter(client, headers, project_id)

        conflict_name = "0" * 32 + "-disk.md"
        (root / "作品" / ".recovery" / "conflicts").mkdir(parents=True, exist_ok=True)
        (root / "作品" / ".recovery" / "conflicts" / conflict_name).write_text(
            "磁盘版本", encoding="utf-8"
        )
        folder = f"20260101T000000000000Z-{chapter['id']}"
        quarantined = root / "作品" / ".recovery" / "quarantine" / folder
        quarantined.mkdir(parents=True)
        (quarantined / f"{chapter['id']}.log").write_text("{}", encoding="utf-8")

        backup, _ = create_backup(
            client, headers, project_id, target, "full", None, "backup-evidence"
        )

        paths = {entry["path"] for entry in read_manifest(target, backup["backupId"])["entries"]}
        assert f".recovery/conflicts/{conflict_name}" in paths
        assert f".recovery/quarantine/{folder}/{chapter['id']}.log" in paths
    finally:
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(target, ignore_errors=True)
