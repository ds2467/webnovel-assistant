"""P1-10: prompt templates bind to in-project AI tools (draft / continue /
review / deflavor / selection rewrite). Outline AI already inherits the rich
creative brief; these tests cover the simple requests added in this batch."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_rail_actions_api import write_body

REVIEW_JSON = json.dumps({"findings": []}, ensure_ascii=False)


def configure(client: TestClient, tmp_path: Path, texts: list[str], captured: list):
    store = CredentialStore(tmp_path / "llm-template.json")
    store.save(
        "sk-test-key",
        ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"),
    )
    calls = {"n": 0}

    def transport(url, headers, body, timeout):
        captured.append(json.loads(body.decode("utf-8")))
        index = min(calls["n"], len(texts) - 1)
        calls["n"] += 1
        payload = {
            "choices": [{"message": {"content": texts[index]}, "finish_reason": "stop"}],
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
        "deflavor_service", "rewrite_service",
    ):
        getattr(client.app.state, name)._gateway = gateway
    return calls


def _user_text(request_body: dict) -> str:
    return "\n".join(
        str(message.get("content") or "") for message in request_body.get("messages", [])
    )


def test_prompt_template_is_folded_into_each_in_project_ai_tool(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    configure(
        client,
        tmp_path,
        ["草稿正文。", "续写正文。", "去味改写正文。", "改写建议。", REVIEW_JSON],
        captured,
    )
    project, headers = open_project(client, auth_headers, tmp_path / "模板绑定")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-tpl")
    write_body(client, headers, pid, chapter, "雨夜，林岚推门而入。", "tpl")

    calls = [
        (
            "draft/generate", "tpl-draft",
            {
                "chapterId": chapter["id"], "instruction": "保持克制",
                "templateTitle": "草稿模板", "templateContent": "先写动作再写心理",
                "consentSendContext": True,
            },
            ("草稿模板", "先写动作再写心理", "保持克制"),
        ),
        (
            "continue/generate", "tpl-continue",
            {
                "chapterId": chapter["id"], "instruction": "收住情绪",
                "templateTitle": "续写模板", "templateContent": "续写时保留雨声意象",
                "consentSendContext": True,
            },
            ("续写模板", "续写时保留雨声意象", "收住情绪"),
        ),
        (
            "deflavor/generate", "tpl-deflavor",
            {
                "chapterId": chapter["id"], "instruction": "保留对白",
                "templateTitle": "去味模板", "templateContent": "删掉空洞比喻和排比",
                "consentSendContext": True,
            },
            ("去味模板", "删掉空洞比喻和排比", "保留对白"),
        ),
        (
            "rewrite/generate", "tpl-rewrite",
            {
                "chapterId": chapter["id"], "action": "expand",
                "selection": "林岚推门而入。", "instruction": "更紧张",
                "templateTitle": "改写模板", "templateContent": "扩写时补充环境细节",
                "consentSendContext": True,
            },
            ("改写模板", "扩写时补充环境细节", "更紧张"),
        ),
        (
            "review/generate", "tpl-review",
            {
                "chapterId": chapter["id"], "focus": "时间线",
                "templateTitle": "审查模板", "templateContent": "优先检查前后时间一致性",
                "consentSendContext": True,
            },
            ("审查模板", "优先检查前后时间一致性", "时间线"),
        ),
    ]

    for path, key, payload, _needles in calls:
        response = client.post(
            f"/api/v1/projects/{pid}/{path}",
            headers={**headers, "Idempotency-Key": key},
            json=payload,
        )
        assert response.status_code == 200, response.text

    assert len(captured) == len(calls)
    for request_body, (_path, _key, _payload, needles) in zip(captured, calls):
        sent = _user_text(request_body)
        assert "请参考提示词模板《" in sent
        for needle in needles:
            assert needle in sent


def test_rewrite_template_participates_in_idempotency_fingerprint(
    client: TestClient, auth_headers, tmp_path: Path
):
    captured: list = []
    calls = configure(client, tmp_path, ["第一版改写。", "第二版改写。"], captured)
    project, headers = open_project(client, auth_headers, tmp_path / "模板指纹")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-tpl-fp")
    write_body(client, headers, pid, chapter, "雨夜，林岚推门而入。", "tpl-fp")

    base = {
        "chapterId": chapter["id"], "action": "polish",
        "selection": "林岚推门而入。", "instruction": "更紧凑",
        "templateTitle": "润色模板", "templateContent": "删掉重复修饰语",
        "consentSendContext": True,
    }
    first = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers={**headers, "Idempotency-Key": "tpl-rw-1"},
        json=base,
    )
    assert first.status_code == 200, first.text

    retry = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers={**headers, "Idempotency-Key": "tpl-rw-1"},
        json=base,
    )
    assert retry.status_code == 200, retry.text
    assert calls["n"] == 1

    changed = {**base, "templateContent": "保留短句节奏，改成第一人称"}
    conflict = client.post(
        f"/api/v1/projects/{pid}/rewrite/generate",
        headers={**headers, "Idempotency-Key": "tpl-rw-1"},
        json=changed,
    )
    assert conflict.status_code == 409, conflict.text
    assert calls["n"] == 1