"""H1 API: prompts, knowledge cards and UI preferences persisted under app data."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.domain.marketplace_packs import builtin_packs
from app.domain.prompt_templates import builtin_prompt_cards

BUILTIN_PROMPT_COUNT = len(builtin_prompt_cards())
PACK_PROMPT_COUNT = sum(len(pack.prompts) for pack in builtin_packs())
PACK_CARD_COUNT = sum(len(pack.knowledge_cards) for pack in builtin_packs())


def _builtin_count(items: list[dict]) -> int:
    return sum(1 for item in items if item["builtin"])


def test_prompt_lifecycle_persists_to_app_data(client: TestClient, auth_headers, tmp_path: Path):
    empty = client.get("/api/v1/library/prompts", headers=auth_headers)
    assert empty.status_code == 200, empty.text
    seeded = empty.json()["data"]
    # 新账号默认可见：19 条内置提示词 + 内置插件包里的提示词（默认已安装）
    assert len(seeded) == BUILTIN_PROMPT_COUNT + PACK_PROMPT_COUNT
    assert _builtin_count(seeded) == BUILTIN_PROMPT_COUNT

    created = client.post(
        "/api/v1/library/prompts",
        headers=auth_headers,
        json={"title": " 爆款大纲 ", "category": "大纲", "content": "先列三幕，再拆十章。"},
    )
    assert created.status_code == 201, created.text
    prompt = created.json()["data"]
    assert prompt["id"].startswith("prompt-")
    assert prompt["title"] == "爆款大纲"
    assert prompt["updatedAt"]

    stored = tmp_path / "app-data" / "library" / "prompts.json"
    assert stored.exists()
    assert "先列三幕" in stored.read_text("utf-8")

    listed = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    assert prompt["id"] in [item["id"] for item in listed]
    assert next(item for item in listed if item["id"] == prompt["id"])["builtin"] is False

    updated = client.put(
        f"/api/v1/library/prompts/{prompt['id']}",
        headers=auth_headers,
        json={"title": "大纲模板 v2", "category": "", "content": "新版正文"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["title"] == "大纲模板 v2"

    refused = client.request(
        "DELETE", f"/api/v1/library/prompts/{prompt['id']}",
        headers=auth_headers, json={"confirmation": "不对"},
    )
    assert refused.status_code == 422, refused.text
    assert client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"] != []

    deleted = client.request(
        "DELETE", f"/api/v1/library/prompts/{prompt['id']}",
        headers=auth_headers, json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 204, deleted.text
    remaining = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    assert len(remaining) == BUILTIN_PROMPT_COUNT + PACK_PROMPT_COUNT
    assert _builtin_count(remaining) == BUILTIN_PROMPT_COUNT

    missing = client.put(
        "/api/v1/library/prompts/prompt-00000000000000000000000000000000",
        headers=auth_headers,
        json={"title": "x", "category": "", "content": "y"},
    )
    assert missing.status_code == 404, missing.text


def test_knowledge_card_lifecycle(client: TestClient, auth_headers, tmp_path: Path):
    created = client.post(
        "/api/v1/library/knowledge-cards",
        headers=auth_headers,
        json={"title": "冰山理论", "tag": "叙事", "content": "只写八分之一。"},
    )
    assert created.status_code == 201, created.text
    card = created.json()["data"]
    assert card["id"].startswith("card-")

    stored = tmp_path / "app-data" / "library" / "knowledge-cards.json"
    assert stored.exists()

    updated = client.put(
        f"/api/v1/library/knowledge-cards/{card['id']}",
        headers=auth_headers,
        json={"title": "冰山理论（修订）", "tag": "叙事", "content": "只写八分之一。"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["title"] == "冰山理论（修订）"

    deleted = client.request(
        "DELETE", f"/api/v1/library/knowledge-cards/{card['id']}",
        headers=auth_headers, json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 204, deleted.text
    cards = client.get("/api/v1/library/knowledge-cards", headers=auth_headers).json()["data"]
    # 内置插件包的知识卡默认写进每个账号的库，删掉的只是作者自己那张
    assert len(cards) == PACK_CARD_COUNT
    assert all(item["id"] != card["id"] for item in cards)

    again = client.request(
        "DELETE", f"/api/v1/library/knowledge-cards/{card['id']}",
        headers=auth_headers, json={"confirmation": "确认删除"},
    )
    assert again.status_code == 404, again.text


def test_preferences_roundtrip_and_guards(client: TestClient, auth_headers, tmp_path: Path):
    initial = client.get("/api/v1/preferences", headers=auth_headers)
    assert initial.status_code == 200, initial.text
    initial_data = initial.json()["data"]
    assert initial_data["schemaVersion"] == 1 and initial_data["navCollapsed"] is None
    assert initial_data["railWidths"] == {} and initial_data["guideDismissed"] is None

    saved = client.put("/api/v1/preferences", headers=auth_headers, json={"navCollapsed": True})
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"]["navCollapsed"] is True

    saved = client.put("/api/v1/preferences", headers=auth_headers, json={"railWidths": {"draft": 430}, "guideDismissed": True})
    assert saved.status_code == 200, saved.text
    data = saved.json()["data"]
    assert data["navCollapsed"] is True and data["railWidths"] == {"draft": 430}
    assert data["guideDismissed"] is True
    assert (tmp_path / "app-data" / "preferences.json").exists()

    bad = client.put("/api/v1/preferences", headers=auth_headers, json={"railWidths": {"nope": 300}})
    assert bad.status_code == 422, bad.text
    out_of_range = client.put("/api/v1/preferences", headers=auth_headers, json={"railWidths": {"draft": 10}})
    assert out_of_range.status_code == 422, out_of_range.text


def test_library_requires_startup_token_and_csrf(client: TestClient, auth_headers):
    no_token = client.get("/api/v1/library/prompts")
    assert no_token.status_code == 401, no_token.text

    no_csrf = client.post(
        "/api/v1/library/prompts",
        headers={"Authorization": auth_headers["Authorization"]},
        json={"title": "A", "category": "", "content": "B"},
    )
    assert no_csrf.status_code == 401, no_csrf.text
    assert no_csrf.json()["code"] == "SESSION_UNAUTHENTICATED"