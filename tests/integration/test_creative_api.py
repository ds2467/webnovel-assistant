"""P1-5: creative toolbox — golden opening, golden finger, and name generator."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import open_project


def configure_gateway(
    client: TestClient,
    tmp_path: Path,
    *,
    text: str,
    finish_reason: str = "stop",
    captured: list | None = None,
):
    store = CredentialStore(tmp_path / "llm-creative.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))

    def transport(url, headers, body, timeout):
        if captured is not None:
            captured.append(json.loads(body.decode("utf-8")))
        payload = {
            "choices": [{"message": {"content": text}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 200, "completion_tokens": 100},
        }
        return 200, json.dumps(payload)

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.creative_service._gateway = gateway
    client.app.state.creative_service._meta._gateway = gateway


def seed_book(client: TestClient, headers, pid: str):
    created = client.post(
        f"/api/v1/projects/{pid}/bible/entries",
        headers={**headers, "Idempotency-Key": "creative-bible-1"},
        json={"type": "worldview", "name": "雾都", "fields": {}, "body": "终年大雾的蒸汽都市。"},
    )
    assert created.status_code == 201, created.text
    outline = client.patch(
        f"/api/v1/projects/{pid}/outline",
        headers={**headers, "Idempotency-Key": "creative-outline-1"},
        json={"volumes": [{
            "title": "卷一", "summary": "修表匠发现账本秘密",
            "chapters": [{"title": "雨夜", "summary": "开篇遇险"}],
        }]},
    )
    assert outline.status_code == 200, outline.text


def test_creative_opening_generate_preview_idempotency_and_ledger(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure_gateway(
        client, tmp_path,
        text='{"items":[{"text":"雨砸在码头铁皮上，他怀中怀表突然停了。","note":"危机开局"}]}',
        captured=captured,
    )
    project, headers = open_project(client, auth_headers, tmp_path / "创意开篇")
    pid = project["projectId"]

    preview = client.get(f"/api/v1/projects/{pid}/creative/context-preview", headers=headers)
    assert preview.status_code == 200, preview.text
    assert preview.json()["data"]["containsManuscript"] is False

    refused = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "cr-no-consent"},
        json={"kind": "opening", "instruction": "", "consentSendContext": False},
    )
    assert refused.status_code == 422, refused.text

    empty = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "cr-empty"},
        json={"kind": "opening", "instruction": "", "consentSendContext": True},
    )
    assert empty.status_code == 422, empty.text

    seed_book(client, headers, pid)
    generated = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "cr-opening"},
        json={
            "kind": "opening", "instruction": "开篇就要有危机", "count": 2,
            "consentSendContext": True,
        },
    )
    assert generated.status_code == 200, generated.text
    data = generated.json()["data"]
    assert data["kind"] == "opening"
    assert data["items"] == [{"text": "雨砸在码头铁皮上，他怀中怀表突然停了。", "note": "危机开局"}]
    assert data["contextPreview"]["containsManuscript"] is False
    assert "开篇候选" in data["note"]
    assert len(captured) == 1
    sent = captured[0]["messages"][1]["content"]
    assert "开篇就要有危机" in sent and "终年大雾的蒸汽都市" in sent

    replay = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "cr-opening"},
        json={
            "kind": "opening", "instruction": "开篇就要有危机", "count": 2,
            "consentSendContext": True,
        },
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["items"] == data["items"]
    assert len(captured) == 1

    ledger = client.get(f"/api/v1/projects/{pid}/cost-ledger", headers=headers).json()["data"]
    assert ledger["totals"]["byOperation"]["creative"]["calls"] == 1


def test_creative_golden_finger_and_names_with_instruction_only(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure_gateway(
        client, tmp_path,
        text='[{"text":"停摆怀表：能让周围时间慢三息，但每次使用自己会失去一段记忆。","note":"代价明确"},'
             '{"text":"旧账本：写下名字即可预支对方一次霉运。","note":"冲突感强"}]',
        captured=captured,
    )
    project, headers = open_project(client, auth_headers, tmp_path / "创意脑洞")
    pid = project["projectId"]
    seed_book(client, headers, pid)

    finger = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "cr-finger"},
        json={
            "kind": "golden_finger", "instruction": "代价要足够痛", "count": 2,
            "consentSendContext": True,
        },
    )
    assert finger.status_code == 200, finger.text
    data = finger.json()["data"]
    assert data["kind"] == "golden_finger"
    assert len(data["items"]) == 2
    assert "停摆怀表" in data["items"][0]["text"]
    assert "金手指方案" in data["note"]

    configure_gateway(
        client, tmp_path,
        text='{"items":[{"text":"陆沉舟","note":"沉稳，适合男主"},{"text":"苏晚照","note":"清冷，适合女主"}]}',
        captured=captured,
    )
    names = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "cr-names"},
        json={
            "kind": "names", "instruction": "主角名字要冷一点", "count": 2,
            "consentSendContext": True,
        },
    )
    assert names.status_code == 200, names.text
    name_data = names.json()["data"]
    assert name_data["kind"] == "names"
    assert [item["text"] for item in name_data["items"]] == ["陆沉舟", "苏晚照"]
    assert "查重" in name_data["note"]
    assert "主角名字要冷一点" in captured[-1]["messages"][1]["content"]


def test_creative_names_allow_instruction_without_outline(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure_gateway(
        client, tmp_path,
        text="一、沈砚秋——清冷谋士型\n二、顾长风——爽朗将领型",
    )
    project, headers = open_project(client, auth_headers, tmp_path / "仅起名")
    pid = project["projectId"]

    resp = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "cr-names-empty"},
        json={
            "kind": "names", "instruction": "古风男主和男配", "consentSendContext": True,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert [item["text"] for item in data["items"]] == ["沈砚秋", "顾长风"]
    assert "作品大纲与设定较少" in data["note"]

    configure_gateway(client, tmp_path, text="半截", finish_reason="length")
    trunc = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "cr-trunc"},
        json={"kind": "names", "instruction": "古风", "consentSendContext": True},
    )
    assert trunc.status_code == 502, trunc.text
    assert trunc.json()["code"] == "E_LLM_TRUNCATED"

    configure_gateway(client, tmp_path, text="完全不是名字的超长文本" * 8)
    bad = client.post(
        f"/api/v1/projects/{pid}/creative/generate",
        headers={**headers, "Idempotency-Key": "cr-bad"},
        json={"kind": "names", "instruction": "古风", "consentSendContext": True},
    )
    assert bad.status_code == 502, bad.text
    assert bad.json()["code"] == "E_LLM_BAD_RESPONSE"