"""A11/A13/A14 end-to-end: consent-gated draft → AI candidate, manuscript intact."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from tests.integration.test_chapters_api import (
    create_chapter,
    edit_payload,
    open_project,
)


GENERATED = "他缓缓抽出长剑，声音很低。「别过来。」她停住了。"


def fake_transport(text=GENERATED):
    def _transport(url, headers, body, timeout):
        # The Authorization header must carry a Bearer token, never logged here.
        assert headers["Authorization"].startswith("Bearer ")
        payload = {
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 40},
        }
        return 200, json.dumps(payload)
    return _transport


def configure(client, monkeypatch_path: Path, text=GENERATED):
    store = CredentialStore(monkeypatch_path / "llm.json")
    store.save("sk-test-key", ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"))
    client.app.state.credential_store = store
    from app.llm_gateway import ModelGateway
    client.app.state.model_gateway = ModelGateway(store, transport=fake_transport(text), backoff=0, sleep=lambda _: None)
    client.app.state.draft_service._gateway = client.app.state.model_gateway


def add_banned(client, headers, pid, term, key):
    return client.post(
        f"/api/v1/projects/{pid}/style-profile/banned",
        headers={**headers, "Idempotency-Key": key},
        json={"term": term, "note": "草稿过滤"},
    )


def test_context_preview_excludes_manuscript_body(client: TestClient, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-preview")
    # Put a distinctive sentence into the chapter body.
    fh = chapter["fileHash"]
    client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": "edit-body", "If-Match": fh},
        json=edit_payload(fh, "绝密正文句子不应外发", 1, 0, 0),
    )
    client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/saves",
        headers={**headers, "Idempotency-Key": "save-body", "If-Match": fh},
        json={},
    )

    resp = client.get(
        f"/api/v1/projects/{pid}/draft/context-preview",
        headers=headers,
        params={"chapterId": chapter["id"]},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["containsManuscript"] is False
    blob = json.dumps(data, ensure_ascii=False)
    assert "绝密正文句子不应外发" not in blob


def test_generate_requires_consent(client: TestClient, auth_headers, tmp_path: Path):
    configure(client, tmp_path)
    project, headers = open_project(client, auth_headers, tmp_path / "作品2")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-consent")

    no_consent = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "gen-noconsent"},
        json={"chapterId": chapter["id"], "maxChars": 800},
    )
    assert no_consent.status_code == 422, no_consent.text


def test_generate_creates_ai_candidate_and_filters(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure(client, tmp_path)
    project, headers = open_project(client, auth_headers, tmp_path / "作品3")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-gen")
    add_banned(client, headers, pid, "绝密", "ban-gen")

    before = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]

    resp = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "gen-1"},
        json={
            "chapterId": chapter["id"],
            "instruction": "冷静克制",
            "maxChars": 800,
            "consentSendContext": True,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["text"] == GENERATED
    assert data["totalTokens"] == 160
    assert data["readinessLevel"] in ("insufficient", "provisional", "ready")
    assert data["contextPreview"]["containsManuscript"] is False

    # The AI candidate exists in the candidate list, source=ai, body unchanged.
    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert len(candidates) == 1
    assert candidates[0]["candidate"]["source"] == "ai"
    after = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]
    assert after == before  # never wrote the manuscript


def test_generate_reports_banned_hits(client: TestClient, auth_headers, tmp_path: Path):
    configure(client, tmp_path, text="这里出现了绝密内容。")
    project, headers = open_project(client, auth_headers, tmp_path / "作品4")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-filter")
    add_banned(client, headers, pid, "绝密", "ban-filter")

    resp = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "gen-hit"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert resp.status_code == 200, resp.text
    hits = resp.json()["data"]["filteredHits"]
    assert any(h["term"] == "绝密" for h in hits)
