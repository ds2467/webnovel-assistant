"""P0-3 API: project metadata PATCH + book title/synopsis generation."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import open_project
from tests.integration.test_shelf_api import make_project


def configure(client: TestClient, tmp_path: Path, text: str, finish_reason: str = "stop", captured: list | None = None):
    store = CredentialStore(tmp_path / "llm.json")
    store.save("sk-test-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))

    def transport(url, headers, body, timeout):
        if captured is not None:
            captured.append(json.loads(body.decode("utf-8")))
        payload = {
            "choices": [{"message": {"content": text}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 180, "completion_tokens": 80},
        }
        return 200, json.dumps(payload)

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.book_meta_service._gateway = gateway


def test_metadata_patch_updates_overview_and_persists_project_json(
    client: TestClient, auth_headers, tmp_path: Path
):
    root = tmp_path / "旧梦"
    pid = make_project(client, auth_headers, root, "旧梦")

    patched = client.patch(
        f"/api/v1/projects/{pid}", headers=auth_headers,
        json={
            "name": " 雾都余烬 ",
            "description": "  一个修表匠在雾都找回旧梦。 ",
            "tags": ["系统流", " 悬疑 ", "系统流", ""],
            "targetWords": 800000,
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["data"]["name"] == "雾都余烬"

    overview = client.get(f"/api/v1/projects/{pid}/overview", headers=auth_headers).json()["data"]
    assert overview["name"] == "雾都余烬"
    assert overview["description"] == "一个修表匠在雾都找回旧梦。"
    assert overview["tags"] == ["系统流", "悬疑"]
    assert overview["targetWords"] == 800000

    content = (root / "project.json").read_text("utf-8")
    assert "雾都余烬" in content and "一个修表匠在雾都找回旧梦。" in content

    # Partial update leaves other fields alone and can clear optional ones.
    partial = client.patch(
        f"/api/v1/projects/{pid}", headers=auth_headers,
        json={"description": "", "targetWords": None},
    )
    assert partial.status_code == 200, partial.text
    overview = client.get(f"/api/v1/projects/{pid}/overview", headers=auth_headers).json()["data"]
    assert overview["name"] == "雾都余烬"
    assert overview["description"] == ""
    assert overview["tags"] == ["系统流", "悬疑"]
    assert overview["targetWords"] is None

    blank = client.patch(f"/api/v1/projects/{pid}", headers=auth_headers, json={"name": "   "})
    assert blank.status_code == 422, blank.text
    long_tag = client.patch(
        f"/api/v1/projects/{pid}", headers=auth_headers, json={"tags": ["字" * 21]},
    )
    assert long_tag.status_code == 422, long_tag.text
    too_many = client.patch(
        f"/api/v1/projects/{pid}", headers=auth_headers,
        json={"tags": [f"标签{i}" for i in range(13)]},
    )
    assert too_many.status_code in (400, 422), too_many.text


def test_book_meta_preview_and_generate_title_suggestions(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure(
        client, tmp_path,
        text='```json\n{"items":[{"text":"雾都修表人","note":"题材清晰"},{"text":"听见机械的心跳","note":"悬念"}]}\n```',
        captured=captured,
    )
    project, headers = open_project(client, auth_headers, tmp_path / "作品书名")
    pid = project["projectId"]

    preview = client.get(
        f"/api/v1/projects/{pid}/book-meta/context-preview", headers=headers
    )
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()["data"]
    assert preview_data["containsManuscript"] is False
    assert preview_data["blocks"][0]["key"] == "task"

    refused = client.post(
        f"/api/v1/projects/{pid}/book-meta/generate",
        headers={**headers, "Idempotency-Key": "bm-no-consent"},
        json={"kind": "title", "instruction": "", "consentSendContext": False},
    )
    assert refused.status_code == 422, refused.text

    no_key = client.post(
        f"/api/v1/projects/{pid}/book-meta/generate", headers=headers,
        json={"kind": "title", "consentSendContext": True},
    )
    assert no_key.status_code == 400, no_key.text

    # No outline, no settings, no instruction → clear 422 instead of paying for empty context.
    empty = client.post(
        f"/api/v1/projects/{pid}/book-meta/generate",
        headers={**headers, "Idempotency-Key": "bm-empty"},
        json={"kind": "title", "instruction": "", "consentSendContext": True},
    )
    assert empty.status_code == 422, empty.text

    resp = client.post(
        f"/api/v1/projects/{pid}/book-meta/generate",
        headers={**headers, "Idempotency-Key": "bm-title"},
        json={"kind": "title", "instruction": "番茄男频，突出悬疑", "count": 6, "consentSendContext": True},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["kind"] == "title"
    assert [item["text"] for item in data["items"]] == ["雾都修表人", "听见机械的心跳"]
    assert data["contextPreview"]["containsManuscript"] is False
    assert "采用" in data["note"]
    assert len(captured) == 1
    assert "番茄男频" in captured[0]["messages"][1]["content"]

    replay = client.post(
        f"/api/v1/projects/{pid}/book-meta/generate",
        headers={**headers, "Idempotency-Key": "bm-title"},
        json={"kind": "title", "instruction": "番茄男频，突出悬疑", "count": 6, "consentSendContext": True},
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["items"] == data["items"]
    assert len(captured) == 1

    # Adopting a title is an explicit metadata PATCH, not part of generation.
    adopted = client.patch(
        f"/api/v1/projects/{pid}", headers=auth_headers, json={"name": "雾都修表人"},
    )
    assert adopted.status_code == 200, adopted.text
    listed = client.get("/api/v1/projects", headers=auth_headers).json()["data"]
    assert listed[0]["name"] == "雾都修表人"


def test_book_meta_generate_synopsis_rejects_truncated_and_bad_json(
    client: TestClient, auth_headers, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品简介")
    pid = project["projectId"]

    configure(client, tmp_path, text="雾都修表人", finish_reason="length")
    trunc = client.post(
        f"/api/v1/projects/{pid}/book-meta/generate",
        headers={**headers, "Idempotency-Key": "bm-trunc"},
        json={"kind": "synopsis", "instruction": "重生复仇", "consentSendContext": True},
    )
    assert trunc.status_code == 502, trunc.text
    assert trunc.json()["code"] == "E_LLM_TRUNCATED"

    configure(client, tmp_path, text="一" * 80, finish_reason="stop")
    bad = client.post(
        f"/api/v1/projects/{pid}/book-meta/generate",
        headers={**headers, "Idempotency-Key": "bm-bad"},
        json={"kind": "title", "instruction": "重生复仇", "consentSendContext": True},
    )
    assert bad.status_code == 502, bad.text
    assert bad.json()["code"] == "E_LLM_BAD_RESPONSE"