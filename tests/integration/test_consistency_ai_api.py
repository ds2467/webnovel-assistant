"""Integration coverage for P2-17 AI consistency review (rules + AI)."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_consistency_api import seed_full_inputs
from tests.integration.test_versions_api import edit_and_save


AI_FINDINGS = json.dumps({
    "findings": [
        {
            "category": "设定冲突",
            "chapterId": "c-1",
            "excerpt": "旧钥匙在桌上。",
            "reason": "与设定中钥匙已遗失的说法冲突。",
            "suggestion": "核对钥匙来源或补一句交代。",
            "source": "雾都",
        },
        {
            "category": "人物",
            "excerpt": "林岚没有犹豫。",
            "reason": "与前文章卡里的犹豫动机不一致。",
            "suggestion": "核对人物动机。",
            "source": "章卡",
        },
    ],
}, ensure_ascii=False)


def fake_transport(text: str, captured: list | None = None):
    def _transport(url, headers, body, timeout):
        assert headers["Authorization"].startswith("Bearer ")
        if captured is not None:
            captured.append(json.loads(body.decode("utf-8")))
        return 200, json.dumps({
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 140, "completion_tokens": 50},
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
    client.app.state.consistency_ai_service._gateway = gateway
    return store


def setup_book(client: TestClient, auth_headers: dict, tmp_path: Path, name: str):
    root = tmp_path / name
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"],
        0, "林岚抵达雾都。旧钥匙在桌上。", 0, 0, "consistency-ai-body",
    )
    seed_full_inputs(client, headers, pid, chapter["id"])
    return root, project, headers, chapter


def test_ai_consistency_preview_and_generate_are_consent_gated_and_read_only(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    captured: list = []
    configure(client, tmp_path, AI_FINDINGS, captured)
    root, project, headers, chapter = setup_book(
        client, auth_headers, tmp_path, "作品AI一致性"
    )
    pid = project["projectId"]

    preview = client.get(
        f"/api/v1/projects/{pid}/consistency-checks/ai/context-preview",
        headers=headers, params={"chapterId": chapter["id"]},
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert data["containsManuscript"] is True
    assert "林岚抵达雾都" in json.dumps(data, ensure_ascii=False)
    assert any(block["key"] == "settings" for block in data["blocks"])
    assert any(block["key"] == "foreshadows" for block in data["blocks"])
    assert any(block["key"] == "manuscript_body" for block in data["blocks"])

    no_consent = client.post(
        f"/api/v1/projects/{pid}/consistency-checks/ai",
        headers={**headers, "Idempotency-Key": "consistency-ai-no-consent"},
        json={"chapterId": chapter["id"]},
    )
    assert no_consent.status_code == 422, no_consent.text
    assert captured == []

    resp = client.post(
        f"/api/v1/projects/{pid}/consistency-checks/ai",
        headers={**headers, "Idempotency-Key": "consistency-ai-1"},
        json={
            "chapterId": chapter["id"], "focus": "伏笔回收",
            "consentSendContext": True,
        },
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()["data"]
    assert result["chapterId"] == chapter["id"]
    assert result["checkedChapterCount"] == 1
    assert result["ruleReport"]["mode"] == "rules"
    assert len(result["findings"]) == 2
    assert all(finding["chapterId"] == chapter["id"] for finding in result["findings"])
    assert result["citedEntries"] == ["雾都", "章卡"]
    assert result["totalTokens"] == 190
    assert "伏笔回收" in json.dumps(captured[0], ensure_ascii=False)
    assert any(block["key"] == "foreshadows" for block in result["contextPreview"]["blocks"])

    current = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]["body"]
    assert current == "林岚抵达雾都。旧钥匙在桌上。"
    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert candidates == []
    assert list((root / "06-审稿").iterdir()) == []

    # Same key returns the cached result without calling the provider again.
    replay = client.post(
        f"/api/v1/projects/{pid}/consistency-checks/ai",
        headers={**headers, "Idempotency-Key": "consistency-ai-1"},
        json={
            "chapterId": chapter["id"], "focus": "伏笔回收",
            "consentSendContext": True,
        },
    )
    assert replay.status_code == 200, replay.text
    assert len(captured) == 1
    assert replay.json()["data"]["findings"] == result["findings"]


def test_ai_consistency_requires_all_four_inputs_before_calling_model(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    captured: list = []
    configure(client, tmp_path, AI_FINDINGS, captured)
    project, headers = open_project(client, auth_headers, tmp_path / "作品AI一致性门禁")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"],
        0, "林岚抵达雾都。", 0, 0, "consistency-ai-gate",
    )

    resp = client.post(
        f"/api/v1/projects/{pid}/consistency-checks/ai",
        headers={**headers, "Idempotency-Key": "consistency-ai-gate"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert resp.status_code == 422, resp.text
    assert captured == []


def test_ai_consistency_context_includes_rule_findings_for_stale_summary(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    configure(client, tmp_path, AI_FINDINGS)
    root, project, headers, chapter = setup_book(
        client, auth_headers, tmp_path, "作品AI规则合流"
    )
    pid = project["projectId"]
    current = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]
    body = current["body"]
    edit_and_save(
        client, headers, pid, chapter["id"], current["fileHash"], 1,
        "\n新增一句。", len(body), len(body), "consistency-ai-stale",
    )

    preview = client.get(
        f"/api/v1/projects/{pid}/consistency-checks/ai/context-preview",
        headers=headers, params={"chapterId": chapter["id"]},
    )
    assert preview.status_code == 200, preview.text
    blocks = {block["key"]: block["text"] for block in preview.json()["data"]["blocks"]}
    assert "rule_findings" in blocks
    assert "SUMMARY_STALE" in blocks["rule_findings"]


def test_ai_consistency_book_scope_clips_chapter_ids_and_notes_limit(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    captured: list = []
    configure(client, tmp_path, json.dumps({
        "findings": [{
            "category": "时间线", "chapterId": "c-999", "excerpt": "旧钥匙",
            "reason": "时间线可疑", "suggestion": "核对日期", "source": "章卡",
        }],
    }, ensure_ascii=False), captured)
    root, project, headers, chapter = setup_book(
        client, auth_headers, tmp_path, "作品AI全书复核"
    )
    pid = project["projectId"]

    resp = client.post(
        f"/api/v1/projects/{pid}/consistency-checks/ai",
        headers={**headers, "Idempotency-Key": "consistency-ai-book"},
        json={"consentSendContext": True},
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()["data"]
    assert result["chapterId"] is None
    assert result["checkedChapterCount"] == 1
    assert result["findings"][0]["chapterId"] is None
    assert "节选" in result["note"]
    sent = captured[0]["messages"][1]["content"]
    assert "全书一致性复核" in sent
    assert "林岚抵达雾都" in sent