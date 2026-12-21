"""P0-1 API: selection rewrite preview/generate — bounded context, consent, no writes."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_rail_actions_api import write_body


def configure(
    client: TestClient, tmp_path: Path, text: str = "怀表在雨里滴答作响，像有人在数着秒。",
    finish_reason: str = "stop", captured: list | None = None,
):
    store = CredentialStore(tmp_path / "llm.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))

    def transport(url, headers, body, timeout):
        if captured is not None:
            captured.append(json.loads(body.decode("utf-8")))
        payload = {
            "choices": [{"message": {"content": text}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 200, "completion_tokens": 60},
        }
        return 200, json.dumps(payload)

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.rewrite_service._gateway = gateway
    return gateway


def test_rewrite_preview_sends_only_selection_and_task(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品改写预览")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-rw-preview")
    write_body(client, headers, pid, chapter, "前文很长很长。怀表在雨里滴答作响。后文也很长很长。", "rw")
    full = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]

    resp = client.post(
        f"/api/v1/projects/{pid}/rewrite/context-preview",
        headers=headers,
        json={"chapterId": chapter["id"], "selection": "怀表在雨里滴答作响。"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["containsManuscript"] is True
    keys = [block["key"] for block in data["blocks"]]
    assert keys[0] == "selection"
    assert data["blocks"][0]["text"] == "怀表在雨里滴答作响。"
    combined = "".join(block["text"] for block in data["blocks"])
    assert "前文很长很长" not in combined and "后文也很长很长" not in combined
    assert full not in combined

    # Blank selection is rejected at validation.
    blank = client.post(
        f"/api/v1/projects/{pid}/rewrite/context-preview",
        headers=headers,
        json={"chapterId": chapter["id"], "selection": "   "},
    )
    assert blank.status_code == 400, blank.text


def test_rewrite_generate_returns_advisory_text_without_creating_candidate(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure(client, tmp_path, captured=captured)
    project, headers = open_project(client, auth_headers, tmp_path / "作品改写生成")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-rw-gen")
    original = "雨夜，怀表滴答。"
    write_body(client, headers, pid, chapter, original, "rw")

    # Consent is mandatory.
    refused = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers={**headers, "Idempotency-Key": "rw-no-consent"},
        json={"chapterId": chapter["id"], "action": "expand", "selection": "怀表滴答。",
              "instruction": "", "consentSendContext": False},
    )
    assert refused.status_code == 422, refused.text

    # Idempotency-Key is mandatory.
    no_key = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers=headers,
        json={"chapterId": chapter["id"], "action": "expand", "selection": "怀表滴答。",
              "consentSendContext": True},
    )
    assert no_key.status_code == 400, no_key.text

    first = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers={**headers, "Idempotency-Key": "rw-1"},
        json={"chapterId": chapter["id"], "action": "expand", "selection": "怀表滴答。",
              "instruction": "更紧张", "consentSendContext": True},
    )
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data["action"] == "expand"
    assert data["text"].startswith("怀表在雨里")
    assert data["originalChars"] == len("怀表滴答。")
    assert data["rewrittenChars"] == len(data["text"])
    assert data["contextPreview"]["containsManuscript"] is True
    assert data["contextPreview"]["blocks"][0]["text"] == "怀表滴答。"
    assert data["filteredHits"] == []
    assert "不会自动改动正文" in data["note"]

    assert len(captured) == 1
    user_content = captured[0]["messages"][1]["content"]
    assert "怀表滴答。" in user_content
    assert "更紧张" in user_content
    assert "雨夜，怀表滴答。" not in user_content  # only the selection, not full chapter
    assert captured[0]["messages"][0]["content"].count("扩写") >= 1

    # Same Idempotency-Key replays without calling the model again.
    replay = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers={**headers, "Idempotency-Key": "rw-1"},
        json={"chapterId": chapter["id"], "action": "expand", "selection": "怀表滴答。",
              "instruction": "更紧张", "consentSendContext": True},
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["text"] == data["text"]
    assert len(captured) == 1

    # Advisory only: chapter body untouched, no candidate created.
    current = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]
    assert current["body"] == original
    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert candidates == []


def test_rewrite_generate_rejects_truncated_output(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure(client, tmp_path, text="怀表在雨里", finish_reason="length")
    project, headers = open_project(client, auth_headers, tmp_path / "作品改写截断")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-rw-trunc")
    write_body(client, headers, pid, chapter, "怀表滴答。", "rw")

    resp = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers={**headers, "Idempotency-Key": "rw-trunc"},
        json={"chapterId": chapter["id"], "action": "expand", "selection": "怀表滴答。",
              "consentSendContext": True},
    )
    assert resp.status_code == 502, resp.text
    assert resp.json()["code"] == "E_LLM_TRUNCATED"