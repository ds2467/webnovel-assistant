"""H3: the whole paid AI generation flow is idempotent on Idempotency-Key.

The key must guard the model call, ledger entry and candidate creation together:
an exact retry returns the first result without a second charge, and reusing a
key for a different payload is rejected.
"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway
from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_rail_actions_api import write_body


def configure(client: TestClient, tmp_path: Path, texts: list[str]):
    """Install a gateway that returns ``texts`` in order and counts real calls."""

    store = CredentialStore(tmp_path / "llm.json")
    store.save(
        "sk-test-key",
        ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"),
    )
    calls = {"n": 0}

    def transport(url, headers, body, timeout):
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
        "outline_ai_service", "deflavor_service",
    ):
        getattr(client.app.state, name)._gateway = gateway
    return calls


def test_draft_retry_with_same_key_charges_once_and_returns_first_result(
    client: TestClient, auth_headers, tmp_path: Path
):
    calls = configure(client, tmp_path, ["第一次生成的草稿。", "第二次不该被用到的草稿。"])
    project, headers = open_project(client, auth_headers, tmp_path / "作品幂等草稿")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-idem-draft")
    payload = {"chapterId": chapter["id"], "instruction": "冷静克制", "consentSendContext": True}

    first = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "idem-draft-1"},
        json=payload,
    )
    assert first.status_code == 200, first.text
    second = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "idem-draft-1"},
        json=payload,
    )
    assert second.status_code == 200, second.text

    assert calls["n"] == 1  # no second paid model call
    assert second.json()["data"]["text"] == first.json()["data"]["text"] == "第一次生成的草稿。"
    assert second.json()["data"]["candidateId"] == first.json()["data"]["candidateId"]

    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert len(candidates) == 1


def test_same_key_with_different_payload_is_rejected(
    client: TestClient, auth_headers, tmp_path: Path
):
    calls = configure(client, tmp_path, ["草稿。"])
    project, headers = open_project(client, auth_headers, tmp_path / "作品幂等冲突")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-idem-conflict")

    first = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "idem-conflict"},
        json={"chapterId": chapter["id"], "instruction": "冷一点", "consentSendContext": True},
    )
    assert first.status_code == 200, first.text
    conflict = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "idem-conflict"},
        json={"chapterId": chapter["id"], "instruction": "热一点", "consentSendContext": True},
    )
    assert conflict.status_code == 409, conflict.text
    assert calls["n"] == 1
    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert len(candidates) == 1


def test_continue_retry_with_same_key_charges_once(
    client: TestClient, auth_headers, tmp_path: Path
):
    calls = configure(client, tmp_path, ["第一次续写。", "第二次不该被用到的续写。"])
    project, headers = open_project(client, auth_headers, tmp_path / "作品幂等续写")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-idem-continue")
    write_body(client, headers, pid, chapter, "雨夜，林岚停在客栈门口。", "idem-continue")
    payload = {"chapterId": chapter["id"], "maxChars": 600, "consentSendContext": True}

    first = client.post(
        f"/api/v1/projects/{pid}/continue/generate",
        headers={**headers, "Idempotency-Key": "idem-continue"},
        json=payload,
    )
    second = client.post(
        f"/api/v1/projects/{pid}/continue/generate",
        headers={**headers, "Idempotency-Key": "idem-continue"},
        json=payload,
    )
    assert first.status_code == 200 and second.status_code == 200, second.text
    assert calls["n"] == 1
    assert second.json()["data"]["text"] == first.json()["data"]["text"] == "第一次续写。"
    assert second.json()["data"]["candidateId"] == first.json()["data"]["candidateId"]
    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert len(candidates) == 1


def test_deflavor_retry_with_same_key_charges_once(
    client: TestClient, auth_headers, tmp_path: Path
):
    calls = configure(client, tmp_path, ["第一次改写。", "第二次不该被用到的改写。"])
    project, headers = open_project(client, auth_headers, tmp_path / "作品幂等去味")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-idem-deflavor")
    write_body(client, headers, pid, chapter, "他仿佛明白了什么。", "idem-deflavor")
    payload = {"chapterId": chapter["id"], "consentSendContext": True}

    first = client.post(
        f"/api/v1/projects/{pid}/deflavor/generate",
        headers={**headers, "Idempotency-Key": "idem-deflavor"},
        json=payload,
    )
    second = client.post(
        f"/api/v1/projects/{pid}/deflavor/generate",
        headers={**headers, "Idempotency-Key": "idem-deflavor"},
        json=payload,
    )
    assert first.status_code == 200 and second.status_code == 200, second.text
    assert calls["n"] == 1
    assert second.json()["data"]["text"] == first.json()["data"]["text"] == "第一次改写。"
    assert second.json()["data"]["candidateId"] == first.json()["data"]["candidateId"]
    candidates = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers
    ).json()["data"]
    assert len(candidates) == 1
    ledger = client.get(f"/api/v1/projects/{pid}/cost-ledger", headers=headers).json()["data"]
    assert ledger["totals"]["calls"] == 1


def test_retry_after_restart_returns_persisted_result_without_new_charge(
    client: TestClient, auth_headers, tmp_path: Path
):
    from app.bootstrap import create_app
    from tests.conftest import CSRF_TOKEN, STARTUP_TOKEN

    calls = configure(client, tmp_path, ["第一次生成的草稿。", "重启后不该再次调用的草稿。"])
    root = tmp_path / "作品幂等重启"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-idem-restart")
    payload = {"chapterId": chapter["id"], "instruction": "冷静克制", "consentSendContext": True}

    first = client.post(
        f"/api/v1/projects/{pid}/draft/generate",
        headers={**headers, "Idempotency-Key": "idem-restart-1"},
        json=payload,
    )
    assert first.status_code == 200, first.text
    assert calls["n"] == 1
    assert (tmp_path / "app-data" / "library" / "idempotency.json").is_file()

    # Brand-new app instance sharing the app data dir and project root = restart.
    restarted = create_app(
        startup_token=STARTUP_TOKEN,
        csrf_token=CSRF_TOKEN,
        project_registry_path=tmp_path / "restarted-registry.json",
        app_data_dir=tmp_path / "app-data",
    )
    with TestClient(restarted, base_url="http://127.0.0.1") as second:
        reopened, headers2 = open_project(second, auth_headers, root)
        assert reopened["projectId"] == pid
        calls2 = configure(second, tmp_path, ["重启后不该再次调用的草稿。"])

        replay = second.post(
            f"/api/v1/projects/{pid}/draft/generate",
            headers={**headers2, "Idempotency-Key": "idem-restart-1"},
            json=payload,
        )
        assert replay.status_code == 200, replay.text
        assert calls2["n"] == 0  # no paid model call after restart
        assert replay.json() == first.json()

        conflict = second.post(
            f"/api/v1/projects/{pid}/draft/generate",
            headers={**headers2, "Idempotency-Key": "idem-restart-1"},
            json={**payload, "instruction": "热一点"},
        )
        assert conflict.status_code == 409, conflict.text
        assert calls2["n"] == 0

        candidates = second.get(
            f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates", headers=headers2
        ).json()["data"]
        assert len(candidates) == 1