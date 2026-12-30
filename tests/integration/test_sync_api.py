"""B3 integration coverage: per-chapter incremental sync, three-way merge, conflicts."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient

from app.contracts.chapter import ChapterMetadata
from app.contracts.sync import SYNC_CONFLICT_CONFIRMATION, SyncChapterEnvelope
from app.domain.text import (
    body_hash,
    count_words,
    normalized_file_hash,
    serialize_markdown,
    split_frontmatter,
)
from app.storage.backup import _read_consistency_view
from app.storage.sync import chapters_dir, project_sync_root, write_envelope
from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_grants_api import issue_grant
from tests.integration.test_versions_api import edit_and_save


BASE_BODY = "甲段。\n\n乙段。\n\n丙段。"


def configure_sync(
    client: TestClient, headers: dict[str, str], pid: str, sync_dir: Path
) -> None:
    grant = issue_grant(client, headers, pid, "backup", sync_dir)
    assert grant.status_code == 201, grant.text
    configured = client.put(
        f"/api/v1/projects/{pid}/cloud-sync/config",
        headers=headers,
        json={
            "directory": str(sync_dir),
            "oneTimeGrant": grant.json()["data"]["token"],
        },
    )
    assert configured.status_code == 200, configured.text


def run_sync(
    client: TestClient,
    headers: dict[str, str],
    pid: str,
    key: str,
    *,
    dry_run: bool = False,
    device_name: str = "",
):
    body: dict = {"dryRun": dry_run}
    if device_name:
        body["deviceName"] = device_name
    return client.post(
        f"/api/v1/projects/{pid}/sync/run",
        headers={**headers, "Idempotency-Key": key},
        json=body,
    )


def resolve_conflict(
    client: TestClient,
    headers: dict[str, str],
    pid: str,
    conflict_id: str,
    resolution: str,
    *,
    key: str,
    confirmation: str = SYNC_CONFLICT_CONFIRMATION,
):
    return client.post(
        f"/api/v1/projects/{pid}/sync/conflicts/{conflict_id}/resolve",
        headers={**headers, "Idempotency-Key": key},
        json={"resolution": resolution, "confirmation": confirmation},
    )


def chapter_view(client: TestClient, headers: dict[str, str], pid: str, cid: str) -> dict:
    response = client.get(
        f"/api/v1/projects/{pid}/chapters/{cid}", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def chapters_root(sync_dir: Path, pid: str) -> Path:
    return chapters_dir(project_sync_root(str(sync_dir), UUID(pid)))


def read_remote(pid: str, sync_dir: Path, chapter_id: str) -> dict:
    path = chapters_root(sync_dir, pid) / f"{chapter_id}.json"
    return json.loads(path.read_text("utf-8"))


def publish_remote(
    sync_dir: Path,
    pid: str,
    chapter_id: str,
    body: str,
    *,
    revision: int,
    writer: str = "另一台电脑",
) -> dict:
    """Simulate another device publishing a canonical chapter file."""

    chapters = chapters_root(sync_dir, pid)
    current = json.loads((chapters / f"{chapter_id}.json").read_text("utf-8"))
    document = split_frontmatter(current["markdown"])
    metadata = ChapterMetadata.model_validate(document.metadata).model_copy(update={
        "word_count": count_words(body),
        "content_hash": body_hash(body),
        "updated_at": datetime.now(timezone.utc),
    })
    markdown = serialize_markdown(
        metadata.model_dump(mode="json", by_alias=True), body
    )
    envelope = SyncChapterEnvelope(
        format=1,
        project_id=UUID(pid),
        chapter_id=chapter_id,
        title=metadata.title,
        volume=metadata.volume,
        order=metadata.order,
        revision=revision,
        file_hash=normalized_file_hash(markdown),
        content_hash=body_hash(body),
        markdown=markdown,
        written_at=datetime.now(timezone.utc),
        writer_device_id="device-other",
        writer_device_name=writer,
    )
    write_envelope(chapters, envelope)
    return envelope.model_dump(mode="json", by_alias=True)


def publish_new_remote(
    sync_dir: Path,
    pid: str,
    chapter_id: str,
    *,
    title: str,
    order: int,
    body: str,
    revision: int = 1,
    writer: str = "另一台电脑",
) -> dict:
    metadata = ChapterMetadata.model_validate({
        "id": chapter_id,
        "title": title,
        "volume": "卷一",
        "order": order,
        "word_count": count_words(body),
        "content_hash": body_hash(body),
        "updated_at": datetime.now(timezone.utc),
    })
    markdown = serialize_markdown(
        metadata.model_dump(mode="json", by_alias=True), body
    )
    envelope = SyncChapterEnvelope(
        format=1,
        project_id=UUID(pid),
        chapter_id=chapter_id,
        title=title,
        volume="卷一",
        order=order,
        revision=revision,
        file_hash=normalized_file_hash(markdown),
        content_hash=body_hash(body),
        markdown=markdown,
        written_at=datetime.now(timezone.utc),
        writer_device_id="device-other",
        writer_device_name=writer,
    )
    write_envelope(chapters_root(sync_dir, pid), envelope)
    return envelope.model_dump(mode="json", by_alias=True)


def setup_chapter(client: TestClient, auth_headers, tmp_path: Path, name: str):
    project_root = tmp_path / name
    project, headers = open_project(client, auth_headers, project_root)
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    saved = edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"], 0,
        BASE_BODY, 0, 0, "sync-base",
    )
    return project_root, pid, headers, chapter, saved


def test_sync_status_upload_dry_run_and_idempotent_replay(
    client: TestClient, auth_headers, tmp_path: Path
):
    project_root, pid, headers, chapter, _saved = setup_chapter(
        client, auth_headers, tmp_path, "设备A作品"
    )
    sync_dir = tmp_path / "OneDrive" / "拾墨同步"

    fresh = client.get(f"/api/v1/projects/{pid}/sync", headers=headers)
    assert fresh.status_code == 200, fresh.text
    status = fresh.json()["data"]
    assert status["configured"] is False
    assert status["localChapters"] == 1
    assert status["remoteChapters"] == 0
    assert status["openConflicts"] == []

    unavailable = run_sync(client, headers, pid, "run-no-config")
    assert unavailable.status_code == 422
    assert unavailable.json()["code"] == "BUSINESS_RULE_FAILED"

    configure_sync(client, headers, pid, sync_dir)
    configured = client.get(f"/api/v1/projects/{pid}/sync", headers=headers).json()["data"]
    assert configured["configured"] is True
    assert configured["directory"] == str(sync_dir)

    preview = run_sync(client, headers, pid, "dry-run-1", dry_run=True)
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()["data"]
    assert preview_data["dryRun"] is True
    assert preview_data["summary"]["pushed"] == 1
    assert preview_data["chapters"][0]["action"] == "pushed"
    assert "预演" in preview_data["chapters"][0]["detail"]
    assert "预演" in preview_data["note"]
    assert not chapters_root(sync_dir, pid).exists()
    assert not (project_root / ".sync" / "state.json").exists()

    pushed = run_sync(client, headers, pid, "run-1", device_name="测试电脑A")
    assert pushed.status_code == 200, pushed.text
    result = pushed.json()["data"]
    assert result["deviceName"] == "测试电脑A"
    assert result["deviceId"].startswith("device-")
    assert result["summary"] == {
        "pushed": 1, "pulled": 0, "merged": 0,
        "inSync": 0, "conflicts": 0, "skipped": 0,
    }
    assert result["chapters"][0]["chapterId"] == chapter["id"]
    assert result["chapters"][0]["detail"] == "首次上传章节"
    assert result["chapters"][0]["revision"] == 1

    remote = read_remote(pid, sync_dir, chapter["id"])
    assert remote["revision"] == 1
    assert remote["writerDeviceName"] == "测试电脑A"
    assert remote["markdown"] == (project_root / chapter["relativePath"]).read_text("utf-8")
    assert "按章增量只交换 05-正文 章节" in result["note"]

    state = json.loads((project_root / ".sync" / "state.json").read_text("utf-8"))
    assert state["chapters"][chapter["id"]]["remoteRevision"] == 1
    assert state["lastResult"]["pushed"] == 1
    assert (project_root / ".sync" / "base" / f"{chapter['id']}.md").is_file()

    replay = run_sync(client, headers, pid, "run-1", device_name="测试电脑A")
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["chapters"][0]["detail"] == "首次上传章节"
    assert read_remote(pid, sync_dir, chapter["id"])["revision"] == 1

    second = run_sync(client, headers, pid, "run-2")
    assert second.status_code == 200, second.text
    assert second.json()["data"]["summary"]["inSync"] == 1
    assert second.json()["data"]["chapters"][0]["action"] == "in_sync"

    final_status = client.get(f"/api/v1/projects/{pid}/sync", headers=headers).json()["data"]
    assert final_status["lastSyncAt"]
    assert final_status["lastResult"]["inSync"] == 1
    assert final_status["localChapters"] == 1
    assert final_status["remoteChapters"] == 1


def test_sync_pull_remote_change_then_merge_disjoint_edits(
    client: TestClient, auth_headers, tmp_path: Path
):
    _root, pid, headers, chapter, _saved = setup_chapter(
        client, auth_headers, tmp_path, "合并作品"
    )
    sync_dir = tmp_path / "同步盘"
    configure_sync(client, headers, pid, sync_dir)
    assert run_sync(client, headers, pid, "m-run-1").status_code == 200

    # Another device updates paragraph 1 -> remote-only change pulls cleanly.
    publish_remote(
        sync_dir, pid, chapter["id"],
        "甲段（云端改）。\n\n乙段。\n\n丙段。",
        revision=2,
    )
    pulled = run_sync(client, headers, pid, "m-run-2")
    assert pulled.status_code == 200, pulled.text
    data = pulled.json()["data"]
    assert data["summary"]["pulled"] == 1
    assert data["chapters"][0]["action"] == "pulled"
    assert "另一台电脑" in data["chapters"][0]["detail"]
    current = chapter_view(client, headers, pid, chapter["id"])
    assert current["body"] == "甲段（云端改）。\n\n乙段。\n\n丙段。"
    state = json.loads((_root / ".sync" / "state.json").read_text("utf-8"))
    assert state["chapters"][chapter["id"]]["remoteRevision"] == 2

    # Now both sides change disjoint paragraphs -> automatic three-way merge.
    body_now = current["body"]
    saved = edit_and_save(
        client, headers, pid, chapter["id"], current["fileHash"], 1,
        "\n\n本地新增第四段。", len(body_now), len(body_now), "sync-local",
    )
    assert saved["fileHash"]
    publish_remote(
        sync_dir, pid, chapter["id"],
        "甲段（云端改）。\n\n乙段（云端改）。\n\n丙段。",
        revision=3,
    )
    merged = run_sync(client, headers, pid, "m-run-3")
    assert merged.status_code == 200, merged.text
    merged_data = merged.json()["data"]
    assert merged_data["summary"]["merged"] == 1
    assert merged_data["chapters"][0]["action"] == "merged"
    assert merged_data["chapters"][0]["detail"] == "双方修改已自动合并"
    assert merged_data["chapters"][0]["revision"] == 4
    merged_body = chapter_view(client, headers, pid, chapter["id"])["body"]
    assert "乙段（云端改）。" in merged_body
    assert "本地新增第四段。" in merged_body
    remote_after = read_remote(pid, sync_dir, chapter["id"])
    assert remote_after["revision"] == 4
    assert "乙段（云端改）。" in remote_after["markdown"]
    assert "本地新增第四段。" in remote_after["markdown"]
    assert run_sync(client, headers, pid, "m-run-4").json()["data"]["summary"]["inSync"] == 1

    # A chapter that exists only in the sync folder is created locally.
    publish_new_remote(
        sync_dir, pid, "c-2", title="第二章", order=2,
        body="第二章正文。\n\n来自另一台电脑。",
    )
    added = run_sync(client, headers, pid, "m-run-5")
    assert added.status_code == 200, added.text
    added_data = added.json()["data"]
    pulled_items = [
        item for item in added_data["chapters"] if item["action"] == "pulled"
    ]
    assert len(pulled_items) == 1
    assert pulled_items[0]["chapterId"] == "c-2"
    assert "从云端新增章节" in pulled_items[0]["detail"]
    second = chapter_view(client, headers, pid, "c-2")
    assert second["body"] == "第二章正文。\n\n来自另一台电脑。"
    listed = client.get(f"/api/v1/projects/{pid}/chapters", headers=headers)
    assert listed.status_code == 200, listed.text
    assert {item["id"] for item in listed.json()["data"]} >= {chapter["id"], "c-2"}


def test_sync_conflict_copies_and_keep_remote_resolution(
    client: TestClient, auth_headers, tmp_path: Path
):
    root, pid, headers, chapter, _saved = setup_chapter(
        client, auth_headers, tmp_path, "冲突作品"
    )
    sync_dir = tmp_path / "冲突同步盘"
    configure_sync(client, headers, pid, sync_dir)
    assert run_sync(client, headers, pid, "c-run-1").status_code == 200

    current = chapter_view(client, headers, pid, chapter["id"])
    start = current["body"].index("乙段。")
    edit_and_save(
        client, headers, pid, chapter["id"], current["fileHash"], 1,
        "乙段（本地改）。", start, start + len("乙段。"), "sync-local-edit",
    )
    publish_remote(
        sync_dir, pid, chapter["id"],
        "甲段。\n\n乙段（云端改）。\n\n丙段。",
        revision=2,
    )
    conflicted = run_sync(client, headers, pid, "c-run-2")
    assert conflicted.status_code == 200, conflicted.text
    data = conflicted.json()["data"]
    assert data["summary"]["conflicts"] == 1
    item = data["chapters"][0]
    assert item["action"] == "conflict"
    conflict_id = item["conflictId"]
    assert conflict_id.startswith("sync-")
    assert "冲突副本" in item["detail"]
    assert len(data["openConflicts"]) == 1
    conflict = data["openConflicts"][0]
    assert conflict["chapterId"] == chapter["id"]
    assert conflict["chapterTitle"] == "第一章"
    assert conflict["status"] == "open"
    assert conflict["remoteDeviceName"] == "另一台电脑"
    assert conflict["remoteRevision"] == 2
    assert conflict["localCopy"].startswith(".recovery/conflicts/")
    assert conflict["remoteCopy"].startswith(".recovery/conflicts/")

    local_copy = (root / conflict["localCopy"]).read_text("utf-8")
    remote_copy = (root / conflict["remoteCopy"]).read_text("utf-8")
    assert "乙段（本地改）。" in local_copy
    assert "乙段（云端改）。" in remote_copy
    # Neither side is overwritten by the conflict itself.
    assert "乙段（本地改）。" in chapter_view(client, headers, pid, chapter["id"])["body"]
    assert "乙段（云端改）。" in read_remote(pid, sync_dir, chapter["id"])["markdown"]

    listed = client.get(f"/api/v1/projects/{pid}/conflict-copies", headers=headers)
    assert listed.status_code == 200, listed.text
    copies = listed.json()["data"]
    assert {copy["kind"] for copy in copies} == {"sync"}
    assert len(copies) == 2
    copy_name = Path(conflict["localCopy"]).name
    detail = client.get(
        f"/api/v1/projects/{pid}/conflict-copies/{copy_name}", headers=headers
    ).json()["data"]
    assert detail["kind"] == "sync"
    assert detail["chapterId"] == chapter["id"]
    assert detail["binary"] is False
    assert "乙段（本地改）。" in detail["body"]

    # Unresolved conflicts block that chapter until the author decides.
    rerun = run_sync(client, headers, pid, "c-run-3")
    assert rerun.status_code == 200
    rerun_data = rerun.json()["data"]
    assert rerun_data["summary"]["skipped"] == 1
    assert "存在未解决的同步冲突" in rerun_data["chapters"][0]["detail"]
    assert len(rerun_data["openConflicts"]) == 1

    wrong = resolve_conflict(
        client, headers, pid, conflict_id, "keep_remote",
        key="resolve-bad", confirmation="确认",
    )
    assert wrong.status_code == 422

    missing = resolve_conflict(
        client, headers, pid, "sync-" + "0" * 32, "keep_remote", key="resolve-missing"
    )
    assert missing.status_code == 404

    resolved = resolve_conflict(
        client, headers, pid, conflict_id, "keep_remote", key="resolve-1"
    )
    assert resolved.status_code == 200, resolved.text
    resolved_data = resolved.json()["data"]
    assert resolved_data["conflict"]["status"] == "resolved_remote"
    assert resolved_data["remoteRevision"] == 2
    assert "以云端版本为准" in resolved_data["note"]
    assert resolved_data["chapter"]["body"] == "甲段。\n\n乙段（云端改）。\n\n丙段。"

    again = resolve_conflict(
        client, headers, pid, conflict_id, "keep_local", key="resolve-2"
    )
    assert again.status_code == 422
    assert "已处理" in again.json()["message"]

    status = client.get(f"/api/v1/projects/{pid}/sync", headers=headers).json()["data"]
    assert status["openConflicts"] == []
    after = run_sync(client, headers, pid, "c-run-4")
    assert after.json()["data"]["summary"]["inSync"] == 1
    # Both preserved copies stay on disk even after resolution.
    assert (root / conflict["localCopy"]).is_file()
    assert (root / conflict["remoteCopy"]).is_file()


def test_sync_conflict_keep_local_publishes_local_version(
    client: TestClient, auth_headers, tmp_path: Path
):
    _root, pid, headers, chapter, _saved = setup_chapter(
        client, auth_headers, tmp_path, "本地优先作品"
    )
    sync_dir = tmp_path / "本地优先同步盘"
    configure_sync(client, headers, pid, sync_dir)
    assert run_sync(client, headers, pid, "l-run-1").status_code == 200
    current = chapter_view(client, headers, pid, chapter["id"])
    start = current["body"].index("乙段。")
    edit_and_save(
        client, headers, pid, chapter["id"], current["fileHash"], 1,
        "乙段（本地优先）。", start, start + len("乙段。"), "local-first",
    )
    publish_remote(
        sync_dir, pid, chapter["id"],
        "甲段。\n\n乙段（云端另一版）。\n\n丙段。",
        revision=2,
    )
    conflicted = run_sync(client, headers, pid, "l-run-2").json()["data"]
    conflict_id = conflicted["chapters"][0]["conflictId"]
    assert conflict_id

    resolved = resolve_conflict(
        client, headers, pid, conflict_id, "keep_local", key="l-resolve-1"
    )
    assert resolved.status_code == 200, resolved.text
    data = resolved.json()["data"]
    assert data["conflict"]["status"] == "resolved_local"
    assert data["remoteRevision"] == 3
    assert "以本地版本为准" in data["note"]
    remote = read_remote(pid, sync_dir, chapter["id"])
    assert remote["revision"] == 3
    assert "乙段（本地优先）。" in remote["markdown"]
    assert "乙段（云端另一版）。" not in remote["markdown"]
    assert "乙段（本地优先）。" in data["chapter"]["body"]

    status = client.get(f"/api/v1/projects/{pid}/sync", headers=headers).json()["data"]
    assert status["openConflicts"] == []
    assert run_sync(client, headers, pid, "l-run-3").json()["data"]["summary"]["inSync"] == 1


def test_sync_guards_corrupt_remote_and_backup_exclusion(
    client: TestClient, auth_headers, tmp_path: Path
):
    root, pid, headers, chapter, _saved = setup_chapter(
        client, auth_headers, tmp_path, "防护作品"
    )
    sync_dir = tmp_path / "防护同步盘"

    no_csrf = client.post(
        f"/api/v1/projects/{pid}/sync/run",
        headers={
            "Authorization": auth_headers["Authorization"],
            "X-Page-Token": headers["X-Page-Token"],
            "Idempotency-Key": "no-csrf",
        },
        json={},
    )
    assert no_csrf.status_code == 401

    configure_sync(client, headers, pid, sync_dir)
    missing_key = client.post(
        f"/api/v1/projects/{pid}/sync/run", headers=headers, json={}
    )
    assert missing_key.status_code == 400
    assert missing_key.json()["code"] == "VALIDATION_FAILED"
    assert run_sync(client, headers, pid, "g-run-1").status_code == 200

    # Corrupt remote file: skipped without overwriting either side.
    remote_path = chapters_root(sync_dir, pid) / f"{chapter['id']}.json"
    remote_path.write_text("{broken json", encoding="utf-8")
    skipped = run_sync(client, headers, pid, "g-run-2")
    assert skipped.status_code == 200, skipped.text
    skipped_data = skipped.json()["data"]
    assert skipped_data["summary"]["skipped"] == 1
    assert skipped_data["chapters"][0]["action"] == "skipped"
    assert "云端同步文件无效" in skipped_data["chapters"][0]["detail"]
    assert chapter_view(client, headers, pid, chapter["id"])["body"] == BASE_BODY
    assert remote_path.read_text("utf-8") == "{broken json"

    # Device-local sync state never enters backups; sync conflict copies do.
    conflict_dir = root / ".recovery" / "conflicts"
    conflict_dir.mkdir(parents=True, exist_ok=True)
    sample = conflict_dir / ("a" * 32 + "-sync-local.md")
    sample.write_text(
        (root / chapter["relativePath"]).read_text("utf-8"), encoding="utf-8"
    )
    snapshot = _read_consistency_view(root)
    assert all(not path.startswith(".sync/") for path in snapshot)
    assert f".recovery/conflicts/{sample.name}" in snapshot
