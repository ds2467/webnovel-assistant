"""P3-28 template/plugin marketplace API: built-in packs are effective by default."""

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from fastapi.testclient import TestClient

from app.domain.prompt_templates import builtin_prompt_cards


def delete_with_body(client: TestClient, url: str, headers: dict[str, str], confirmation: str):
    return client.request("DELETE", url, headers=headers, json={"confirmation": confirmation})


def stable_card_id(prefix: str, pack_id: str, section: str, index: int) -> str:
    digest = uuid5(NAMESPACE_URL, f"shimo-market:{pack_id}:{section}:{index}").hex
    return f"{prefix}-{digest}"


BUILTIN_PACK_IDS = {
    "suspense-starter", "romance-beats",
    "male-lead-pitfalls", "pacing-opening", "core-loop-curve", "male-lead-romance",
    # B4：女频 / 短剧 / 悬疑 六个题材包，内置包总数达到 12 个
    "female-lead-romance", "female-lead-growth",
    "short-drama-hooks", "short-drama-rhythm",
    "suspense-clue-fairplay", "suspense-pacing-twist",
}
BUILTIN_PROMPT_COUNT = 25   # B4: 13（男频/开局）+ 12（女频 / 短剧 / 悬疑）
BUILTIN_CARD_COUNT = 89     # B4: 53 + 36


def test_builtin_packs_are_installed_by_default_and_flow_controls_install_state(
    client: TestClient, auth_headers, tmp_path: Path
):
    # Uses an isolated app_data_dir fixture client, so the author's real library is untouched.
    initial = client.get("/api/v1/marketplace", headers=auth_headers)
    assert initial.status_code == 200, initial.text
    view = initial.json()["data"]
    ids = {pack["id"] for pack in view["packs"]}
    assert ids == BUILTIN_PACK_IDS
    assert all(pack["builtin"] for pack in view["packs"])
    assert all(pack["installed"] for pack in view["packs"])
    assert view["installedCount"] == 12
    assert view["promptCount"] == BUILTIN_PROMPT_COUNT
    assert view["cardCount"] == BUILTIN_CARD_COUNT

    prompts = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    cards = client.get("/api/v1/library/knowledge-cards", headers=auth_headers).json()["data"]
    assert len(prompts) == 19 + BUILTIN_PROMPT_COUNT
    assert len(cards) == BUILTIN_CARD_COUNT
    assert any(item["title"] == "悬疑黄金三章大纲" for item in prompts)
    assert any(item["title"] == "悬念钩子清单" for item in cards)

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
    assert len(prompts) == 19 + BUILTIN_PROMPT_COUNT - 2

    # 作者主动卸载的内置包不会在下次打开时被自动装回
    after = client.get("/api/v1/marketplace", headers=auth_headers).json()["data"]
    pack = next(item for item in after["packs"] if item["id"] == "suspense-starter")
    assert pack["installed"] is False and pack["installedAt"] is None
    assert (
        after["installedCount"] == 11
        and after["promptCount"] == BUILTIN_PROMPT_COUNT - 2
        and after["cardCount"] == BUILTIN_CARD_COUNT - 2
    )
    prompts = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    assert len(prompts) == 19 + BUILTIN_PROMPT_COUNT - 2

    reinstalled = client.post(
        "/api/v1/marketplace/packs/suspense-starter/install", headers=auth_headers
    )
    assert reinstalled.status_code == 200, reinstalled.text
    assert reinstalled.json()["data"]["promptsAdded"] == 2
    assert reinstalled.json()["data"]["cardsAdded"] == 2
    after = client.get("/api/v1/marketplace", headers=auth_headers).json()["data"]
    assert (
        after["installedCount"] == 12
        and after["promptCount"] == BUILTIN_PROMPT_COUNT
        and after["cardCount"] == BUILTIN_CARD_COUNT
    )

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


