"""AI 生成技能包（预览 -> 保存并安装 -> 导出分享）的接口测试。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway


def configure_gateway(
    client: TestClient,
    tmp_path: Path,
    *,
    text: str,
    finish_reason: str = "stop",
    captured: list | None = None,
):
    store = CredentialStore(tmp_path / "llm-skill.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))

    def transport(url, headers, body, timeout):
        if captured is not None:
            captured.append(json.loads(body.decode("utf-8")))
        payload = {
            "choices": [{"message": {"content": text}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 260, "completion_tokens": 320},
        }
        return 200, json.dumps(payload)

    client.app.state.skill_studio_service._gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )


def model_payload() -> str:
    return json.dumps({
        "name": "黄金三章钩子设计",
        "description": "让前三章每章结尾都留住读者",
        "tags": ["开篇", "钩子"],
        "prompts": [
            {"title": "三章钩子模板", "category": "大纲", "content": "为{{作品名}}设计三章追读钩子…"},
            {"title": "结尾钩子改写", "category": "改稿", "content": "把这一章结尾改出追读冲动…"},
        ],
        "knowledge_cards": [
            {"title": "钩子检查清单", "tag": "钩子", "content": "每章结尾至少保留一个未回答的问题…"},
            {"title": "常见错误", "tag": "钩子", "content": "不要临时空降信息当钩子…"},
        ],
    }, ensure_ascii=False)


def generate(client: TestClient, headers: dict[str, str], key: str = "skill-k1", idea: str = "开篇钩子"):
    return client.post(
        "/api/v1/marketplace/skills/generate",
        headers={**headers, "Idempotency-Key": key},
        json={"idea": idea},
    )


def test_generate_is_preview_only_then_import_install_and_export(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure_gateway(client, tmp_path, text=model_payload(), captured=captured)

    resp = generate(client, auth_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    pkg = data["package"]
    assert pkg["name"] == "黄金三章钩子设计"
    assert pkg["kind"] == "pack"
    assert pkg["tags"] == ["开篇", "钩子"]
    assert [p["title"] for p in pkg["prompts"]] == ["三章钩子模板", "结尾钩子改写"]
    assert [c["title"] for c in pkg["knowledgeCards"]] == ["钩子检查清单", "常见错误"]
    assert data["model"] == "deepseek-chat"
    assert data["totalTokens"] == 580
    assert "预览" in data["note"]
    assert captured and "开篇钩子" in captured[0]["messages"][1]["content"]

    # 预览阶段：市场与素材库都还没有这个包
    view = client.get("/api/v1/marketplace", headers=auth_headers).json()["data"]
    assert pkg["id"] not in {pack["id"] for pack in view["packs"]}
    prompts_before = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]

    # 保存走现有插件市场通道：导入 -> 安装
    imported = client.post("/api/v1/marketplace/plugins", headers=auth_headers, json=pkg)
    assert imported.status_code == 201, imported.text
    installed = client.post(
        f"/api/v1/marketplace/packs/{pkg['id']}/install", headers=auth_headers, json={}
    )
    assert installed.status_code == 200, installed.text
    result = installed.json()["data"]
    assert result["promptsAdded"] == 2 and result["cardsAdded"] == 2

    prompts_after = client.get("/api/v1/library/prompts", headers=auth_headers).json()["data"]
    assert len(prompts_after) == len(prompts_before) + 2
    assert {"三章钩子模板", "结尾钩子改写"} <= {item["title"] for item in prompts_after}
    cards = client.get("/api/v1/library/knowledge-cards", headers=auth_headers).json()["data"]
    assert {"钩子检查清单", "常见错误"} <= {item["title"] for item in cards}

    # 导出分享：拿回完整可再导入的 JSON 载荷
    exported = client.get(
        f"/api/v1/marketplace/packs/{pkg['id']}/export", headers=auth_headers
    )
    assert exported.status_code == 200, exported.text
    exported_pkg = exported.json()["data"]
    assert exported_pkg["id"] == pkg["id"]
    assert len(exported_pkg["prompts"]) == 2
    assert len(exported_pkg["knowledgeCards"]) == 2
    assert exported_pkg["description"] == pkg["description"]


def test_generate_is_idempotent_and_rejects_changed_payload(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure_gateway(client, tmp_path, text=model_payload(), captured=captured)

    first = generate(client, auth_headers, key="skill-same", idea="开篇钩子")
    second = generate(client, auth_headers, key="skill-same", idea="开篇钩子")
    assert first.status_code == 200 and second.status_code == 200, second.text
    assert first.json()["data"]["package"]["id"] == second.json()["data"]["package"]["id"]
    assert len(captured) == 1

    conflict = generate(client, auth_headers, key="skill-same", idea="完全不同的需求")
    assert conflict.status_code == 409, conflict.text
    assert len(captured) == 1


def test_generate_requires_nonblank_idea_and_edit_key(client: TestClient, auth_headers):
    missing_idea = client.post(
        "/api/v1/marketplace/skills/generate",
        headers={**auth_headers, "Idempotency-Key": "k-blank"},
        json={"idea": "   "},
    )
    assert missing_idea.status_code == 400
    missing_key = client.post(
        "/api/v1/marketplace/skills/generate",
        headers=auth_headers,
        json={"idea": "开篇钩子"},
    )
    assert missing_key.status_code == 400


def test_generate_reports_unparseable_and_truncated_model_output(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure_gateway(client, tmp_path, text="这不是 JSON")
    bad = generate(client, auth_headers, key="skill-bad")
    assert bad.status_code == 502, bad.text
    assert bad.json()["code"] == "E_LLM_BAD_RESPONSE"

    configure_gateway(client, tmp_path, text=model_payload(), finish_reason="length")
    truncated = generate(client, auth_headers, key="skill-trunc")
    assert truncated.status_code == 502, truncated.text
    assert truncated.json()["code"] == "E_LLM_TRUNCATED"


def test_generate_avoids_duplicate_pack_name(client: TestClient, auth_headers, tmp_path: Path):
    configure_gateway(client, tmp_path, text=model_payload())
    first = generate(client, auth_headers, key="skill-dup-1").json()["data"]["package"]
    assert client.post("/api/v1/marketplace/plugins", headers=auth_headers, json=first).status_code == 201

    second = generate(client, auth_headers, key="skill-dup-2").json()["data"]["package"]
    assert second["name"].endswith("（2）")
    assert second["id"] != first["id"]
    assert client.post("/api/v1/marketplace/plugins", headers=auth_headers, json=second).status_code == 201


def test_export_builtin_pack_and_missing_pack(client: TestClient, auth_headers):
    ok = client.get("/api/v1/marketplace/packs/suspense-starter/export", headers=auth_headers)
    assert ok.status_code == 200, ok.text
    data = ok.json()["data"]
    assert data["id"] == "suspense-starter"
    assert data["prompts"] and data["knowledgeCards"]

    missing = client.get("/api/v1/marketplace/packs/no-such-pack/export", headers=auth_headers)
    assert missing.status_code == 404, missing.text