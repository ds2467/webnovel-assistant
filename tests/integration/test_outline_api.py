"""Integration tests for the S1 outline & chapter-card API (#5)."""

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app.storage.outline_repository import card_relative_path
from app.storage.repositories import OUTLINE_PATH
from tests.conftest import create_project


def open_project(client: TestClient, headers: dict, root: Path):
    project = create_project(client, headers, root)
    session = client.post(
        f"/api/v1/projects/{project['projectId']}/sessions", headers=headers
    ).json()["data"]
    return project, {**headers, "X-Page-Token": session["pageToken"]}


def create_chapter(client: TestClient, headers: dict, project_id: str, title="第一章") -> dict:
    response = client.post(
        f"/api/v1/projects/{project_id}/chapters",
        headers={**headers, "Idempotency-Key": uuid4().hex},
        json={"title": title, "volume": "卷一"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def patch_card(client, headers, project_id, chapter_id, payload, key):
    return client.patch(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/card",
        headers={**headers, "Idempotency-Key": key},
        json=payload,
    )


def test_读空大纲_返回空卷列表(client, auth_headers, tmp_path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    response = client.get(f"/api/v1/projects/{project['projectId']}/outline", headers=headers)
    assert response.status_code == 200
    assert response.json()["data"]["volumes"] == []


def test_更新大纲_落盘且往返一致(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    payload = {
        "volumes": [
            {
                "title": "卷一 | 雾都初起",
                "summary": "林岚来到雾都。",
                "chapters": [{"title": "第01章 | 雾中来客", "summary": "抵达雾都。"}],
            }
        ]
    }
    response = client.patch(
        f"/api/v1/projects/{project['projectId']}/outline",
        headers={**headers, "Idempotency-Key": "o1"},
        json=payload,
    )
    assert response.status_code == 200, response.text
    outline_text = (root / OUTLINE_PATH).read_text("utf-8")
    assert "卷一 | 雾都初起" in outline_text
    assert "第01章 | 雾中来客" in outline_text
    got = client.get(f"/api/v1/projects/{project['projectId']}/outline", headers=headers).json()["data"]
    assert got["volumes"][0]["title"] == "卷一 | 雾都初起"
    assert got["volumes"][0]["chapters"][0]["summary"] == "抵达雾都。"


def test_章卡upsert_绑定章节且落盘(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    cid = chapter["id"]
    response = patch_card(
        client, headers, project["projectId"], cid,
        {"goal": "引出主线", "pov": "林岚", "summary": "情节要点。"}, "card1",
    )
    assert response.status_code == 200, response.text
    card_text = (root / card_relative_path(cid)).read_text("utf-8")
    assert "引出主线" in card_text
    got = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{cid}/card", headers=headers
    ).json()["data"]
    assert got["goal"] == "引出主线"
    assert got["chapterId"] == cid
    assert "情节要点" in got["summary"]


def test_章卡upsert_章节不存在_404(client, auth_headers, tmp_path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    response = patch_card(client, headers, project["projectId"], "c-999", {"goal": "x"}, "card1")
    assert response.status_code == 404


def test_章卡删除_需确认且文件移除(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    cid = chapter["id"]
    patch_card(client, headers, project["projectId"], cid, {"goal": "x"}, "card1")

    rejected = client.request(
        "DELETE",
        f"/api/v1/projects/{project['projectId']}/chapters/{cid}/card",
        headers={**headers, "Idempotency-Key": "d1"},
        json={"confirmation": "不确认"},
    )
    assert rejected.status_code == 422

    deleted = client.request(
        "DELETE",
        f"/api/v1/projects/{project['projectId']}/chapters/{cid}/card",
        headers={**headers, "Idempotency-Key": "d2"},
        json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 200, deleted.text
    retried = client.request(
        "DELETE",
        f"/api/v1/projects/{project['projectId']}/chapters/{cid}/card",
        headers={**headers, "Idempotency-Key": "d2"},
        json={"confirmation": "确认删除"},
    )
    assert retried.status_code == 200
    assert retried.json()["data"] == deleted.json()["data"]
    assert not (root / card_relative_path(cid)).exists()


def test_章卡refs体检_未知引用报错(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    patch_card(client, headers, project["projectId"], chapter["id"], {"characters": ["s-999"]}, "card1")
    health = client.get(f"/api/v1/projects/{project['projectId']}/health", headers=headers).json()["data"]
    assert "BROKEN_CARD_REF" in {issue["code"] for issue in health["issues"]}


def test_孤儿章卡_体检警告(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    orphan = root / card_relative_path("c-999999")
    orphan.write_text("---\nchapterId: c-999999\ngoal: 孤儿\n---\n正文\n", encoding="utf-8")
    health = client.get(f"/api/v1/projects/{project['projectId']}/health", headers=headers).json()["data"]
    assert "ORPHAN_CARD" in {issue["code"] for issue in health["issues"]}


def test_章卡同幂等键重试_返回首次结果(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    cid = chapter["id"]
    first = patch_card(client, headers, project["projectId"], cid, {"goal": "首次"}, "same").json()["data"]
    second = patch_card(client, headers, project["projectId"], cid, {"goal": "首次"}, "same").json()["data"]
    assert first["updatedAt"] == second["updatedAt"]


def test_章卡同幂等键不同请求_返回409(client, auth_headers, tmp_path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    patch_card(
        client, headers, project["projectId"], chapter["id"], {"goal": "首次"}, "same"
    )

    response = patch_card(
        client, headers, project["projectId"], chapter["id"], {"goal": "不同"}, "same"
    )

    assert response.status_code == 409
    current = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/card",
        headers=headers,
    ).json()["data"]
    assert current["goal"] == "首次"


def test_跨项目page_token访问_拒绝(client, auth_headers, tmp_path):
    _, headers_a = open_project(client, auth_headers, tmp_path / "作品A")
    project_b, _ = open_project(client, auth_headers, tmp_path / "作品B")
    response = client.get(f"/api/v1/projects/{project_b['projectId']}/outline", headers=headers_a)
    assert response.status_code in (401, 403)


def test_打开项目_自动创建大纲目录(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    open_project(client, auth_headers, root)
    assert (root / "08-大纲").is_dir()
    assert (root / "08-大纲/cards").is_dir()
