"""Integration tests for the S1 bible single-source setting API."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.storage.repositories import (
    BIBLE_PATH,
    CHARACTER_LIBRARY_PATH,
    NAME_DICT_PATH,
    WORLDVIEW_PATH,
)
from tests.conftest import create_project


def open_project(client: TestClient, headers: dict, root: Path):
    project = create_project(client, headers, root)
    session = client.post(
        f"/api/v1/projects/{project['projectId']}/sessions", headers=headers
    ).json()["data"]
    return project, {**headers, "X-Page-Token": session["pageToken"]}


def create_entry(client, headers, project_id, payload, key="create-entry-1"):
    response = client.post(
        f"/api/v1/projects/{project_id}/bible/entries",
        headers={**headers, "Idempotency-Key": key},
        json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_读空圣经_返回空条目列表(client, auth_headers, tmp_path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    response = client.get(f"/api/v1/projects/{project['projectId']}/bible", headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["entries"] == []
    assert data["sourceHash"]


def test_新增世界观条目_圣经与派生物同事务落盘(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    result = create_entry(
        client, headers, project["projectId"],
        {"type": "worldview", "name": "雾都", "aliases": ["雾港"], "fields": {"时代": "蒸汽朋克"}, "body": "浓雾港口。"},
    )
    assert len(result["entries"]) == 1
    assert result["entries"][0]["name"] == "雾都"

    bible_text = (root / BIBLE_PATH).read_text("utf-8")
    assert "雾都" in bible_text
    derivative = (root / WORLDVIEW_PATH).read_text("utf-8")
    assert "雾都" in derivative and "sourceHash" in derivative
    name_dict = json.loads((root / NAME_DICT_PATH).read_text("utf-8"))
    assert name_dict["entries"][0]["name"] == "雾都"

    # Derivative sourceHash must match the normalized bible sourceHash.
    response = client.get(f"/api/v1/projects/{project['projectId']}/settings/derivatives", headers=headers)
    derivatives = response.json()["data"]
    worldview = next(item for item in derivatives if item["kind"] == "worldview")
    assert worldview["stale"] is False


def test_新增人物与时间线条目_派生物按类型分流(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    create_entry(client, headers, project["projectId"],
                 {"type": "character", "name": "林岚", "aliases": ["岚子"]}, "c1")
    create_entry(client, headers, project["projectId"],
                 {"type": "timeline", "name": "序章事件"}, "c2")

    character_file = (root / CHARACTER_LIBRARY_PATH).read_text("utf-8")
    assert "林岚" in character_file
    worldview_file = (root / WORLDVIEW_PATH).read_text("utf-8")
    assert "林岚" not in worldview_file


def test_更新条目_仅更新字段也应成功(client, auth_headers, tmp_path):
    project, headers = open_project(client, auth_headers, tmp_path / "字段更新")
    pid = project["projectId"]
    created = create_entry(client, headers, pid,
                           {"type": "character", "name": "陆沉", "fields": {"定位": "主角"}}, "c1")
    entry_id = created["entries"][0]["id"]
    response = client.patch(
        f"/api/v1/projects/{pid}/bible/entries/{entry_id}",
        headers={**headers, "Idempotency-Key": "field-update"},
        json={"fields": {"定位": "反派 / 幕后掌柜"}},
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["entries"][0]["fields"]["定位"] == "反派 / 幕后掌柜"


def test_更新条目_派生物sourceHash同步更新(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    created = create_entry(client, headers, project["projectId"],
                           {"type": "worldview", "name": "雾都"}, "c1")
    entry_id = created["entries"][0]["id"]
    first_hash = created["sourceHash"]

    response = client.patch(
        f"/api/v1/projects/{project['projectId']}/bible/entries/{entry_id}",
        headers={**headers, "Idempotency-Key": "u1"},
        json={"name": "新雾都", "body": "更新后的描述"},
    )
    assert response.status_code == 200, response.text
    updated = response.json()["data"]
    assert updated["sourceHash"] != first_hash
    assert updated["entries"][0]["name"] == "新雾都"

    derivatives = client.get(
        f"/api/v1/projects/{project['projectId']}/settings/derivatives", headers=headers
    ).json()["data"]
    assert all(item["stale"] is False for item in derivatives)


def test_删除条目_需确认且派生物同步移除(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    created = create_entry(client, headers, project["projectId"],
                           {"type": "worldview", "name": "雾都"}, "c1")
    entry_id = created["entries"][0]["id"]

    rejected = client.request(
        "DELETE",
        f"/api/v1/projects/{project['projectId']}/bible/entries/{entry_id}",
        headers={**headers, "Idempotency-Key": "d1"},
        json={"confirmation": "不确认"},
    )
    assert rejected.status_code == 422

    deleted = client.request(
        "DELETE",
        f"/api/v1/projects/{project['projectId']}/bible/entries/{entry_id}",
        headers={**headers, "Idempotency-Key": "d2"},
        json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["entries"] == []
    retried = client.request(
        "DELETE",
        f"/api/v1/projects/{project['projectId']}/bible/entries/{entry_id}",
        headers={**headers, "Idempotency-Key": "d2"},
        json={"confirmation": "确认删除"},
    )
    assert retried.status_code == 200
    assert retried.json()["data"] == deleted.json()["data"]
    derivative = (root / WORLDVIEW_PATH).read_text("utf-8")
    assert "雾都" not in derivative


def test_同幂等键重试_返回首次结果(client, auth_headers, tmp_path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    payload = {"type": "worldview", "name": "雾都"}
    first = create_entry(client, headers, project["projectId"], payload, "same-key")
    second = client.post(
        f"/api/v1/projects/{project['projectId']}/bible/entries",
        headers={**headers, "Idempotency-Key": "same-key"},
        json=payload,
    ).json()["data"]
    assert first["sourceHash"] == second["sourceHash"]
    assert len(second["entries"]) == 1


def test_同幂等键不同请求_返回409且不写入(client, auth_headers, tmp_path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    create_entry(
        client, headers, project["projectId"], {"type": "worldview", "name": "首次"}, "shared"
    )

    response = client.post(
        f"/api/v1/projects/{project['projectId']}/bible/entries",
        headers={**headers, "Idempotency-Key": "shared"},
        json={"type": "worldview", "name": "不同请求"},
    )

    assert response.status_code == 409
    bible = client.get(
        f"/api/v1/projects/{project['projectId']}/bible", headers=headers
    ).json()["data"]
    assert [entry["name"] for entry in bible["entries"]] == ["首次"]


def test_派生物外部篡改_体检标过期_重建后恢复(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    create_entry(client, headers, project["projectId"],
                 {"type": "worldview", "name": "雾都"}, "c1")

    derivative_path = root / WORLDVIEW_PATH
    original = derivative_path.read_text("utf-8")
    derivative_path.write_text(original.replace("sourceHash:", "sourceHash: tampered\n# "), encoding="utf-8")

    health = client.get(f"/api/v1/projects/{project['projectId']}/health", headers=headers).json()["data"]
    codes = {issue["code"] for issue in health["issues"]}
    assert "DERIVATIVE_STALE" in codes

    client.post(
        f"/api/v1/projects/{project['projectId']}/settings/regenerate",
        headers={**headers, "Idempotency-Key": "r1"},
    )
    health_after = client.get(f"/api/v1/projects/{project['projectId']}/health", headers=headers).json()["data"]
    assert "DERIVATIVE_STALE" not in {issue["code"] for issue in health_after["issues"]}


def test_坏引用_健康检查报错(client, auth_headers, tmp_path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    create_entry(client, headers, project["projectId"],
                 {"type": "character", "name": "林岚", "refs": ["s-999"]}, "c1")
    health = client.get(f"/api/v1/projects/{project['projectId']}/health", headers=headers).json()["data"]
    assert "BROKEN_REF" in {issue["code"] for issue in health["issues"]}


def test_跨项目page_token访问_拒绝(client, auth_headers, tmp_path):
    project_a, headers_a = open_project(client, auth_headers, tmp_path / "作品A")
    project_b, headers_b = open_project(client, auth_headers, tmp_path / "作品B")
    # Use A's page token against B's project id.
    response = client.get(
        f"/api/v1/projects/{project_b['projectId']}/bible",
        headers=headers_a,
    )
    assert response.status_code in (401, 403)


def test_打开旧项目_自动创建S1目录(client, auth_headers, tmp_path):
    root = tmp_path / "旧作品"
    project, headers = open_project(client, auth_headers, root)
    assert (root / "01-设定").is_dir()
    assert (root / "02-人物").is_dir()
    assert (root / "03-时间线").is_dir()
