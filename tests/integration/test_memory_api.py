"""Integration coverage for memory 2.0: extraction, canon adoption, auto-trigger, recall."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_candidates_api import adopt_candidate, create_candidate
from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_versions_api import edit_and_save


CHAPTER_ONE = (
    "林岚在雾都醒来，左臂缠着绷带。\n\n"
    "她把旧怀表塞进苏晚手里，转身走进雨里。\n\n"
    "暗处有人提起「青铜钥匙」，却没有说完。"
)

EXTRACTION = json.dumps({
    "characters": [
        {"name": "林岚", "state": "左臂受伤，身在雾都", "evidence": "林岚在雾都醒来，左臂缠着绷带。"},
        {"name": "苏晚", "state": "接过旧怀表", "evidence": "她把旧怀表塞进苏晚手里"},
    ],
    "relationships": [
        {"source": "林岚", "target": "苏晚", "change": "托付旧怀表", "evidence": "她把旧怀表塞进苏晚手里"},
    ],
    "foreshadows": [
        {"action": "plant", "type": "信物", "subject": "青铜钥匙",
         "change": "青铜钥匙首次被提及", "evidence": "「青铜钥匙」", "targetId": ""},
    ],
}, ensure_ascii=False)


def configure_gateway(client: TestClient, tmp_path: Path, reply, captured: list | None = None):
    store = CredentialStore(tmp_path / "llm-memory.json")
    store.save(
        "sk-test-key",
        ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"),
    )

    def transport(url, headers, body, timeout):
        payload = json.loads(body.decode("utf-8"))
        if captured is not None:
            captured.append(payload)
        text = reply(payload) if callable(reply) else reply
        return 200, json.dumps({
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 60},
        })

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.model_gateway = gateway
    client.app.state.memory_service._gateway = gateway
    return gateway


def memory_view(client: TestClient, headers: dict[str, str], project_id: str) -> dict:
    response = client.get(f"/api/v1/projects/{project_id}/memory", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def extract(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    chapter_id: str,
    *,
    key: str = "memory-extract-1",
    consent: bool = True,
):
    return client.post(
        f"/api/v1/projects/{project_id}/memory/extractions",
        headers={**headers, "Idempotency-Key": key},
        json={"chapterId": chapter_id, "consentSendContext": consent},
    )


def confirm(
    client: TestClient, headers: dict[str, str], project_id: str, item_id: str,
    *, confirmation: str = "确认入典", key: str = "memory-confirm-1",
):
    return client.post(
        f"/api/v1/projects/{project_id}/memory/items/{item_id}/confirm",
        headers={**headers, "Idempotency-Key": key},
        json={"confirmation": confirmation},
    )


def dismiss(
    client: TestClient, headers: dict[str, str], project_id: str, item_id: str,
    *, key: str = "memory-dismiss-1",
):
    return client.post(
        f"/api/v1/projects/{project_id}/memory/items/{item_id}/dismiss",
        headers={**headers, "Idempotency-Key": key},
        json={},
    )


def setup_chapter(client, auth_headers, tmp_path: Path, name: str, body: str = CHAPTER_ONE):
    root = tmp_path / name
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"],
        0, body, 0, 0, "memory-body",
    )
    return root, project, headers, chapter


def test_extraction_preview_consent_gates_and_pending_ledger(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    captured: list = []
    configure_gateway(client, tmp_path, EXTRACTION, captured)
    root, project, headers, chapter = setup_chapter(
        client, auth_headers, tmp_path, "作品-抽取"
    )
    pid = project["projectId"]

    view = memory_view(client, headers, pid)
    assert view["autoExtract"] is False
    assert view["pending"] == []
    assert [(item["chapterId"], item["reason"]) for item in view["pendingChapters"]] == [
        (chapter["id"], "new")
    ]

    preview = client.get(
        f"/api/v1/projects/{pid}/memory/extraction-preview",
        headers=headers, params={"chapterId": chapter["id"]},
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert data["containsManuscript"] is True
    keys = [block["key"] for block in data["blocks"]]
    assert keys == ["task", "manuscript_body"]
    assert "左臂缠着绷带" in json.dumps(data, ensure_ascii=False)
    assert captured == []

    no_consent = extract(client, headers, pid, chapter["id"], consent=False)
    assert no_consent.status_code == 422, no_consent.text
    missing_key = client.post(
        f"/api/v1/projects/{pid}/memory/extractions",
        headers=headers,
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert missing_key.status_code == 400
    no_csrf = client.post(
        f"/api/v1/projects/{pid}/memory/extractions",
        headers={"Authorization": headers["Authorization"], "X-Page-Token": headers["X-Page-Token"],
                 "Idempotency-Key": "no-csrf"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert no_csrf.status_code == 401
    assert captured == []

    response = extract(client, headers, pid, chapter["id"])
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["added"] == 4
    assert result["replaced"] == 0
    assert {item["kind"] for item in result["items"]} == {
        "character_state", "relationship", "foreshadow",
    }
    assert all(item["status"] == "pending" for item in result["items"])
    assert result["model"]
    assert result["totalTokens"] == 180
    assert len(captured) == 1
    # Extraction is read-only toward canon: nothing written to bible/foreshadows.
    bible = client.get(f"/api/v1/projects/{pid}/bible", headers=headers).json()["data"]
    assert bible["entries"] == []
    foreshadows = client.get(f"/api/v1/projects/{pid}/foreshadows", headers=headers).json()["data"]
    assert foreshadows == []
    ledger_path = root / "13-记忆" / "记忆账本.json"
    assert ledger_path.exists()
    assert len(json.loads(ledger_path.read_text("utf-8"))["items"]) == 4

    after = memory_view(client, headers, pid)
    assert len(after["pending"]) == 4
    assert after["pendingChapters"] == []
    assert after["extractedChapterCount"] == 1

    replayed = extract(client, headers, pid, chapter["id"])
    assert replayed.status_code == 200
    assert replayed.json()["data"]["added"] == 4
    assert len(captured) == 1  # idempotent replay never pays for the model twice


def test_confirm_adopts_into_bible_and_foreshadow_and_dismiss_keeps_canon(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    configure_gateway(client, tmp_path, EXTRACTION)
    root, project, headers, chapter = setup_chapter(
        client, auth_headers, tmp_path, "作品-入典"
    )
    pid = project["projectId"]
    extracted = extract(client, headers, pid, chapter["id"]).json()["data"]
    items = extracted["items"]
    by_label = {
        (item["kind"], item["subject"]): item for item in items
    }
    lin = by_label[("character_state", "林岚")]
    su = by_label[("character_state", "苏晚")]
    relation = by_label[("relationship", "林岚")]
    foreshadow = by_label[("foreshadow", "青铜钥匙")]

    wrong = confirm(client, headers, pid, lin["itemId"], confirmation="确认")
    assert wrong.status_code == 422
    missing = confirm(client, headers, pid, "mem-000000000000", key="missing")
    assert missing.status_code == 404

    adopted = confirm(client, headers, pid, lin["itemId"], key="confirm-lin")
    assert adopted.status_code == 200, adopted.text
    data = adopted.json()["data"]
    assert data["item"]["status"] == "confirmed"
    assert data["adoptedId"].startswith("s-")
    assert len(data["bibleSourceHash"]) == 64
    again = confirm(client, headers, pid, lin["itemId"], key="confirm-lin-again")
    assert again.status_code == 422

    bible = client.get(f"/api/v1/projects/{pid}/bible", headers=headers).json()["data"]
    char_entry = next(entry for entry in bible["entries"] if entry["name"] == "林岚")
    assert char_entry["type"] == "character"
    assert char_entry["fields"]["当前状态"] == "左臂受伤，身在雾都"
    assert "林岚" in (root / "02-人物" / "01-人物库.md").read_text("utf-8")

    second_lin = confirm(client, headers, pid, relation["itemId"], key="confirm-rel")
    assert second_lin.status_code == 200, second_lin.text
    rel_data = second_lin.json()["data"]
    bible = client.get(f"/api/v1/projects/{pid}/bible", headers=headers).json()["data"]
    rel_entry = next(entry for entry in bible["entries"] if entry["id"] == rel_data["adoptedId"])
    assert rel_entry["type"] == "relationship"
    assert rel_entry["name"] == "林岚 × 苏晚"
    assert rel_entry["fields"]["关系"] == "托付旧怀表"
    assert set(rel_entry["aliases"]) == {"林岚", "苏晚"}

    planted = confirm(client, headers, pid, foreshadow["itemId"], key="confirm-foreshadow")
    assert planted.status_code == 200, planted.text
    foreshadow_data = planted.json()["data"]
    assert foreshadow_data["foreshadowId"].startswith("f-")
    ledger = client.get(f"/api/v1/projects/{pid}/foreshadows", headers=headers).json()["data"]
    assert len(ledger) == 1
    row = ledger[0]["entry"]
    assert row["id"] == foreshadow_data["foreshadowId"]
    assert row["type"] == "信物"
    assert row["plantedChapterId"] == chapter["id"]
    assert row["plantedExcerpt"] == "「青铜钥匙」"
    assert row["status"] == "未回收"
    assert "青铜钥匙首次被提及" in row["notes"]
    assert ledger[0]["plantedParagraph"] == 2

    rejected = dismiss(client, headers, pid, su["itemId"])
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["status"] == "dismissed"
    assert dismiss(client, headers, pid, su["itemId"], key="dismiss-again").status_code == 422
    bible = client.get(f"/api/v1/projects/{pid}/bible", headers=headers).json()["data"]
    assert all(entry["name"] != "苏晚" for entry in bible["entries"])
    view = memory_view(client, headers, pid)
    assert view["pending"] == []
    assert len(view["confirmed"]) == 3
    assert len(view["dismissed"]) == 1


def test_foreshadow_advance_and_resolve_update_existing_ledger(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    reply = json.dumps({
        "foreshadows": [
            {"action": "plant", "type": "信物", "subject": "青铜钥匙",
             "change": "青铜钥匙出现", "evidence": "青铜钥匙", "targetId": ""},
        ],
    }, ensure_ascii=False)
    configure_gateway(client, tmp_path, reply)
    root, project, headers, chapter = setup_chapter(
        client, auth_headers, tmp_path, "作品-伏笔",
        body="林岚在雨里摸到一把青铜钥匙。",
    )
    pid = project["projectId"]
    first = extract(client, headers, pid, chapter["id"]).json()["data"]
    planted = confirm(client, headers, pid, first["items"][0]["itemId"], key="plant")
    foreshadow_id = planted.json()["data"]["foreshadowId"]
    assert foreshadow_id.startswith("f-")

    chapter_two = client.post(
        f"/api/v1/projects/{pid}/chapters",
        headers={**headers, "Idempotency-Key": "create-chapter-2"},
        json={"title": "暗门", "volume": "卷一"},
    ).json()["data"]
    edit_and_save(
        client, headers, pid, chapter_two["id"], chapter_two["fileHash"],
        0, "林岚用青铜钥匙打开了暗门。\n\n旧怀表在暗门后突然裂开。", 0, 0, "memory-body-2",
    )
    configure_gateway(client, tmp_path, json.dumps({
        "foreshadows": [
            {"action": "advance", "type": "信物", "subject": "青铜钥匙",
             "change": "钥匙打开了暗门", "evidence": "林岚用青铜钥匙打开了暗门",
             "targetId": foreshadow_id},
            {"action": "resolve", "type": "信物", "subject": "青铜钥匙",
             "change": "青铜钥匙的用途揭晓", "evidence": "林岚用青铜钥匙打开了暗门",
             "targetId": foreshadow_id},
        ],
    }, ensure_ascii=False))
    second = extract(client, headers, pid, chapter_two["id"], key="extract-2")
    assert second.status_code == 200, second.text
    items = second.json()["data"]["items"]
    assert [item["action"] for item in items] == ["advance", "resolve"]
    assert all(item["targetId"] == foreshadow_id for item in items)

    advanced = confirm(client, headers, pid, items[0]["itemId"], key="advance")
    assert advanced.status_code == 200, advanced.text
    rows = client.get(f"/api/v1/projects/{pid}/foreshadows", headers=headers).json()["data"]
    assert rows[0]["entry"]["status"] == "未回收"
    assert "[第2章] 钥匙打开了暗门" in rows[0]["entry"]["notes"]

    resolved = confirm(client, headers, pid, items[1]["itemId"], key="resolve")
    assert resolved.status_code == 200, resolved.text
    rows = client.get(f"/api/v1/projects/{pid}/foreshadows", headers=headers).json()["data"]
    assert rows[0]["entry"]["status"] == "已回收"
    assert rows[0]["entry"]["resolvedChapterId"] == chapter_two["id"]


def test_auto_extract_on_save_and_candidate_adoption_is_opt_in(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    captured: list = []
    configure_gateway(client, tmp_path, EXTRACTION, captured)
    root = tmp_path / "作品-自动"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]

    enabled = client.put(
        f"/api/v1/projects/{pid}/memory/settings",
        headers={**headers, "Idempotency-Key": "memory-auto-on"},
        json={"autoExtract": True},
    )
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["data"]["autoExtract"] is True

    chapter = create_chapter(client, headers, pid)
    saved = edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"],
        0, CHAPTER_ONE, 0, 0, "auto-body",
    )
    assert len(captured) == 1  # background extraction ran after the save
    view = memory_view(client, headers, pid)
    assert len(view["pending"]) == 4
    assert view["pendingChapters"] == []

    # Saving the exact same body again must not pay for a second extraction.
    resaved = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/saves",
        headers={**headers, "Idempotency-Key": "auto-body-resave", "If-Match": saved["fileHash"]},
        json={},
    )
    assert resaved.status_code == 200, resaved.text
    assert len(captured) == 1

    # Adopting a candidate writes the chapter directly, so it also triggers.
    candidate = create_candidate(
        client, headers, pid, chapter["id"], "苏晚推门进来，怀里抱着旧怀表。",
        key="auto-candidate",
    )
    assert candidate.status_code == 201, candidate.text
    candidate_id = candidate.json()["data"]["candidate"]["candidateId"]
    adopted = adopt_candidate(
        client, headers, pid, chapter["id"], candidate_id,
        resaved.json()["data"]["fileHash"], mode="append", key="auto-adopt",
    )
    assert adopted.status_code == 200, adopted.text
    assert len(captured) == 2
    view = memory_view(client, headers, pid)
    assert view["pendingChapters"] == []


def test_auto_extract_stays_off_by_default(client: TestClient, auth_headers: dict, tmp_path: Path):
    captured: list = []
    configure_gateway(client, tmp_path, EXTRACTION, captured)
    root, project, headers, chapter = setup_chapter(
        client, auth_headers, tmp_path, "作品-默认关"
    )
    pid = project["projectId"]
    assert captured == []
    view = memory_view(client, headers, pid)
    assert view["autoExtract"] is False
    assert len(view["pendingChapters"]) == 1
    assert view["pending"] == []


def test_recall_uses_confirmed_memory_and_draft_context_includes_it(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    configure_gateway(client, tmp_path, json.dumps({
        "characters": [
            {"name": "林岚", "state": "持有青铜钥匙并独自调查",
             "evidence": "发现青铜钥匙"},
        ],
    }, ensure_ascii=False))
    root = tmp_path / "作品-召回"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    first = create_chapter(client, headers, pid, "create-ch-1")
    edit_and_save(
        client, headers, pid, first["id"], first["fileHash"],
        0, "林岚在雾都的蒸汽管道下发现青铜钥匙，决定独自查下去。", 0, 0, "recall-body-1",
    )
    summary = client.post(
        f"/api/v1/projects/{pid}/chapters/{first['id']}/summary-generations",
        headers={**headers, "Idempotency-Key": "recall-summary"},
        json={"maxSentences": 3, "maxChars": 200},
    )
    assert summary.status_code == 200, summary.text
    second = client.post(
        f"/api/v1/projects/{pid}/chapters",
        headers={**headers, "Idempotency-Key": "create-ch-2"},
        json={"title": "寻找青铜钥匙", "volume": "卷一"},
    ).json()["data"]

    extracted = extract(client, headers, pid, first["id"], key="recall-extract")
    assert extracted.status_code == 200, extracted.text
    item_id = extracted.json()["data"]["items"][0]["itemId"]

    # Pending items are never recalled before the author confirms them.
    pending_recall = client.post(
        f"/api/v1/projects/{pid}/memory/recall",
        headers=headers, json={"query": "青铜钥匙", "limit": 5},
    )
    assert pending_recall.status_code == 200, pending_recall.text
    pending_hits = pending_recall.json()["data"]["hits"]
    assert all(hit["kind"] != "memory" for hit in pending_hits)
    preview_before = client.get(
        f"/api/v1/projects/{pid}/draft/context-preview",
        headers=headers, params={"chapterId": second["id"]},
    ).json()["data"]
    # Summaries may already be recalled, but the unconfirmed memory item is not.
    assert "人物状态·林岚" not in json.dumps(preview_before, ensure_ascii=False)

    assert confirm(client, headers, pid, item_id, key="recall-confirm").status_code == 200

    recall = client.post(
        f"/api/v1/projects/{pid}/memory/recall",
        headers=headers, json={"query": "青铜钥匙", "limit": 5},
    ).json()["data"]
    memory_hits = [hit for hit in recall["hits"] if hit["kind"] == "memory"]
    assert memory_hits, recall
    assert memory_hits[0]["title"] == "人物状态·林岚"
    assert "青铜钥匙" in memory_hits[0]["text"]
    assert memory_hits[0]["score"] > 0
    assert memory_hits[0]["vectorScore"] > 0

    hybrid = client.get(
        f"/api/v1/projects/{pid}/search",
        headers=headers, params={"query": "青铜钥匙", "semantic": "true", "limit": 10},
    )
    assert hybrid.status_code == 200, hybrid.text
    hybrid_rows = hybrid.json()["data"]
    assert any(row["kind"] == "memory" for row in hybrid_rows)
    assert all("vectorScore" in row and "lexicalScore" in row for row in hybrid_rows)
    assert all(row["vectorScore"] >= 0 for row in hybrid_rows)

    preview_after = client.get(
        f"/api/v1/projects/{pid}/draft/context-preview",
        headers=headers, params={"chapterId": second["id"]},
    ).json()["data"]
    recall_blocks = [block for block in preview_after["blocks"] if block["key"] == "memory_recall"]
    assert len(recall_blocks) == 1
    assert "人物状态·林岚" in recall_blocks[0]["text"]
    assert "青铜钥匙" in recall_blocks[0]["text"]


def test_extraction_stream_reports_consent_error_as_sse_frame(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    configure_gateway(client, tmp_path, EXTRACTION)
    root, project, headers, chapter = setup_chapter(
        client, auth_headers, tmp_path, "作品-流式"
    )
    response = client.post(
        f"/api/v1/projects/{project['projectId']}/memory/extractions/stream",
        headers={**headers, "Idempotency-Key": "mem-stream-no-consent"},
        json={"chapterId": chapter["id"], "consentSendContext": False},
    )
    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    assert "event: error" in response.text
    assert "BUSINESS_RULE_FAILED" in response.text
