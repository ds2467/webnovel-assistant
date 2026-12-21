"""H2: truncated model output is detected, flagged and never silently adopted."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_rail_actions_api import write_body


TRUNCATED_TEXT = "他缓缓抽出长剑，声音很低。「别过来。」她"


def configure(
    client: TestClient,
    tmp_path: Path,
    text: str = TRUNCATED_TEXT,
    finish_reason: str = "length",
):
    store = CredentialStore(tmp_path / "llm.json")
    store.save(
        "sk-test-key",
        ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"),
    )

    def transport(url, headers, body, timeout):
        assert headers["Authorization"].startswith("Bearer ")
        payload = {
            "choices": [{"message": {"content": text}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 40},
        }
        return 200, json.dumps(payload)

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.model_gateway = gateway
    for name in (
        "draft_service", "continue_service", "review_service",
        "outline_ai_service", "deflavor_service",
    ):
        getattr(client.app.state, name)._gateway = gateway


def test_truncated_draft_is_flagged_on_result_and_candidate(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure(client, tmp_path)
    project, headers = open_project(client, auth_headers, tmp_path / "作品截断草稿")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-trunc-draft")

    resp = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "trunc-draft"},
        json={"chapterId": chapter["id"], "maxChars": 800, "consentSendContext": True},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["truncated"] is True
    assert "长度上限" in data["note"]

    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert len(candidates) == 1
    assert candidates[0]["candidate"]["truncated"] is True

    body = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]
    assert body == ""


def test_complete_draft_is_not_flagged(client: TestClient, auth_headers, tmp_path: Path):
    configure(client, tmp_path, finish_reason="stop")
    project, headers = open_project(client, auth_headers, tmp_path / "作品完整草稿")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-stop-draft")

    resp = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "stop-draft"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["truncated"] is False
    assert "长度上限" not in data["note"]
    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert candidates[0]["candidate"]["truncated"] is False


def test_truncated_continue_is_flagged_on_result_and_candidate(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure(client, tmp_path)
    project, headers = open_project(client, auth_headers, tmp_path / "作品截断续写")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-trunc-continue")
    write_body(client, headers, pid, chapter, "雨夜，林岚停在客栈门口。", "trunc-continue")

    resp = client.post(
        f"/api/v1/projects/{pid}/continue/generate",
        headers={**headers, "Idempotency-Key": "trunc-continue"},
        json={"chapterId": chapter["id"], "maxChars": 600, "consentSendContext": True},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["truncated"] is True
    assert "长度上限" in data["note"]

    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert len(candidates) == 1
    assert candidates[0]["candidate"]["truncated"] is True


def test_truncated_deflavor_is_rejected_without_candidate(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure(client, tmp_path)
    project, headers = open_project(client, auth_headers, tmp_path / "作品截断去味")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-trunc-deflavor")
    original = "他缓缓地抽出了长剑，仿佛一切都静止了。"
    write_body(client, headers, pid, chapter, original, "trunc-deflavor")

    resp = client.post(
        f"/api/v1/projects/{pid}/deflavor/generate",
        headers={**headers, "Idempotency-Key": "trunc-deflavor"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert resp.status_code == 502, resp.text
    assert resp.json()["code"] == "E_LLM_TRUNCATED"

    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert candidates == []
    body = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]
    assert body == original


def test_truncated_review_and_outline_raise_typed_error(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure(client, tmp_path)
    project, headers = open_project(client, auth_headers, tmp_path / "作品截断审查细纲")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-trunc-review")
    write_body(client, headers, pid, chapter, "林岚推门而入。窗外雨声很大。", "trunc-review")

    review = client.post(
        f"/api/v1/projects/{pid}/review/generate",
        headers={**headers, "Idempotency-Key": "trunc-review"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert review.status_code == 502, review.text
    assert review.json()["code"] == "E_LLM_TRUNCATED"

    outline = client.post(
        f"/api/v1/projects/{pid}/outline-ai/generate",
        headers={**headers, "Idempotency-Key": "trunc-outline"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert outline.status_code == 502, outline.text
    assert outline.json()["code"] == "E_LLM_TRUNCATED"
    assert client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"] == []