def test_builtin_methodology_packs_are_visible_in_library_without_manual_install(
    client: TestClient, auth_headers
):
    view = client.get("/api/v1/marketplace", headers=auth_headers).json()["data"]
    packs = {pack["id"]: pack for pack in view["packs"]}
    expected = {
        "male-lead-pitfalls": ("男频毒点避雷包", 2, 10),
        "pacing-opening": ("番茄节奏与开篇包", 3, 12),
        "core-loop-curve": ("核心循环与情绪折线包", 2, 11),
        "male-lead-romance": ("男频情感线包", 2, 16),
        "female-lead-romance": ("女频感情线心法包", 2, 6),
        "female-lead-growth": ("女频大女主成长线包", 2, 6),
        "short-drama-hooks": ("短剧钩子与反转包", 2, 6),
        "short-drama-rhythm": ("短剧分集节奏与卡点包", 2, 6),
        "suspense-clue-fairplay": ("悬疑线索公平性包", 2, 6),
        "suspense-pacing-twist": ("悬疑节奏与反转包", 2, 6),
    }
    for pack_id, (name, prompt_count, card_count) in expected.items():
        pack = packs[pack_id]
        assert pack["name"] == name and pack["builtin"] is True
        assert pack["promptCount"] == prompt_count and pack["cardCount"] == card_count
        assert pack["installed"] is True

    cards = client.get("/api/v1/library/knowledge-cards", headers=auth_headers).json()["data"]
    titles = {item["title"] for item in cards}
    assert "男频四大红线" in titles and "毒点自检清单" in titles
    prompts = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    prompt_titles = {item["title"] for item in prompts}
    assert "毒点专项审稿" in prompt_titles and "核心循环七问（开书立项）" in prompt_titles


def test_legacy_account_is_backfilled_and_retired_pack_items_are_pruned(
    client: TestClient, auth_headers, tmp_path: Path
):
    """老账号的库文件已存在：内置提示词按「没删过的都补齐」合并，已下架内置包连同条目清掉。"""
    library = tmp_path / "app-data" / "library"
    library.mkdir(parents=True, exist_ok=True)
    user_prompt_id = f"prompt-{'a' * 32}"
    stale_prompt_id = stable_card_id("prompt", "retired-starter", "p", 0)
    stale_card_id = stable_card_id("card", "retired-starter", "k", 0)
    (library / "prompts.json").write_text(json.dumps({
        "schemaVersion": 1,
        "items": [
            {
                "id": user_prompt_id, "title": "我自己写的模板", "category": "自定义",
                "content": "保留我自己的内容。", "builtin": False, "updatedAt": "2026-12-01T00:00:00Z",
            },
            {
                "id": stale_prompt_id, "title": "旧版模板", "category": "已下架模板包",
                "content": "已下架内置包写入的内容。", "builtin": False,
                "updatedAt": "2026-12-01T00:00:00Z",
            },
        ],
    }, ensure_ascii=False), "utf-8")
    (library / "knowledge-cards.json").write_text(json.dumps({
        "schemaVersion": 1,
        "items": [
            {
                "id": stale_card_id, "title": "旧版知识卡", "tag": "已下架模板包",
                "content": "已下架内置包写入的内容。", "updatedAt": "2026-12-01T00:00:00Z",
            },
        ],
    }, ensure_ascii=False), "utf-8")
    (library / "marketplace.json").write_text(json.dumps({
        "schemaVersion": 1,
        "packages": [],
        "installed": [
            {
                "packId": "retired-starter", "name": "已下架模板包", "version": "1.0.0",
                "installedAt": "2026-12-01T00:00:00Z",
                "promptIds": [stale_prompt_id], "cardIds": [stale_card_id],
            },
        ],
    }, ensure_ascii=False), "utf-8")

    prompts = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    prompt_ids = {item["id"] for item in prompts}
    assert user_prompt_id in prompt_ids
    assert stale_prompt_id not in prompt_ids
    # 老的 8 条内置 + 后来新增的 11 条内置全部补齐，再加上 12 个内置包的 25 条提示词
    assert len(prompts) == 19 + BUILTIN_PROMPT_COUNT + 1

    cards = client.get("/api/v1/library/knowledge-cards", headers=auth_headers).json()["data"]
    assert all(item["id"] != stale_card_id for item in cards)
    assert len(cards) == BUILTIN_CARD_COUNT

    view = client.get("/api/v1/marketplace", headers=auth_headers).json()["data"]
    assert {pack["id"] for pack in view["packs"]} == BUILTIN_PACK_IDS
    assert view["installedCount"] == 12


