"""P1-12: one-click conversion from a book-analysis report to project data."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import open_project

REPORT_JSON = json.dumps({
    "summary": "码头悬疑开局，冲突集中。",
    "structure": "三章递进：遇险—试探—旧账。",
    "pacing": "前快后稳，第二章略拖。",
    "characters": [
        {"name": "黄金陆沉", "role": "主角", "arc": "从躲避到主动查账"},
        {"name": "账房老周", "role": "引路人", "arc": "交出旧账线索"},
    ],
    "hooks": ["雨夜遇险", "旧账反转"],
    "style": "短句、冷色、画面感强。",
    "techniques": ["开场即冲突", "用物件埋钩子"],
    "advice": ["第一章压缩环境描写"],
}, ensure_ascii=False)


def configure_analysis_gateway(client: TestClient, tmp_path: Path) -> None:
    store = CredentialStore(tmp_path / "llm-convert.json")
    store.save(
        "sk-test-key",
        ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"),
    )

    def transport(url, headers, body, timeout):
        payload = {
            "choices": [{"message": {"content": REPORT_JSON}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 80},
        }
        return 200, json.dumps(payload)

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=client.app.state.cost_ledger_service,
    )
    client.app.state.book_analysis_service._gateway = gateway


def create_analyzed_reference(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
) -> str:
    configure_analysis_gateway(client, tmp_path)
    imported = client.post(
        "/api/v1/book-analyses",
        headers={**auth_headers, "Idempotency-Key": "ba-import"},
        json={"filename": "雾都.txt", "content": "第一章 雨夜\n雨落在码头上。", "title": "雾都参考"},
    )
    assert imported.status_code == 201, imported.text
    analysis_id = imported.json()["data"]["id"]
    generated = client.post(
        f"/api/v1/book-analyses/{analysis_id}/generate",
        headers={**auth_headers, "Idempotency-Key": "ba-generate"},
        json={"consentSendContext": True, "instruction": ""},
    )
    assert generated.status_code == 200, generated.text
    assert generated.json()["data"]["analysis"]["report"]["summary"]
    return analysis_id


def test_convert_report_creates_settings_characters_and_outline_with_dedup(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    analysis_id = create_analyzed_reference(client, auth_headers, tmp_path)
    project, headers = open_project(client, auth_headers, tmp_path / "转换作品")
    pid = project["projectId"]

    response = client.post(
        f"/api/v1/projects/{pid}/book-analyses/{analysis_id}/convert",
        headers={**headers, "Idempotency-Key": "convert-1"},
        json={"targets": ["settings", "characters", "outline"]},
    )
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["settingsCreated"] == ["拆书设定·雾都参考"]
    assert result["charactersCreated"] == ["黄金陆沉", "账房老周"]
    assert result["outlineCreated"] is True
    assert result["outlineVolumeTitle"] == "拆书参考·雾都参考"
    assert result["outlineChaptersCreated"] == 3
    assert result["skipped"] == []

    bible = client.get(f"/api/v1/projects/{pid}/bible", headers=headers).json()["data"]
    entries = {entry["name"]: entry for entry in bible["entries"]}
    assert entries["拆书设定·雾都参考"]["type"] == "worldview"
    assert "码头悬疑开局" in entries["拆书设定·雾都参考"]["body"]
    assert entries["黄金陆沉"]["type"] == "character"
    assert "主角" in entries["黄金陆沉"]["body"]

    outline = client.get(f"/api/v1/projects/{pid}/outline", headers=headers).json()["data"]
    assert [volume["title"] for volume in outline["volumes"]] == ["拆书参考·雾都参考"]
    assert [chapter["title"] for chapter in outline["volumes"][0]["chapters"]] == [
        "结构布局", "节奏与钩子", "文风与可借鉴技巧",
    ]

    repeat = client.post(
        f"/api/v1/projects/{pid}/book-analyses/{analysis_id}/convert",
        headers={**headers, "Idempotency-Key": "convert-2"},
        json={"targets": ["settings", "characters", "outline"]},
    )
    assert repeat.status_code == 200, repeat.text
    repeated = repeat.json()["data"]
    assert repeated["settingsCreated"] == []
    assert repeated["charactersCreated"] == []
    assert repeated["outlineCreated"] is False
    assert "拆书设定·雾都参考" in " ".join(repeated["skipped"])
    bible_after = client.get(f"/api/v1/projects/{pid}/bible", headers=headers).json()["data"]
    assert len(bible_after["entries"]) == len(bible["entries"])
    outline_after = client.get(f"/api/v1/projects/{pid}/outline", headers=headers).json()["data"]
    assert len(outline_after["volumes"]) == 1


def test_convert_requires_a_generated_report_and_targets(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    configure_analysis_gateway(client, tmp_path)
    imported = client.post(
        "/api/v1/book-analyses",
        headers={**auth_headers, "Idempotency-Key": "ba-no-report"},
        json={"filename": "未拆.txt", "content": "只有正文。"},
    )
    assert imported.status_code == 201, imported.text
    analysis_id = imported.json()["data"]["id"]
    project, headers = open_project(client, auth_headers, tmp_path / "未拆作品")
    pid = project["projectId"]

    missing_report = client.post(
        f"/api/v1/projects/{pid}/book-analyses/{analysis_id}/convert",
        headers={**headers, "Idempotency-Key": "convert-missing"},
        json={"targets": ["settings"]},
    )
    assert missing_report.status_code == 422, missing_report.text
    assert "拆书报告" in missing_report.text

    empty_targets = client.post(
        f"/api/v1/projects/{pid}/book-analyses/{analysis_id}/convert",
        headers={**headers, "Idempotency-Key": "convert-empty"},
        json={"targets": []},
    )
    assert empty_targets.status_code == 400