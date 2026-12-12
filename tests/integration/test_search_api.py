"""Integration tests for S1 materials, name matching, and rebuildable FTS."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_versions_api import edit_and_save


def create_material(client, headers, project_id, body="雾都档案", key="material-1"):
    response = client.post(
        f"/api/v1/projects/{project_id}/materials",
        headers={**headers, "Idempotency-Key": key},
        json={"title": "城市资料", "tags": ["地点"], "body": body},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_material_create_update_delete_uses_journal_and_if_match(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    created = create_material(client, headers, project["projectId"])
    material = created["material"]
    assert created["indexUpdated"] is True
    assert (root / material["path"]).read_text("utf-8") == "雾都档案"
    assert json.loads((root / "08-素材/index.json").read_text("utf-8"))["materials"]

    stale = client.patch(
        f"/api/v1/projects/{project['projectId']}/materials/{material['id']}",
        headers={**headers, "Idempotency-Key": "stale", "If-Match": "0" * 64},
        json={"body": "旧编辑"},
    )
    assert stale.status_code == 409

    updated = client.patch(
        f"/api/v1/projects/{project['projectId']}/materials/{material['id']}",
        headers={**headers, "Idempotency-Key": "update", "If-Match": material["fileHash"]},
        json={"title": "新城档案", "body": "新雾都"},
    )
    assert updated.status_code == 200, updated.text
    current = updated.json()["data"]["material"]
    deleted = client.request(
        "DELETE",
        f"/api/v1/projects/{project['projectId']}/materials/{material['id']}",
        headers={**headers, "Idempotency-Key": "delete", "If-Match": current["fileHash"]},
        json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 200, deleted.text
    assert not (root / material["path"]).exists()
    assert client.get(
        f"/api/v1/projects/{project['projectId']}/materials", headers=headers
    ).json()["data"] == []


def test_chinese_search_covers_chapters_materials_settings_and_filters(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    edit_and_save(
        client, headers, project["projectId"], chapter["id"], chapter["fileHash"],
        0, "林岚在雾都醒来。", 0, 0, "search-chapter",
    )
    create_material(client, headers, project["projectId"], "雾都的蒸汽管道。")
    setting = client.post(
        f"/api/v1/projects/{project['projectId']}/bible/entries",
        headers={**headers, "Idempotency-Key": "setting"},
        json={"type": "worldview", "name": "雾都", "aliases": ["雾港"]},
    )
    assert setting.status_code == 201

    response = client.get(
        f"/api/v1/projects/{project['projectId']}/search",
        headers=headers, params={"query": "雾都", "limit": 10},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert {item["kind"] for item in data} == {"chapter", "material", "setting"}
    chapter_only = client.get(
        f"/api/v1/projects/{project['projectId']}/search",
        headers=headers, params={"query": "林岚", "kind": "chapter", "volume": "卷一"},
    ).json()["data"]
    assert [item["resourceId"] for item in chapter_only] == [chapter["id"]]


def test_name_dictionary_matching_uses_aliases_without_recomputing_setting_authority(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    created = client.post(
        f"/api/v1/projects/{project['projectId']}/bible/entries",
        headers={**headers, "Idempotency-Key": "name-setting"},
        json={"type": "character", "name": "林岚", "aliases": ["岚子"]},
    )
    entry_id = created.json()["data"]["entries"][0]["id"]
    response = client.post(
        f"/api/v1/projects/{project['projectId']}/name-matches",
        headers=headers, json={"text": "林岚和岚子同行，林岚回头。"},
    )
    assert response.status_code == 200, response.text
    match = response.json()["data"][0]
    assert match["settingId"] == entry_id
    assert match["count"] == 3
    assert match["matchedTerms"] == ["林岚", "岚子"]


def test_deleted_or_corrupt_index_rebuilds_from_authoritative_files(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    create_material(client, headers, project["projectId"], "可重建的雾都资料")
    index_path = root / ".index.db"
    index_path.unlink()
    assert client.get(
        f"/api/v1/projects/{project['projectId']}/search",
        headers=headers, params={"query": "雾都"},
    ).json()["data"]

    index_path.write_bytes(b"not-a-sqlite-database")
    health = client.get(f"/api/v1/projects/{project['projectId']}/health", headers=headers)
    assert "INDEX_REBUILD_REQUIRED" in {item["code"] for item in health.json()["data"]["issues"]}
    rebuilt = client.post(
        f"/api/v1/projects/{project['projectId']}/search/index-rebuilds",
        headers={**headers, "Idempotency-Key": "rebuild"},
    )
    assert rebuilt.status_code == 200, rebuilt.text
    assert rebuilt.json()["data"]["documentCount"] >= 1


def test_index_failure_after_commit_does_not_roll_back_material(
    client: TestClient, auth_headers: dict, tmp_path: Path, monkeypatch
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    monkeypatch.setattr(client.app.state.search_service, "_try_synchronize", lambda context: False)
    created = create_material(client, headers, project["projectId"], "权威内容已保存")
    assert created["indexUpdated"] is False
    assert (root / created["material"]["path"]).read_text("utf-8") == "权威内容已保存"


def test_search_is_project_isolated_and_idempotency_rejects_changed_payload(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project_a, headers_a = open_project(client, auth_headers, tmp_path / "作品A")
    create_material(client, headers_a, project_a["projectId"], "甲书秘密")
    project_b, headers_b = open_project(client, auth_headers, tmp_path / "作品B")
    create_material(client, headers_b, project_b["projectId"], "乙书公开")
    result_b = client.get(
        f"/api/v1/projects/{project_b['projectId']}/search",
        headers=headers_b, params={"query": "秘密"},
    ).json()["data"]
    assert result_b == []
    conflict = client.post(
        f"/api/v1/projects/{project_b['projectId']}/materials",
        headers={**headers_b, "Idempotency-Key": "material-1"},
        json={"title": "不同请求", "tags": [], "body": "变化"},
    )
    assert conflict.status_code == 409


def test_material_validation_rejects_unknown_fields_and_empty_patch(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    invalid = client.post(
        f"/api/v1/projects/{project['projectId']}/materials",
        headers={**headers, "Idempotency-Key": "invalid"},
        json={"title": "资料", "body": "正文", "unexpected": True},
    )
    assert invalid.status_code == 400
    created = create_material(client, headers, project["projectId"], key="valid")
    material = created["material"]
    empty_patch = client.patch(
        f"/api/v1/projects/{project['projectId']}/materials/{material['id']}",
        headers={**headers, "Idempotency-Key": "empty", "If-Match": material["fileHash"]},
        json={},
    )
    assert empty_patch.status_code == 400
