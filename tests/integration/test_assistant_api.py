"""A11 extension end-to-end: AI continuation & AI review in the right rail.

Continuation carries a bounded manuscript tail (preview shows it; consent gates
it) and lands only as an AI candidate. Review returns suspicious points only,
cites entries and never writes the chapter or creates a candidate.
"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import (
    create_chapter,
    edit_payload,
    open_project,
)


CONTINUATION = "他抬起手，推开了那扇吱呀作响的木门。"
REVIEW_JSON = json.dumps({
    "findings": [
        {
            "category": "人物",
            "excerpt": "窗外雨声很大。",
            "reason": "与上一章“晴空万里”的天气可能冲突",
            "suggestion": "核对时间线",
            "source": "林岚",
        },
        {
            "category": "逻辑",
            "excerpt": "他推门而入。",
            "reason": "上一句说门已锁，此处缺少开锁交代",
            "suggestion": "补一句动作过渡",
            "source": "",
        },
    ],
}, ensure_ascii=False)


def fake_transport(text: str, captured: list | None = None):
    def _transport(url, headers, body, timeout):
        assert headers["Authorization"].startswith("Bearer ")
        if captured is not None:
            captured.append(json.loads(body.decode("utf-8")))
        payload = {
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 40},
        }
        return 200, json.dumps(payload)
    return _transport


def configure(client: TestClient, tmp_path: Path, text: str, captured: list | None = None):
    store = CredentialStore(tmp_path / "llm.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))
    client.app.state.credential_store = store
    gateway = ModelGateway(
        store, transport=fake_transport(text, captured), backoff=0, sleep=lambda _: None,
    )
    client.app.state.model_gateway = gateway
    client.app.state.draft_service._gateway = gateway
    client.app.state.continue_service._gateway = gateway
    client.app.state.review_service._gateway = gateway
    return store


def write_body(client: TestClient, headers: dict, pid: str, chapter: dict, text: str, tag: str):
    fh = chapter["fileHash"]
    edited = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": f"edit-{tag}", "If-Match": fh},
        json=edit_payload(fh, text, 0, 0, 0),
    )
    assert edited.status_code == 201, edited.text
    saved = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/saves",
        headers={**headers, "Idempotency-Key": f"save-{tag}", "If-Match": fh},
        json={},
    )
    assert saved.status_code == 200, saved.text
    return client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]


def add_banned(client: TestClient, headers: dict, pid: str, term: str, key: str):
    return client.post(
        f"/api/v1/projects/{pid}/style-profile/banned",
        headers={**headers, "Idempotency-Key": key},
        json={"term": term, "note": "续写过滤"},
    )


def test_continue_preview_shows_tail_while_draft_stays_body_free(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品续写预览")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-tail")
    body = write_body(client, headers, pid, chapter, "雨夜抵达雾都。他抬起头看见了那盏灯。", "tail")

    full = client.get(
        f"/api/v1/projects/{pid}/continue/context-preview",
        headers=headers, params={"chapterId": chapter["id"], "tailChars": 12},
    )
    assert full.status_code == 200, full.text
    data = full.json()["data"]
    assert data["containsManuscript"] is True
    tail = next(block for block in data["blocks"] if block["key"] == "manuscript_tail")
    assert tail["text"] == body[-12:]
    assert "看见了那盏灯。" in tail["text"]

    # Without an excerpt the boundary closes again.
    none = client.get(
        f"/api/v1/projects/{pid}/continue/context-preview",
        headers=headers, params={"chapterId": chapter["id"], "tailChars": 0},
    ).json()["data"]
    assert none["containsManuscript"] is False
    assert all(block["key"] != "manuscript_tail" for block in none["blocks"])

    # Draft preview remains manuscript-free (regression of the A14 invariant).
    draft = client.get(
        f"/api/v1/projects/{pid}/draft/context-preview",
        headers=headers, params={"chapterId": chapter["id"]},
    ).json()["data"]
    assert draft["containsManuscript"] is False
    assert "看见了那盏灯" not in json.dumps(draft, ensure_ascii=False)


def test_continue_requires_consent_and_creates_ai_candidate(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure(client, tmp_path, CONTINUATION, captured)
    project, headers = open_project(client, auth_headers, tmp_path / "作品续写")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-continue")
    body = write_body(client, headers, pid, chapter, "雨夜，林岚停在客栈门口。", "continue")
    add_banned(client, headers, pid, "绝密", "ban-continue")

    no_consent = client.post(
        f"/api/v1/projects/{pid}/continue/generate",
        headers={**headers, "Idempotency-Key": "continue-noconsent"},
        json={"chapterId": chapter["id"], "maxChars": 600},
    )
    assert no_consent.status_code == 422, no_consent.text
    assert captured == []

    resp = client.post(
        f"/api/v1/projects/{pid}/continue/generate",
        headers={**headers, "Idempotency-Key": "continue-1"},
        json={
            "chapterId": chapter["id"], "instruction": "更紧张一些",
            "maxChars": 600, "tailChars": 200, "consentSendContext": True,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["text"] == CONTINUATION
    assert data["tailCharsSent"] == len(body)
    assert data["contextPreview"]["containsManuscript"] is True
    assert data["totalTokens"] == 160
    assert data["readinessLevel"] in ("insufficient", "provisional", "ready")
    assert "追加到末尾" in data["note"]

    # The prompt carried the manuscript tail only after consent.
    sent = json.dumps(captured[0], ensure_ascii=False)
    assert "林岚停在客栈门口" in sent
    assert "更紧张一些" in sent

    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert len(candidates) == 1
    assert candidates[0]["candidate"]["source"] == "ai"
    assert candidates[0]["candidate"]["title"].startswith("AI 续写")
    after = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]
    assert after == body  # candidate only, manuscript untouched


def test_continue_reports_banned_hits(client: TestClient, auth_headers, tmp_path: Path):
    configure(client, tmp_path, "这里藏着绝密内容。")
    project, headers = open_project(client, auth_headers, tmp_path / "作品续写过滤")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-continue-filter")
    write_body(client, headers, pid, chapter, "开场一句。", "cfilter")
    add_banned(client, headers, pid, "绝密", "ban-cfilter")

    resp = client.post(
        f"/api/v1/projects/{pid}/continue/generate",
        headers={**headers, "Idempotency-Key": "continue-hit"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert resp.status_code == 200, resp.text
    hits = resp.json()["data"]["filteredHits"]
    assert any(hit["term"] == "绝密" for hit in hits)


def test_review_requires_consent_and_returns_findings_without_writing(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure(client, tmp_path, REVIEW_JSON)
    project, headers = open_project(client, auth_headers, tmp_path / "作品审查")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-review")
    body = write_body(client, headers, pid, chapter, "林岚推门而入。窗外雨声很大。", "review")

    preview = client.get(
        f"/api/v1/projects/{pid}/review/context-preview",
        headers=headers, params={"chapterId": chapter["id"]},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["data"]["containsManuscript"] is True
    assert "林岚推门而入" in json.dumps(preview.json()["data"], ensure_ascii=False)

    no_consent = client.post(
        f"/api/v1/projects/{pid}/review/generate",
        headers={**headers, "Idempotency-Key": "review-generate-no-consent"},
        json={"chapterId": chapter["id"]},
    )
    assert no_consent.status_code == 422, no_consent.text

    resp = client.post(
        f"/api/v1/projects/{pid}/review/generate",
        headers={**headers, "Idempotency-Key": "review-generate-1"},
        json={"chapterId": chapter["id"], "focus": "时间线", "consentSendContext": True},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert len(data["findings"]) == 2
    assert data["findings"][0]["category"] == "人物"
    assert data["findings"][0]["source"] == "林岚"
    assert data["citedEntries"] == ["林岚"]
    assert data["contextPreview"]["containsManuscript"] is True
    assert data["totalTokens"] == 160

    after = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]
    assert after == body  # review never rewrites the chapter
    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert candidates == []  # review never creates a candidate


def test_review_generate_is_idempotent(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure(client, tmp_path, REVIEW_JSON, captured)
    project, headers = open_project(client, auth_headers, tmp_path / "作品审查幂等")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-review-idem")
    write_body(client, headers, pid, chapter, "林岚推门而入。窗外雨声很大。", "review-idem")
    body = {"chapterId": chapter["id"], "consentSendContext": True}
    req_headers = {**headers, "Idempotency-Key": "review-idem-key"}

    first = client.post(f"/api/v1/projects/{pid}/review/generate", headers=req_headers, json=body)
    second = client.post(f"/api/v1/projects/{pid}/review/generate", headers=req_headers, json=body)
    assert first.status_code == 200 and second.status_code == 200
    assert len(captured) == 1
    assert first.json()["data"]["findings"] == second.json()["data"]["findings"]


def test_review_requires_chapter_body(client: TestClient, auth_headers, tmp_path: Path):
    configure(client, tmp_path, REVIEW_JSON)
    project, headers = open_project(client, auth_headers, tmp_path / "作品审查空章")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-review-empty")

    resp = client.post(
        f"/api/v1/projects/{pid}/review/generate",
        headers={**headers, "Idempotency-Key": "review-generate-empty"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert resp.status_code == 422, resp.text


def test_review_malformed_model_output_is_typed_error(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure(client, tmp_path, "这不是 JSON，只是闲聊。")
    project, headers = open_project(client, auth_headers, tmp_path / "作品审查坏输出")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-review-bad")
    body = write_body(client, headers, pid, chapter, "林岚推门而入。", "review-bad")

    resp = client.post(
        f"/api/v1/projects/{pid}/review/generate",
        headers={**headers, "Idempotency-Key": "review-generate-bad"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert resp.status_code == 502, resp.text
    assert resp.json()["code"] == "E_LLM_BAD_RESPONSE"
    after = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]
    assert after == body
