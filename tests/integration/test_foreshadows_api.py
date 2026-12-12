"""Integration tests for the foreshadow ledger and resolution reminders."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_versions_api import edit_and_save


def prepare_chapter(client, headers, project_id, body="林岚握紧旧钥匙。"):
    chapter = create_chapter(client, headers, project_id)
    edit_and_save(
        client, headers, project_id, chapter["id"], chapter["fileHash"], 0,
        body, 0, 0, "foreshadow-body",
    )
    return chapter


def create_foreshadow(client, headers, project_id, chapter_id, key="foreshadow-1", **overrides):
    payload = {
        "type": "物品", "plantedChapterId": chapter_id, "plantedExcerpt": "旧钥匙",
        "entityRefs": [], "expectedVolume": "卷一", "expectedChapterStart": 1,
        "expectedChapterEnd": 2, "importance": "高", "notes": "后续开门",
        **overrides,
    }
    response = client.post(
        f"/api/v1/projects/{project_id}/foreshadows",
        headers={**headers, "Idempotency-Key": key}, json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_create_foreshadow_persists_reversible_excerpt_and_setting_refs(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = prepare_chapter(client, headers, project["projectId"])
    setting = client.post(
        f"/api/v1/projects/{project['projectId']}/bible/entries",
        headers={**headers, "Idempotency-Key": "setting"},
        json={"type": "worldview", "name": "旧钥匙"},
    )
    setting_id = setting.json()["data"]["entries"][0]["id"]
    view = create_foreshadow(
        client, headers, project["projectId"], chapter["id"], entityRefs=[setting_id]
    )
    assert view["entry"]["entityRefs"] == [setting_id]
    assert view["plantedParagraph"] == 0
    ledger = (root / "09-伏笔/台账.md").read_text("utf-8")
    assert "旧钥匙" in ledger and chapter["id"] in ledger


def test_invalid_excerpt_or_unknown_entity_is_rejected_without_ledger_write(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = prepare_chapter(client, headers, project["projectId"])
    for key, overrides in (
        ("bad-excerpt", {"plantedExcerpt": "不存在"}),
        ("bad-ref", {"entityRefs": ["s-missing"]}),
    ):
        response = client.post(
            f"/api/v1/projects/{project['projectId']}/foreshadows",
            headers={**headers, "Idempotency-Key": key},
            json={"type": "物品", "plantedChapterId": chapter["id"],
                  "plantedExcerpt": "旧钥匙", **overrides},
        )
        assert response.status_code in (404, 422)
    assert not (root / "09-伏笔/台账.md").exists()


def test_due_reminder_and_confirmed_resolution(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    first = prepare_chapter(client, headers, project["projectId"])
    view = create_foreshadow(
        client, headers, project["projectId"], first["id"], expectedChapterStart=2
    )
    foreshadow_id = view["entry"]["id"]
    assert client.get(
        f"/api/v1/projects/{project['projectId']}/foreshadow-reminders/{first['id']}",
        headers=headers,
    ).json()["data"] == []
    second = create_chapter(client, headers, project["projectId"], "create-chapter-2")
    reminders = client.get(
        f"/api/v1/projects/{project['projectId']}/foreshadow-reminders/{second['id']}",
        headers=headers,
    ).json()["data"]
    assert [item["entry"]["id"] for item in reminders] == [foreshadow_id]
    resolved = client.post(
        f"/api/v1/projects/{project['projectId']}/foreshadows/{foreshadow_id}/resolution",
        headers={**headers, "Idempotency-Key": "resolve"},
        json={"resolvedChapterId": second["id"], "confirmation": "确认回收"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["data"]["entry"]["status"] == "已回收"
    assert client.get(
        f"/api/v1/projects/{project['projectId']}/foreshadow-reminders/{second['id']}",
        headers=headers,
    ).json()["data"] == []


def test_update_and_delete_are_idempotent(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = prepare_chapter(client, headers, project["projectId"], "旧钥匙与铜锁。")
    view = create_foreshadow(client, headers, project["projectId"], chapter["id"])
    foreshadow_id = view["entry"]["id"]
    updated = client.patch(
        f"/api/v1/projects/{project['projectId']}/foreshadows/{foreshadow_id}",
        headers={**headers, "Idempotency-Key": "update"},
        json={"plantedExcerpt": "铜锁", "notes": "修改备注"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["entry"]["plantedExcerpt"] == "铜锁"
    request = {
        "headers": {**headers, "Idempotency-Key": "delete"},
        "json": {"confirmation": "确认删除"},
    }
    url = f"/api/v1/projects/{project['projectId']}/foreshadows/{foreshadow_id}"
    first = client.request("DELETE", url, **request)
    retry = client.request("DELETE", url, **request)
    assert first.status_code == retry.status_code == 200
    assert first.json() == retry.json()


def test_changed_idempotency_payload_is_rejected(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = prepare_chapter(client, headers, project["projectId"])
    create_foreshadow(client, headers, project["projectId"], chapter["id"], "shared")
    response = client.post(
        f"/api/v1/projects/{project['projectId']}/foreshadows",
        headers={**headers, "Idempotency-Key": "shared"},
        json={"type": "事件", "plantedChapterId": chapter["id"], "plantedExcerpt": "旧钥匙"},
    )
    assert response.status_code == 409


def test_corrupt_ledger_triggers_health_error_and_read_only_on_next_session(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = prepare_chapter(client, headers, project["projectId"])
    create_foreshadow(client, headers, project["projectId"], chapter["id"])
    (root / "09-伏笔/台账.md").write_text("corrupt", encoding="utf-8")
    health = client.get(f"/api/v1/projects/{project['projectId']}/health", headers=headers)
    assert "FORESHADOW_INVALID" in {item["code"] for item in health.json()["data"]["issues"]}
    session = client.post(f"/api/v1/projects/{project['projectId']}/sessions", headers=headers)
    assert session.json()["data"]["readOnly"] is True
    assert "FORESHADOW_INVALID" in session.json()["data"]["readOnlyReasons"]
