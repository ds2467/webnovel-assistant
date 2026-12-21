"""Standalone creative studio: app-level idea scratchpad without any project."""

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
    store = CredentialStore(tmp_path / "llm-studio.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))

    def transport(url, headers, body, timeout):
        if captured is not None:
            captured.append(json.loads(body.decode("utf-8")))
        payload = {
            "choices": [{"message": {"content": text}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 180, "completion_tokens": 90},
        }
        return 200, json.dumps(payload)

    client.app.state.creative_studio_service._gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )


def draft_payload() -> dict:
    return {
        "idea": "大雾笼罩的港口城市，修表匠发现怀表能预知三息后的未来。",
        "workingTitle": "雾港怀表",
        "synopsis": "",
        "outline": {"volumes": [{
            "title": "卷一", "summary": "怀表秘密浮出水面",
            "chapters": [{"title": "停摆", "summary": "主角捡到怀表"}],
        }]},
        "bibleEntries": [
            {"id": "cr-1", "type": "worldview", "name": "雾港", "body": "终年大雾的蒸汽港口。"},
        ],
    }


def test_studio_scratchpad_persists_locally_without_creating_a_project(
    client: TestClient, auth_headers
):
    empty = client.get("/api/v1/creative/studio", headers=auth_headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["data"]["idea"] == ""
    assert empty.json()["data"]["updatedAt"] is None

    saved = client.put(
        "/api/v1/creative/studio", headers=auth_headers, json=draft_payload()
    )
    assert saved.status_code == 200, saved.text
    data = saved.json()["data"]
    assert data["idea"].startswith("大雾笼罩")
    assert data["workingTitle"] == "雾港怀表"
    assert data["updatedAt"]
    assert data["bibleEntries"][0]["name"] == "雾港"

    again = client.get("/api/v1/creative/studio", headers=auth_headers)
    assert again.status_code == 200
    assert again.json()["data"]["idea"] == data["idea"]
    assert again.json()["data"]["outline"]["volumes"][0]["chapters"][0]["title"] == "停摆"

    projects = client.get("/api/v1/projects", headers=auth_headers)
    assert projects.status_code == 200, projects.text
    assert len(projects.json()["data"]) == 0


def test_studio_cost_ledger_and_budget_are_app_level(
    client: TestClient, auth_headers
):
    fresh = client.get("/api/v1/creative/studio/cost-ledger", headers=auth_headers)
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["data"]["budget"]["level"] == "unconfigured"

    saved = client.put(
        "/api/v1/creative/studio/cost-ledger/budget",
        headers=auth_headers,
        json={"dailyLimitCny": 2.5, "monthlyLimitCny": 30},
    )
    assert saved.status_code == 200, saved.text
    budget = saved.json()["data"]["budget"]
    assert budget["dailyLimitCny"] == 2.5
    assert budget["monthlyLimitCny"] == 30
    assert budget["level"] == "ok"

    again = client.get("/api/v1/creative/studio/cost-ledger", headers=auth_headers)
    assert again.status_code == 200
    assert again.json()["data"]["budget"]["dailyLimitCny"] == 2.5

    invalid = client.put(
        "/api/v1/creative/studio/cost-ledger/budget",
        headers=auth_headers,
        json={"dailyLimitCny": -1},
    )
    assert invalid.status_code == 422, invalid.text


def test_studio_preview_and_guardrails(client: TestClient, auth_headers):
    preview = client.post(
        "/api/v1/creative/studio/context-preview",
        headers=auth_headers,
        json={"draft": draft_payload()},
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert data["containsManuscript"] is False
    blocks = {block["key"]: block for block in data["blocks"]}
    assert set(blocks) >= {"task", "idea", "outline", "settings"}
    assert "修表匠" in blocks["idea"]["text"]
    assert "终年大雾" in blocks["settings"]["text"]
    assert "停摆" in blocks["outline"]["text"]

    refused = client.post(
        "/api/v1/creative/studio/generate",
        headers={**auth_headers, "Idempotency-Key": "studio-no-consent"},
        json={"kind": "golden_finger", "draft": draft_payload(), "consentSendContext": False},
    )
    assert refused.status_code == 422, refused.text

    empty = client.post(
        "/api/v1/creative/studio/generate",
        headers={**auth_headers, "Idempotency-Key": "studio-empty"},
        json={"kind": "golden_finger", "draft": {}, "consentSendContext": True},
    )
    assert empty.status_code == 422, empty.text
    assert "灵感草稿" in empty.json()["message"]


def test_studio_generation_kinds_use_scratchpad_and_are_idempotent(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure_gateway(
        client, tmp_path,
        text='{"items":[{"text":"停摆怀表：预知三息，但每次拨表都会忘记一段记忆。","note":"代价明确"}]}',
        captured=captured,
    )
    payload = {
        "kind": "golden_finger",
        "instruction": "代价要足够痛",
        "count": 1,
        "consentSendContext": True,
        "draft": draft_payload(),
    }
    generated = client.post(
        "/api/v1/creative/studio/generate",
        headers={**auth_headers, "Idempotency-Key": "studio-finger"},
        json=payload,
    )
    assert generated.status_code == 200, generated.text
    data = generated.json()["data"]
    assert data["kind"] == "golden_finger"
    assert data["items"][0]["text"].startswith("停摆怀表")
    assert data["contextPreview"]["containsManuscript"] is False
    assert "不依附任何作品" in data["note"]
    sent = captured[0]["messages"][1]["content"]
    assert "代价要足够痛" in sent
    assert "修表匠" in sent and "终年大雾" in sent and "停摆" in sent

    replay = client.post(
        "/api/v1/creative/studio/generate",
        headers={**auth_headers, "Idempotency-Key": "studio-finger"},
        json=payload,
    )
    assert replay.status_code == 200
    assert replay.json()["data"]["items"] == data["items"]
    assert len(captured) == 1

    configure_gateway(
        client, tmp_path,
        text='{"items":[{"text":"《雾港十二年》","note":"强调时间悬念"}]}',
        captured=captured,
    )
    title = client.post(
        "/api/v1/creative/studio/generate",
        headers={**auth_headers, "Idempotency-Key": "studio-title"},
        json={"kind": "book_title", "instruction": "要有悬念", "consentSendContext": True,
              "draft": draft_payload()},
    )
    assert title.status_code == 200, title.text
    assert title.json()["data"]["items"][0]["text"] == "雾港十二年"

    configure_gateway(
        client, tmp_path,
        text='{"items":[{"text":"场景1 停摆：雨夜捡表，发现时间倒流三息。\\n场景2 试探：用怀表躲过追债。","note":"强冲突"}]}',
        captured=captured,
    )
    detail = client.post(
        "/api/v1/creative/studio/generate",
        headers={**auth_headers, "Idempotency-Key": "studio-detail"},
        json={"kind": "detailed_outline", "instruction": "突出怀表代价", "consentSendContext": True,
              "draft": draft_payload()},
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["kind"] == "detailed_outline"
    assert "场景1 停摆" in detail.json()["data"]["items"][0]["text"]

    configure_gateway(client, tmp_path, text='{"items":[{"text":"陆沉舟","note":"男主"}]}')
    names = client.post(
        "/api/v1/creative/studio/generate",
        headers={**auth_headers, "Idempotency-Key": "studio-names"},
        json={"kind": "names", "instruction": "冷峻一点", "consentSendContext": True,
              "draft": draft_payload()},
    )
    assert names.status_code == 200, names.text
    assert names.json()["data"]["items"][0]["text"] == "陆沉舟"