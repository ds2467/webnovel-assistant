"""P1-4: AI 拆书 app-level import, preview, generation, and deletion."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from app.models import ConflictError


def configure_gateway(
    client: TestClient,
    tmp_path: Path,
    *,
    text: str,
    finish_reason: str = "stop",
    captured: list | None = None,
):
    store = CredentialStore(tmp_path / "llm-analysis.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))

    def transport(url, headers, body, timeout):
        if captured is not None:
            captured.append(json.loads(body.decode("utf-8")))
        payload = {
            "choices": [{"message": {"content": text}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 400, "completion_tokens": 180},
        }
        return 200, json.dumps(payload)

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.book_analysis_service._gateway = gateway


def test_book_analysis_import_is_not_a_shelf_project(
    client: TestClient, auth_headers, tmp_path: Path
):
    invalid = client.post(
        "/api/v1/book-analyses", headers={**auth_headers, "Idempotency-Key": "ba-bad-ext"},
        json={"filename": "参考.pdf", "content": "正文"},
    )
    assert invalid.status_code == 422, invalid.text

    empty = client.post(
        "/api/v1/book-analyses", headers={**auth_headers, "Idempotency-Key": "ba-empty"},
        json={"filename": "参考.txt", "content": "   \n  "},
    )
    assert empty.status_code == 422, empty.text

    content = "第一章 雨夜\n雨落在码头上。\n\n第二章 码头\n他推开仓门。\n\n第三章 旧账\n账本摊开在灯下。"
    imported = client.post(
        "/api/v1/book-analyses", headers={**auth_headers, "Idempotency-Key": "ba-import"},
        json={"filename": "雾都.txt", "content": content, "title": " 雾都参考 "},
    )
    assert imported.status_code == 201, imported.text
    data = imported.json()["data"]
    assert data["id"].startswith("ba-")
    assert data["title"] == "雾都参考"
    assert data["filename"] == "雾都.txt"
    assert data["chapterCount"] == 3
    assert data["chapterTitles"] == ["第一章 雨夜", "第二章 码头", "第三章 旧账"]
    assert data["report"] is None
    assert data["textHash"]

    # Importing a reference never registers it on the project shelf.
    projects = client.get("/api/v1/projects", headers=auth_headers).json()["data"]
    assert projects == []

    replay = client.post(
        "/api/v1/book-analyses", headers={**auth_headers, "Idempotency-Key": "ba-import"},
        json={"filename": "雾都.txt", "content": content, "title": " 雾都参考 "},
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["data"]["id"] == data["id"]

    listed = client.get("/api/v1/book-analyses", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["data"]] == [data["id"]]

    detail = client.get(f"/api/v1/book-analyses/{data['id']}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["excerpt"].startswith("第一章 雨夜")


def test_book_analysis_index_failure_preserves_reference_text(
    client: TestClient, auth_headers, tmp_path: Path, monkeypatch
):
    content = "第一章 雨夜\n雨落在码头上。"
    imported = client.post(
        "/api/v1/book-analyses",
        headers={**auth_headers, "Idempotency-Key": "ba-index-failure"},
        json={"filename": "参考.txt", "content": content},
    )
    analysis_id = imported.json()["data"]["id"]
    store = client.app.state.book_analysis_service._store
    text_path = store.text_path(analysis_id)

    def fail_index_write(document):
        raise ConflictError("simulated index failure")

    monkeypatch.setattr(store, "_write_index", fail_index_write)
    deleted = client.request(
        "DELETE",
        f"/api/v1/book-analyses/{analysis_id}",
        headers=auth_headers,
        json={"confirmation": "确认删除"},
    )

    assert deleted.status_code == 409, deleted.text
    assert text_path.read_text("utf-8") == content
    assert store.get(analysis_id).id == analysis_id


def test_book_analysis_preview_generate_idempotency_and_delete(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    report = {
        "summary": "码头悬疑开局，冲突集中。",
        "structure": "三章递进：遇险—试探—抛出旧账。",
        "pacing": "前快后稳，第二章略拖。",
        "characters": [{"name": "他", "role": "主角", "arc": "从躲避到主动查账"}],
        "hooks": ["雨夜遇险", "旧账反转"],
        "style": "短句、冷色、画面感强。",
        "techniques": ["开场即冲突", "用物件埋钩子"],
        "advice": ["第一章压缩环境描写", "第三章提前亮出账本秘密"],
    }
    configure_gateway(
        client, tmp_path,
        text="```json\n" + json.dumps(report, ensure_ascii=False) + "\n```",
        captured=captured,
    )

    body = (
        "第一章 雨夜\n雨落在码头上，他把帽檐压低。" + "雨" * 2500
        + "\n第二章 码头\n他推开仓门。" + "风" * 2600
        + "\n第三章 旧账\n账本摊开在灯下，最后一页写着他的名字。"
    )
    imported = client.post(
        "/api/v1/book-analyses", headers={**auth_headers, "Idempotency-Key": "ba-import-2"},
        json={"filename": "参考.txt", "content": body},
    )
    assert imported.status_code == 201, imported.text
    analysis_id = imported.json()["data"]["id"]

    preview = client.get(
        f"/api/v1/book-analyses/{analysis_id}/context-preview",
        params={"instruction": "重点看钩子"},
        headers=auth_headers,
    )
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()["data"]
    assert preview_data["containsManuscript"] is True
    keys = [block["key"] for block in preview_data["blocks"]]
    assert keys[:2] == ["task", "catalog"]
    assert "opening" in keys and "ending" in keys
    assert "重点看钩子" in preview_data["blocks"][0]["text"]

    refused = client.post(
        f"/api/v1/book-analyses/{analysis_id}/generate",
        headers={**auth_headers, "Idempotency-Key": "ba-no-consent"},
        json={"consentSendContext": False, "instruction": ""},
    )
    assert refused.status_code == 422, refused.text

    generated = client.post(
        f"/api/v1/book-analyses/{analysis_id}/generate",
        headers={**auth_headers, "Idempotency-Key": "ba-run-1"},
        json={"consentSendContext": True, "instruction": "重点看钩子"},
    )
    assert generated.status_code == 200, generated.text
    data = generated.json()["data"]
    assert data["analysis"]["report"]["summary"] == "码头悬疑开局，冲突集中。"
    assert data["analysis"]["report"]["characters"][0]["name"] == "他"
    assert data["analysis"]["report"]["hooks"] == ["雨夜遇险", "旧账反转"]
    assert data["model"] == "deepseek-chat"
    assert data["totalTokens"] == 580
    assert data["contextPreview"]["containsManuscript"] is True
    assert "不会写入任何作品" in data["note"]
    assert len(captured) == 1
    sent = captured[0]["messages"][1]["content"]
    assert "重点看钩子" in sent
    assert "雨落在码头上" in sent

    replay = client.post(
        f"/api/v1/book-analyses/{analysis_id}/generate",
        headers={**auth_headers, "Idempotency-Key": "ba-run-1"},
        json={"consentSendContext": True, "instruction": "重点看钩子"},
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["analysis"]["report"]["summary"] == "码头悬疑开局，冲突集中。"
    assert len(captured) == 1

    listed = client.get("/api/v1/book-analyses", headers=auth_headers).json()["data"]
    assert listed[0]["report"]["pacing"].startswith("前快后稳")

    wrong = client.request(
        "DELETE", f"/api/v1/book-analyses/{analysis_id}", headers=auth_headers,
        json={"confirmation": "删除"},
    )
    assert wrong.status_code == 422, wrong.text
    deleted = client.request(
        "DELETE", f"/api/v1/book-analyses/{analysis_id}", headers=auth_headers,
        json={"confirmation": "确认删除"},
    )
    assert deleted.status_code == 204, deleted.text
    assert client.get("/api/v1/book-analyses", headers=auth_headers).json()["data"] == []
    missing = client.get(f"/api/v1/book-analyses/{analysis_id}", headers=auth_headers)
    assert missing.status_code == 404


def test_book_analysis_rejects_truncated_and_unparseable_output(
    client: TestClient, auth_headers, tmp_path: Path
):
    imported = client.post(
        "/api/v1/book-analyses", headers={**auth_headers, "Idempotency-Key": "ba-err-import"},
        json={"filename": "短篇.txt", "content": "一个没有章节标题的短篇故事。" * 20},
    )
    analysis_id = imported.json()["data"]["id"]

    configure_gateway(client, tmp_path, text="只有半截", finish_reason="length")
    trunc = client.post(
        f"/api/v1/book-analyses/{analysis_id}/generate",
        headers={**auth_headers, "Idempotency-Key": "ba-trunc"},
        json={"consentSendContext": True},
    )
    assert trunc.status_code == 502, trunc.text
    assert trunc.json()["code"] == "E_LLM_TRUNCATED"

    configure_gateway(client, tmp_path, text="完全不是 JSON")
    bad = client.post(
        f"/api/v1/book-analyses/{analysis_id}/generate",
        headers={**auth_headers, "Idempotency-Key": "ba-bad"},
        json={"consentSendContext": True},
    )
    assert bad.status_code == 502, bad.text
    assert bad.json()["code"] == "E_LLM_BAD_RESPONSE"

    detail = client.get(f"/api/v1/book-analyses/{analysis_id}", headers=auth_headers).json()["data"]
    assert detail["report"] is None