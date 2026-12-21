"""2.0 right-rail extension end-to-end: AI outline, AI de-flavor, A15 ledger."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from app.models import GrantKind, Platform, ProjectContext, WriteGrant
from app.storage.cost_ledger import COST_LEDGER_PATH
from app.use_cases.cost_ledger import CostLedgerService
from tests.integration.test_chapters_api import (
    create_chapter,
    edit_payload,
    open_project,
)


OUTLINE_JSON = json.dumps({
    "scenes": [
        {
            "title": "客栈门前",
            "purpose": "交代抵达与窘境",
            "beats": ["雨夜敲门", "掌柜打量旧剑"],
            "conflict": "房钱不够",
            "turn": "二楼有人喊出他的名字",
        },
        {
            "title": "旧识重逢",
            "purpose": "引出旧案线索",
            "beats": ["上楼见故人", "对质三年前旧事"],
            "conflict": "彼此隐瞒",
            "turn": "故人递来半枚玉佩",
        },
    ],
}, ensure_ascii=False)

DEFLAVORED = "他抽出长剑，声音很轻：「别过来。」她停住了。"


def fake_transport(text: str, captured: list | None = None):
    def _transport(url, headers, body, timeout):
        assert headers["Authorization"].startswith("Bearer ")
        if captured is not None:
            captured.append(json.loads(body.decode("utf-8")))
        return 200, json.dumps({
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 40},
        })
    return _transport


def configure(client: TestClient, tmp_path: Path, text: str, captured: list | None = None):
    store = CredentialStore(tmp_path / "llm.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))
    client.app.state.credential_store = store
    gateway = ModelGateway(
        store, transport=fake_transport(text, captured), backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.model_gateway = gateway
    client.app.state.draft_service._gateway = gateway
    client.app.state.continue_service._gateway = gateway
    client.app.state.review_service._gateway = gateway
    client.app.state.outline_ai_service._gateway = gateway
    client.app.state.deflavor_service._gateway = gateway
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


def add_banned(client: TestClient, headers: dict, pid: str, term: str, key: str):
    resp = client.post(
        f"/api/v1/projects/{pid}/style-profile/banned",
        headers={**headers, "Idempotency-Key": key},
        json={"term": term, "note": "去味过滤"},
    )
    assert resp.status_code == 201, resp.text


def make_context(root: Path) -> ProjectContext:
    from datetime import datetime, timezone
    from uuid import uuid4

    return ProjectContext(
        project_id=uuid4(), root=root, page_session_id=uuid4(), schema_version=1,
        platform=Platform.NONE,
        grant=WriteGrant(
            token="t", kind=GrantKind.PROJECT, root=root,
            created_at=datetime.now(timezone.utc),
        ),
    )


def test_outline_preview_is_body_free_and_generate_writes_nothing(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure(client, tmp_path, OUTLINE_JSON, captured)
    project, headers = open_project(client, auth_headers, tmp_path / "作品细纲")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-outline")
    secret_body = "绝密正文句子不该进入细纲上下文。"
    write_body(client, headers, pid, chapter, secret_body, "outline")

    preview = client.get(
        f"/api/v1/projects/{pid}/outline-ai/context-preview",
        headers=headers, params={"chapterId": chapter["id"]},
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert data["containsManuscript"] is False
    assert all(block["key"] != "manuscript_body" for block in data["blocks"])
    assert secret_body not in json.dumps(data, ensure_ascii=False)

    no_consent = client.post(
        f"/api/v1/projects/{pid}/outline-ai/generate",
        headers={**headers, "Idempotency-Key": "outline-no-consent"},
        json={"chapterId": chapter["id"], "sceneCount": 2},
    )
    assert no_consent.status_code == 422, no_consent.text
    assert captured == []

    resp = client.post(
        f"/api/v1/projects/{pid}/outline-ai/generate",
        headers={**headers, "Idempotency-Key": "outline-generate-1"},
        json={"chapterId": chapter["id"], "sceneCount": 2, "instruction": "先抑后扬",
              "consentSendContext": True},
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()["data"]
    assert [scene["title"] for scene in result["scenes"]] == ["客栈门前", "旧识重逢"]
    assert result["scenes"][0]["beats"] == ["雨夜敲门", "掌柜打量旧剑"]
    assert result["totalTokens"] == 160
    assert result["contextPreview"]["containsManuscript"] is False
    assert "不会改动正文或章卡" in result["note"]
    sent = json.dumps(captured[0], ensure_ascii=False)
    assert "先抑后扬" in sent
    assert secret_body not in sent  # body stays off the wire for outline

    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert candidates == []
    body_after = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]
    assert secret_body in body_after


def test_outline_generate_is_idempotent(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure(client, tmp_path, OUTLINE_JSON, captured)
    project, headers = open_project(client, auth_headers, tmp_path / "细纲幂等")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-outline-idem")
    req_headers = {**headers, "Idempotency-Key": "outline-idem-key"}
    body = {"chapterId": chapter["id"], "sceneCount": 2, "consentSendContext": True}

    first = client.post(f"/api/v1/projects/{pid}/outline-ai/generate", headers=req_headers, json=body)
    second = client.post(f"/api/v1/projects/{pid}/outline-ai/generate", headers=req_headers, json=body)
    assert first.status_code == 200 and second.status_code == 200
    assert len(captured) == 1
    assert first.json()["data"]["scenes"] == second.json()["data"]["scenes"]


def test_outline_malformed_output_is_typed_error(client: TestClient, auth_headers, tmp_path: Path):
    configure(client, tmp_path, "这不是结构化细纲")
    project, headers = open_project(client, auth_headers, tmp_path / "作品细纲坏输出")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-outline-bad")
    resp = client.post(
        f"/api/v1/projects/{pid}/outline-ai/generate",
        headers={**headers, "Idempotency-Key": "outline-bad-output"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert resp.status_code == 502, resp.text
    assert resp.json()["code"] == "E_LLM_BAD_RESPONSE"


def test_deflavor_requires_consent_and_body(client: TestClient, auth_headers, tmp_path: Path):
    configure(client, tmp_path, DEFLAVORED)
    project, headers = open_project(client, auth_headers, tmp_path / "作品去味守卫")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-deflavor-guard")

    empty = client.post(
        f"/api/v1/projects/{pid}/deflavor/generate",
        headers={**headers, "Idempotency-Key": "deflavor-empty"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert empty.status_code == 422, empty.text

    write_body(client, headers, pid, chapter, "他仿佛明白了什么。", "deflavor-consent")
    no_consent = client.post(
        f"/api/v1/projects/{pid}/deflavor/generate",
        headers={**headers, "Idempotency-Key": "deflavor-noconsent"},
        json={"chapterId": chapter["id"]},
    )
    assert no_consent.status_code == 422, no_consent.text


def test_deflavor_creates_ai_candidate_and_keeps_manuscript(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure(client, tmp_path, DEFLAVORED, captured)
    project, headers = open_project(client, auth_headers, tmp_path / "作品去味")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-deflavor")
    original = "他缓缓地抽出了长剑，仿佛一切都静止了。"
    write_body(client, headers, pid, chapter, original, "deflavor")
    add_banned(client, headers, pid, "别过来", "ban-deflavor")

    preview = client.get(
        f"/api/v1/projects/{pid}/deflavor/context-preview",
        headers=headers, params={"chapterId": chapter["id"]},
    )
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()["data"]
    assert preview_data["containsManuscript"] is True
    assert original in json.dumps(preview_data, ensure_ascii=False)

    resp = client.post(
        f"/api/v1/projects/{pid}/deflavor/generate",
        headers={**headers, "Idempotency-Key": "deflavor-1"},
        json={"chapterId": chapter["id"], "instruction": "保留对白语气",
              "consentSendContext": True},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["text"] == DEFLAVORED
    assert data["candidateId"].startswith("cand-")
    assert data["contextPreview"]["containsManuscript"] is True
    assert data["originalChars"] == len(original)
    assert data["rewrittenChars"] == len(DEFLAVORED)
    assert any(hit["term"] == "别过来" for hit in data["filteredHits"])
    assert "替换正文" in data["note"]
    sent = json.dumps(captured[0], ensure_ascii=False)
    assert "保留对白语气" in sent
    assert original in sent

    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert len(candidates) == 1
    assert candidates[0]["candidate"]["source"] == "ai"
    assert candidates[0]["candidate"]["title"].startswith("AI 去味")
    body_after = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]
    assert body_after == original  # candidate only, manuscript untouched


def test_deflavor_rejects_overlong_chapter(client: TestClient, auth_headers, tmp_path: Path):
    configure(client, tmp_path, DEFLAVORED)
    project, headers = open_project(client, auth_headers, tmp_path / "作品去味超长")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-deflavor-long")
    write_body(client, headers, pid, chapter, "长" * 6001, "deflavor-long")
    resp = client.post(
        f"/api/v1/projects/{pid}/deflavor/generate",
        headers={**headers, "Idempotency-Key": "deflavor-long"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert resp.status_code == 422, resp.text
    assert "6000" in resp.json()["message"]


def test_cost_ledger_persists_and_covers_outline_deflavor_failures(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure(client, tmp_path, OUTLINE_JSON)
    project, headers = open_project(client, auth_headers, tmp_path / "作品台账")
    pid = project["projectId"]
    root = tmp_path / "作品台账"
    chapter = create_chapter(client, headers, pid, "ch-ledger")
    write_body(client, headers, pid, chapter, "绝密正文句子不应写进台账。", "ledger")

    # Outline call (outline) — advisory only.
    ok = client.post(
        f"/api/v1/projects/{pid}/outline-ai/generate",
        headers={**headers, "Idempotency-Key": "ledger-outline"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert ok.status_code == 200, ok.text

    # De-flavor call (deflavor) — candidate path.
    configure(client, tmp_path, DEFLAVORED)
    flavored = client.post(
        f"/api/v1/projects/{pid}/deflavor/generate",
        headers={**headers, "Idempotency-Key": "ledger-deflavor"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert flavored.status_code == 200, flavored.text

    resp = client.get(f"/api/v1/projects/{pid}/cost-ledger", headers=headers)
    assert resp.status_code == 200, resp.text
    ledger = resp.json()["data"]
    assert ledger["totals"]["calls"] == 2
    assert ledger["totals"]["failedCalls"] == 0
    assert ledger["totals"]["totalTokens"] == 320
    assert set(ledger["totals"]["byOperation"]) == {"outline", "deflavor"}
    assert [entry["operation"] for entry in ledger["entries"]] == ["deflavor", "outline"]
    assert ledger["maxEntries"] == 200

    # On-disk document survives a fresh service instance and holds no content/secret.
    raw = (root / COST_LEDGER_PATH).read_text("utf-8")
    assert "绝密正文句子不应写进台账" not in raw
    assert DEFLAVORED not in raw
    assert "sk-test-key" not in raw
    persisted = CostLedgerService().view(make_context(root))
    assert persisted.totals.calls == 2 and persisted.totals.total_tokens == 320

    # Failure path: auth error is recorded as a failed call with its typed code.
    configure(client, tmp_path, "x")
    store = CredentialStore(tmp_path / "llm-bad.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))
    client.app.state.outline_ai_service._gateway = ModelGateway(
        store, transport=lambda *a: (401, "denied"), backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    failed = client.post(
        f"/api/v1/projects/{pid}/outline-ai/generate",
        headers={**headers, "Idempotency-Key": "ledger-outline-auth-fail"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert failed.status_code == 502 and failed.json()["code"] == "E_LLM_AUTH"
    after = client.get(f"/api/v1/projects/{pid}/cost-ledger", headers=headers).json()["data"]
    assert after["totals"]["calls"] == 3
    assert after["totals"]["failedCalls"] == 1
    assert after["totals"]["lastErrorCode"] == "E_LLM_AUTH"
    assert after["entries"][0]["ok"] is False
