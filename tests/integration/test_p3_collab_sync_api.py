"""P3-23 cloud folder sync + P3-26 collaborative review notes APIs."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_grants_api import issue_grant


def test_cloud_sync_configure_push_status_and_pull(client: TestClient, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "云同步作品")
    pid = project["projectId"]
    create_chapter(client, headers, pid)
    sync_dir = tmp_path / "OneDrive" / "拾墨同步"

    fresh = client.get(f"/api/v1/projects/{pid}/cloud-sync", headers=headers)
    assert fresh.status_code == 200
    assert fresh.json()["data"]["configured"] is False

    grant = issue_grant(client, headers, pid, "backup", sync_dir)
    assert grant.status_code == 201, grant.text
    configured = client.put(
        f"/api/v1/projects/{pid}/cloud-sync/config",
        headers=headers,
        json={"directory": str(sync_dir), "oneTimeGrant": grant.json()["data"]["token"]},
    )
    assert configured.status_code == 200, configured.text
    assert configured.json()["data"]["configured"] is True

    pushed = client.post(f"/api/v1/projects/{pid}/cloud-sync/push", headers=headers)
    assert pushed.status_code == 201, pushed.text
    backup = pushed.json()["data"]
    assert backup["fileCount"] >= 1
    assert (sync_dir / "拾墨云同步" / pid / backup["backupId"]).is_dir()

    status = client.get(f"/api/v1/projects/{pid}/cloud-sync", headers=headers).json()["data"]
    assert status["lastAction"] == "push"
    assert status["lastBackupId"] == backup["backupId"]
    assert len(status["remoteBackups"]) == 1
    assert status["latestRemoteAt"]

    destination = tmp_path / "恢复到本地" / "云同步恢复"
    restore_grant = issue_grant(client, headers, pid, "restore", destination)
    assert restore_grant.status_code == 201, restore_grant.text
    pulled = client.post(
        f"/api/v1/projects/{pid}/cloud-sync/pull",
        headers=headers,
        json={
            "destination": str(destination),
            "oneTimeGrant": restore_grant.json()["data"]["token"],
        },
    )
    assert pulled.status_code == 201, pulled.text
    restored = pulled.json()["data"]
    assert restored["verified"] is True
    assert restored["backupId"] == backup["backupId"]
    assert (destination / "project.json").is_file()
    assert restored["projectId"] != pid

    overlap = client.put(
        f"/api/v1/projects/{pid}/cloud-sync/config",
        headers=headers,
        json={"directory": str(tmp_path / "云同步作品"), "oneTimeGrant": "bad"},
    )
    assert overlap.status_code in (403, 422)

    after_pull = client.get(f"/api/v1/projects/{pid}/cloud-sync", headers=headers).json()["data"]
    assert after_pull["lastAction"] == "pull"


def test_review_notes_crud_export_import_dedupe(client: TestClient, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "审稿作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)

    empty = client.get(f"/api/v1/projects/{pid}/review-notes", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["data"]["notes"] == []

    created = client.post(
        f"/api/v1/projects/{pid}/review-notes",
        headers=headers,
        json={
            "chapterId": chapter["id"], "author": "编辑甲",
            "quote": "雨夜里的灯", "body": "节奏偏慢，建议压缩。",
        },
    )
    assert created.status_code == 201, created.text
    note = created.json()["data"]["notes"][0]
    assert note["id"].startswith("rn-")
    assert note["status"] == "open"
    assert note["author"] == "编辑甲"

    missing = client.post(
        f"/api/v1/projects/{pid}/review-notes",
        headers=headers,
        json={"chapterId": "c-999", "body": "无此章"},
    )
    assert missing.status_code == 404

    package = client.get(f"/api/v1/projects/{pid}/review-notes/package", headers=headers)
    assert package.status_code == 200
    exported = package.json()["data"]
    assert exported["projectName"] == project["name"]
    assert len(exported["notes"]) == 1

    imported = client.post(
        f"/api/v1/projects/{pid}/review-notes/import",
        headers=headers,
        json={"notes": [
            {"chapterId": chapter["id"], "author": "编辑甲", "quote": "雨夜里的灯", "body": "节奏偏慢，建议压缩。"},
            {"chapterId": chapter["id"], "author": "书友乙", "quote": "", "body": "对话很有张力。"},
            {"chapterId": "c-999", "author": "无效", "quote": "", "body": "跳过"},
        ]},
    )
    assert imported.status_code == 200, imported.text
    result = imported.json()["data"]
    assert result["imported"] == 1
    assert result["skipped"] == 2
    assert len(result["document"]["notes"]) == 2

    resolved = client.patch(
        f"/api/v1/projects/{pid}/review-notes/{note['id']}",
        headers=headers,
        json={"status": "resolved"},
    )
    assert resolved.status_code == 200
    assert next(
        item for item in resolved.json()["data"]["notes"] if item["id"] == note["id"]
    )["status"] == "resolved"

    deleted = client.delete(
        f"/api/v1/projects/{pid}/review-notes/{note['id']}", headers=headers
    )
    assert deleted.status_code == 200
    assert all(item["id"] != note["id"] for item in deleted.json()["data"]["notes"])
    assert (tmp_path / "审稿作品" / "06-审稿" / "review-notes.json").is_file()