def test_library_state_lives_in_sidecar_so_old_clients_can_still_read(
    client: TestClient, auth_headers, tmp_path: Path
):
    """提示词/市场文件保持旧版形状（旧客户端 extra="forbid" 也能读），新状态另存 sidecar。"""
    library = tmp_path / "app-data" / "library"
    prompts = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    builtin = next(item for item in prompts if item["builtin"])
    deleted = client.request(
        "DELETE", f"/api/v1/library/prompts/{builtin['id']}",
        headers=auth_headers, json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 204, deleted.text
    uninstalled = delete_with_body(
        client, "/api/v1/marketplace/packs/romance-beats", auth_headers, "确认删除",
    )
    assert uninstalled.status_code == 200, uninstalled.text

    prompts_raw = json.loads((library / "prompts.json").read_text("utf-8"))
    market_raw = json.loads((library / "marketplace.json").read_text("utf-8"))
    assert set(prompts_raw) == {"schemaVersion", "items"}
    assert set(market_raw) == {"schemaVersion", "packages", "installed"}
    assert all(set(item) == {"id", "title", "category", "content", "builtin", "updatedAt"}
               for item in prompts_raw["items"])
    state_raw = json.loads((library / "library-state.json").read_text("utf-8"))
    assert builtin["id"] in state_raw["removedBuiltinIds"]
    assert "romance-beats" in state_raw["disabledBuiltin"]

    # 记忆生效：删掉的内置词不复活、卸载的内置包不自动装回
    prompts_again = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    assert all(item["id"] != builtin["id"] for item in prompts_again)
    view = client.get("/api/v1/marketplace", headers=auth_headers).json()["data"]
    assert next(pack for pack in view["packs"] if pack["id"] == "romance-beats")["installed"] is False


def test_legacy_inline_state_fields_are_migrated_to_sidecar(
    client: TestClient, auth_headers, tmp_path: Path
):
    """过渡版本内联写进 prompts/marketplace 的状态字段会被搬进 sidecar，文件恢复旧版形状。"""
    library = tmp_path / "app-data" / "library"
    library.mkdir(parents=True, exist_ok=True)
    removed_id = builtin_prompt_cards()[0].id
    (library / "prompts.json").write_text(json.dumps({
        "schemaVersion": 1,
        "items": [],
        "removedBuiltinIds": [removed_id],
    }, ensure_ascii=False), "utf-8")
    (library / "marketplace.json").write_text(json.dumps({
        "schemaVersion": 1,
        "packages": [],
        "installed": [],
        "disabledBuiltin": ["romance-beats"],
    }, ensure_ascii=False), "utf-8")

    prompts = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    prompt_ids = {item["id"] for item in prompts}
    assert removed_id not in prompt_ids
    # 18 条内置（删掉 1 条）+ 25 条包内提示词 − 被卸载的 romance-beats 包内 2 条
    assert len(prompts) == (len(builtin_prompt_cards()) - 1) + BUILTIN_PROMPT_COUNT - 2

    view = client.get("/api/v1/marketplace", headers=auth_headers).json()["data"]
    installed = {pack["id"] for pack in view["packs"] if pack["installed"]}
    assert "romance-beats" not in installed
    assert installed == BUILTIN_PACK_IDS - {"romance-beats"}

    assert set(json.loads((library / "prompts.json").read_text("utf-8"))) == {"schemaVersion", "items"}
    assert set(json.loads((library / "marketplace.json").read_text("utf-8"))) == {
        "schemaVersion", "packages", "installed",
    }
    state_raw = json.loads((library / "library-state.json").read_text("utf-8"))
    assert state_raw["removedBuiltinIds"] == [removed_id]
    assert state_raw["disabledBuiltin"] == ["romance-beats"]