"""Rich creative brief: structured fields, selected knowledge cards, AI outline."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import open_project


def _configure_creative(client: TestClient, tmp_path: Path, *, text: str, captured: list):
    store = CredentialStore(tmp_path / "llm-brief.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))

    def transport(url, headers, body, timeout):
        captured.append(json.loads(body.decode("utf-8")))
        payload = {
            "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 230, "completion_tokens": 120},
        }
        return 200, json.dumps(payload)

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.creative_service._gateway = gateway
    client.app.state.creative_service._meta._gateway = gateway
    client.app.state.creative_studio_service._gateway = gateway


def _make_card(client: TestClient, headers, title: str, content: str) -> str:
    created = client.post(
        "/api/v1/library/knowledge-cards",
        headers=headers,
        json={"title": title, "tag": "设定", "content": content},
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]["id"]


def test_creative_brief_and_selected_knowledge_card_are_visible_and_sent(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    _configure_creative(
        client, tmp_path,
        text='{"items":[{"text":"规则怪谈：每条规则都有代价。","note":"设定清晰"}]}',
        captured=captured,
    )
    card_id = _make_card(client, auth_headers, "雾港规则", "凌晨三点不要照镜子。")
    project, headers = open_project(client, auth_headers, tmp_path / "大纲创作")
    pid = project["projectId"]

    preview = client.get(
        f"/api/v1/projects/{pid}/creative/context-preview?cards={card_id}",
        headers=headers,
    )
    assert preview.status_code == 200, preview.text
    blocks = {block["key"]: block for block in preview.json()["data"]["blocks"]}
    assert "凌晨三点不要照镜子" in blocks["knowledge_cards"]["text"]
    assert preview.json()["data"]["containsManuscript"] is False

    generated = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "brief-outline"},
        json={
            "kind": "outline",
            "instruction": "开局三章内亮出规则",
            "templateTitle": "规则怪谈大纲",
            "templateContent": "先列规则，再设计违规代价。",
            "genre": "悬疑",
            "style": "紧张克制",
            "premise": "主角被困在会改写规则的旅馆。",
            "coreDirective1": "第一卷围绕第七条规则展开",
            "coreDirective2": "每卷末揭开一条隐藏规则",
            "extraNotes": "不要出现超自然全知视角",
            "knowledgeCardIds": [card_id],
            "count": 2,
            "consentSendContext": True,
        },
    )
    assert generated.status_code == 200, generated.text
    data = generated.json()["data"]
    assert data["kind"] == "outline"
    assert data["items"][0]["text"].startswith("规则怪谈")
    assert any(b["key"] == "knowledge_cards" for b in data["contextPreview"]["blocks"])
    sent = captured[-1]["messages"][1]["content"]
    for needle in (
        "先列规则，再设计违规代价", "悬疑", "紧张克制", "会改写规则的旅馆",
        "第一卷围绕第七条规则展开", "每卷末揭开一条隐藏规则",
        "不要出现超自然全知视角", "凌晨三点不要照镜子",
    ):
        assert needle in sent


def _seed_reference_materials(client: TestClient, headers, pid: str):
    memo = client.put(
        f"/api/v1/projects/{pid}/memo",
        headers=headers,
        json={"content": "写作提醒：第三章前不要让女主暴露身份"},
    )
    assert memo.status_code == 200, memo.text
    char = client.post(
        f"/api/v1/projects/{pid}/bible/entries",
        headers={**headers, "Idempotency-Key": "brief-char-1"},
        json={"type": "character", "name": "沈砚", "body": "左手有旧伤的捕快"},
    )
    assert char.status_code == 201, char.text
    lore = client.post(
        f"/api/v1/projects/{pid}/bible/entries",
        headers={**headers, "Idempotency-Key": "brief-lore-1"},
        json={"type": "worldview", "name": "雾港", "body": "入夜后全城锁门"},
    )
    assert lore.status_code == 201, lore.text
    entries = lore.json()["data"]["entries"]
    char_id = next(entry["id"] for entry in entries if entry["name"] == "沈砚")
    lore_id = next(entry["id"] for entry in entries if entry["name"] == "雾港")
    return char_id, lore_id


def test_project_preview_and_generate_respect_memo_and_entry_selection(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    _configure_creative(
        client, tmp_path,
        text='{"items":[{"text":"雾港开局：锁门之前。","note":"氛围"}]}',
        captured=captured,
    )
    project, headers = open_project(client, auth_headers, tmp_path / "备忘录词条选择")
    pid = project["projectId"]
    char_id, lore_id = _seed_reference_materials(client, headers, pid)

    preview = client.get(
        f"/api/v1/projects/{pid}/creative/context-preview",
        headers=headers,
        params={"includeMemo": "false", "entries": lore_id},
    )
    assert preview.status_code == 200, preview.text
    blocks = {block["key"]: block["text"] for block in preview.json()["data"]["blocks"]}
    assert "memo" not in blocks
    assert "入夜后全城锁门" in blocks["settings"]
    assert "入夜后全城锁门" in blocks["glossary"]
    assert "左手有旧伤的捕快" not in blocks["settings"]
    assert "沈砚" not in blocks.get("character_library", "")

    generated = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "brief-selected-refs"},
        json={
            "kind": "opening",
            "instruction": "",
            "includeMemo": True,
            "referenceEntryIds": [char_id],
            "consentSendContext": True,
        },
    )
    assert generated.status_code == 200, generated.text
    sent = captured[-1]["messages"][1]["content"]
    assert "第三章前不要让女主暴露身份" in sent
    assert "沈砚" in sent and "左手有旧伤的捕快" in sent
    assert "入夜后全城锁门" not in sent
    preview_blocks = {
        block["key"]: block["text"]
        for block in generated.json()["data"]["contextPreview"]["blocks"]
    }
    assert "memo" in preview_blocks
    assert "沈砚" in preview_blocks["settings"]
    assert "雾港" not in preview_blocks["settings"]


def test_studio_preview_and_generate_respect_memo_and_entry_selection(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    _configure_creative(
        client, tmp_path,
        text='{"items":[{"text":"雨夜怀表开局。","note":"悬念"}]}',
        captured=captured,
    )
    draft = {
        "idea": "修表匠捡到怀表。",
        "workingTitle": "雾港怀表",
        "synopsis": "",
        "memo": "灵感备忘：第一章结尾怀表第一次倒转。",
        "outline": {"volumes": []},
        "bibleEntries": [
            {"id": "cr-1", "type": "character", "name": "沈砚", "body": "冷静捕快"},
            {"id": "cr-2", "type": "worldview", "name": "雾港", "body": "终年大雾"},
        ],
    }

    preview = client.post(
        "/api/v1/creative/studio/context-preview",
        headers=auth_headers,
        json={"draft": draft, "includeMemo": False, "referenceEntryIds": ["cr-2"]},
    )
    assert preview.status_code == 200, preview.text
    blocks = {block["key"]: block["text"] for block in preview.json()["data"]["blocks"]}
    assert "memo" not in blocks
    assert "雾港" in blocks["settings"]
    assert "沈砚" not in blocks["settings"]

    generated = client.post(
        "/api/v1/creative/studio/generate",
        headers={**auth_headers, "Idempotency-Key": "studio-ref-selection"},
        json={
            "kind": "opening",
            "includeMemo": True,
            "referenceEntryIds": ["cr-1"],
            "consentSendContext": True,
            "draft": draft,
        },
    )
    assert generated.status_code == 200, generated.text
    sent = captured[-1]["messages"][1]["content"]
    assert "第一章结尾怀表第一次倒转" in sent
    assert "沈砚" in sent and "冷静捕快" in sent
    assert "终年大雾" not in sent


def test_studio_outline_and_brief_with_selected_card(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    _configure_creative(
        client, tmp_path,
        text='{"items":[{"text":"第一卷 雾起：主角得到怀表。\\n第1章 停摆：怀表第一次倒转。","note":"悬念开局"}]}',
        captured=captured,
    )
    card_id = _make_card(client, auth_headers, "怀表代价", "每次拨表忘记一段记忆。")
    draft = {
        "idea": "修表匠捡到能预知三息的怀表。",
        "workingTitle": "雾港怀表",
        "synopsis": "",
        "outline": {"volumes": []},
        "bibleEntries": [],
    }

    preview = client.post(
        "/api/v1/creative/studio/context-preview",
        headers=auth_headers,
        json={"draft": draft, "knowledgeCardIds": [card_id]},
    )
    assert preview.status_code == 200, preview.text
    blocks = {block["key"]: block for block in preview.json()["data"]["blocks"]}
    assert "每次拨表忘记一段记忆" in blocks["knowledge_cards"]["text"]

    generated = client.post(
        "/api/v1/creative/studio/generate",
        headers={**auth_headers, "Idempotency-Key": "studio-outline-brief"},
        json={
            "kind": "outline",
            "templateContent": "按三幕结构拆卷。",
            "genre": "都市奇幻",
            "premise": "怀表每用一次就失去记忆。",
            "knowledgeCardIds": [card_id],
            "count": 1,
            "consentSendContext": True,
            "draft": draft,
        },
    )
    assert generated.status_code == 200, generated.text
    data = generated.json()["data"]
    assert data["kind"] == "outline"
    assert "第一卷" in data["items"][0]["text"]
    sent = captured[-1]["messages"][1]["content"]
    assert "按三幕结构拆卷" in sent and "都市奇幻" in sent and "每次拨表忘记一段记忆" in sent