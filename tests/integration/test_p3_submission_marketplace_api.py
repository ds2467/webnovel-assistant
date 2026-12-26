"""P3-27 submission ledger and P3-28 template/plugin marketplace APIs."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import create_chapter, open_project


def delete_with_body(client: TestClient, url: str, headers: dict[str, str], confirmation: str):
    return client.request("DELETE", url, headers=headers, json={"confirmation": confirmation})


def test_submission_ledger_crud_auto_wordcount_and_validation(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "投稿作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    assert chapter["id"].startswith("c-")
    assert (tmp_path / "投稿作品" / "13-投稿").is_dir()

    fresh = client.get(f"/api/v1/projects/{pid}/submissions", headers=headers)
    assert fresh.status_code == 200
    assert fresh.json()["data"]["items"] == []

    blank = client.post(
        f"/api/v1/projects/{pid}/submissions", headers=headers,
        json={"platform": "   ", "status": "preparing"},
    )
    assert blank.status_code in (400, 422)

    created = client.post(
        f"/api/v1/projects/{pid}/submissions", headers=headers,
        json={
            "platform": "番茄小说", "channel": "编辑邮箱", "target": "责编青禾",
            "status": "submitted", "submittedAt": "2026-12-20T10:00:00Z",
            "materials": ["前三章", "大纲", "前三章", "简介"],
            "notes": "等待初审回复",
        },
    )
    assert created.status_code == 201, created.text
    record = created.json()["data"]["items"][0]
    assert record["id"].startswith("sub-")
    assert record["materials"] == ["前三章", "大纲", "简介"]
    assert record["wordCount"] is None

    bad_time = client.patch(
        f"/api/v1/projects/{pid}/submissions/{record['id']}", headers=headers,
        json={"responseAt": "2026-12-19T10:00:00Z"},
    )
    assert bad_time.status_code == 422

    updated = client.patch(
        f"/api/v1/projects/{pid}/submissions/{record['id']}", headers=headers,
        json={
            "status": "reviewing", "responseAt": "2026-12-22T09:30:00Z",
            "wordCount": 65000, "materials": ["前三章", "大纲"],
        },
    )
    assert updated.status_code == 200, updated.text
    item = updated.json()["data"]["items"][0]
    assert item["status"] == "reviewing"
    assert item["wordCount"] == 65000
    assert item["responseAt"].startswith("2026-12-22")
    assert item["submittedAt"].startswith("2026-12-20")

    missing = client.patch(
        f"/api/v1/projects/{pid}/submissions/sub-ffffffffffff", headers=headers,
        json={"status": "signed"},
    )
    assert missing.status_code == 404

    deleted = client.delete(
        f"/api/v1/projects/{pid}/submissions/{record['id']}", headers=headers
    )
    assert deleted.status_code == 200
    assert deleted.json()["data"]["items"] == []
    assert (tmp_path / "投稿作品" / "13-投稿" / "submissions.json").is_file()


def test_marketplace_builtin_install_uninstall_and_custom_package_flow(
    client: TestClient, auth_headers, tmp_path: Path
):
    # Uses an isolated app_data_dir fixture client, so the author's real library is untouched.
    initial = client.get("/api/v1/marketplace", headers=auth_headers)
    assert initial.status_code == 200, initial.text
    view = initial.json()["data"]
    ids = {pack["id"] for pack in view["packs"]}
    assert {
        "suspense-starter", "romance-beats", "submission-kit",
        "male-lead-pitfalls", "pacing-opening", "core-loop-curve", "male-lead-romance",
    } <= ids
    assert all(pack["builtin"] for pack in view["packs"])
    assert view["installedCount"] == 0

    installed = client.post(
        "/api/v1/marketplace/packs/suspense-starter/install", headers=auth_headers
    )
    assert installed.status_code == 200, installed.text
    result = installed.json()["data"]
    assert result["promptsAdded"] == 2
    assert result["cardsAdded"] == 2

    prompts = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    cards = client.get("/api/v1/library/knowledge-cards", headers=auth_headers).json()["data"]
    assert any(item["title"] == "悬疑黄金三章大纲" for item in prompts)
    assert any(item["title"] == "悬念钩子清单" for item in cards)

    after = client.get("/api/v1/marketplace", headers=auth_headers).json()["data"]
    pack = next(item for item in after["packs"] if item["id"] == "suspense-starter")
    assert pack["installed"] is True
    assert pack["installedAt"]
    assert after["installedCount"] == 1
    assert after["promptCount"] == 2

    twice = client.post(
        "/api/v1/marketplace/packs/suspense-starter/install", headers=auth_headers
    )
    assert twice.status_code == 422

    unconfirmed = delete_with_body(
        client, "/api/v1/marketplace/packs/suspense-starter", auth_headers, "取消",
    )
    assert unconfirmed.status_code == 422
    removed = delete_with_body(
        client, "/api/v1/marketplace/packs/suspense-starter", auth_headers, "确认删除",
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["data"]["promptsRemoved"] == 2
    assert removed.json()["data"]["cardsRemoved"] == 2
    prompts = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    assert all(item["title"] != "悬疑黄金三章大纲" for item in prompts)

    custom_package = {
        "id": "my-local-pack",
        "name": "本地测试插件包",
        "version": "1.2.0",
        "author": "石三",
        "description": "用于回归测试的声明式模板包",
        "kind": "plugin",
        "tags": ["测试", "模板"],
        "prompts": [
            {"title": "自定义开头模板", "category": "开头", "content": "围绕{{主题}}写一个悬念开头。"},
        ],
        "knowledgeCards": [
            {"title": "自定义知识卡", "tag": "测试", "content": "一张可安装与卸载的知识卡。"},
        ],
    }
    imported = client.post(
        "/api/v1/marketplace/plugins", headers=auth_headers, json=custom_package
    )
    assert imported.status_code == 201, imported.text
    custom = next(
        item for item in imported.json()["data"]["packs"] if item["id"] == "my-local-pack"
    )
    assert custom["builtin"] is False
    assert custom["version"] == "1.2.0"
    assert custom["promptTitles"] == ["自定义开头模板"]

    duplicate = client.post(
        "/api/v1/marketplace/plugins", headers=auth_headers, json=custom_package
    )
    assert duplicate.status_code == 422

    invalid = client.post(
        "/api/v1/marketplace/plugins", headers=auth_headers,
        json={"id": "Bad ID", "name": "坏包", "prompts": []},
    )
    assert invalid.status_code == 400

    assert client.post(
        "/api/v1/marketplace/packs/my-local-pack/install", headers=auth_headers
    ).status_code == 200
    blocked_delete = delete_with_body(
        client, "/api/v1/marketplace/plugins/my-local-pack", auth_headers, "确认删除",
    )
    assert blocked_delete.status_code == 422
    assert delete_with_body(
        client, "/api/v1/marketplace/packs/my-local-pack", auth_headers, "确认删除",
    ).status_code == 200
    removed_package = delete_with_body(
        client, "/api/v1/marketplace/plugins/my-local-pack", auth_headers, "确认删除",
    )
    assert removed_package.status_code == 200
    assert all(
        item["id"] != "my-local-pack" for item in removed_package.json()["data"]["packs"]
    )


def test_builtin_methodology_packs_are_complete_and_installable(
    client: TestClient, auth_headers
):
    view = client.get("/api/v1/marketplace", headers=auth_headers).json()["data"]
    packs = {pack["id"]: pack for pack in view["packs"]}
    expected = {
        "male-lead-pitfalls": ("男频毒点避雷包", 2, 10),
        "pacing-opening": ("番茄节奏与开篇包", 3, 12),
        "core-loop-curve": ("核心循环与情绪折线包", 2, 11),
        "male-lead-romance": ("男频情感线包", 2, 16),
    }
    for pack_id, (name, prompt_count, card_count) in expected.items():
        pack = packs[pack_id]
        assert pack["name"] == name and pack["builtin"] is True
        assert pack["promptCount"] == prompt_count and pack["cardCount"] == card_count

    result = client.post(
        "/api/v1/marketplace/packs/male-lead-pitfalls/install", headers=auth_headers
    )
    assert result.status_code == 200, result.text
    assert result.json()["data"]["promptsAdded"] == 2
    assert result.json()["data"]["cardsAdded"] == 10
    cards = client.get("/api/v1/library/knowledge-cards", headers=auth_headers).json()["data"]
    titles = {item["title"] for item in cards}
    assert "男频四大红线" in titles and "毒点自检清单" in titles
    prompts = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    assert any(item["title"] == "毒点专项审稿" for item in prompts)