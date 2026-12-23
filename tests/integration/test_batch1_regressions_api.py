"""Batch-1 regression coverage: read-only gate, save resilience, disposal path validation."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.models import NotFoundError
from app.storage.recovery import RecoveryStore
from tests.integration.test_chapters_api import create_chapter, edit_payload, open_project


def _make_read_only_with_pending_recovery(client, auth_headers, tmp_path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    pending = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": "pending-edit", "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], "待恢复正文"),
    )
    assert pending.status_code == 201, pending.text
    reopened = client.post(
        f"/api/v1/projects/{project['projectId']}/sessions", headers=auth_headers
    )
    session = reopened.json()["data"]
    assert session["readOnly"] is True
    assert "RECOVERY_CANDIDATES" in session["readOnlyReasons"]
    return project, {**auth_headers, "X-Page-Token": session["pageToken"]}, chapter


def test_ai_generators_and_index_rebuild_honor_read_only_gate(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Endpoints that write inside the project root must be blocked when read-only."""

    project, headers, chapter = _make_read_only_with_pending_recovery(
        client, auth_headers, tmp_path
    )
    pid = project["projectId"]
    keyed = {**headers, "Idempotency-Key": "ro-call"}
    requests = [
        (
            f"/api/v1/projects/{pid}/rewrite/generate",
            {
                "chapterId": chapter["id"], "action": "expand", "selection": "怀表滴答。",
                "instruction": "", "consentSendContext": True,
            },
        ),
        (
            f"/api/v1/projects/{pid}/book-meta/generate",
            {"kind": "title", "instruction": "悬疑", "consentSendContext": True},
        ),
        (
            f"/api/v1/projects/{pid}/creative/generate",
            {"kind": "opening", "instruction": "危机开篇", "consentSendContext": True},
        ),
        (
            f"/api/v1/projects/{pid}/style-profile/imitations/extract",
            {"label": "冷峻", "text": "短句。冷。", "consentSendContext": True},
        ),
    ]
    for url, payload in requests:
        blocked = client.post(url, headers=keyed, json=payload)
        assert blocked.status_code == 409, (url, blocked.text)
        assert blocked.json()["code"] == "PROJECT_READ_ONLY", (url, blocked.text)

    rebuild = client.post(
        f"/api/v1/projects/{pid}/search/index-rebuilds", headers=keyed
    )
    assert rebuild.status_code == 409, rebuild.text
    assert rebuild.json()["code"] == "PROJECT_READ_ONLY"


def test_save_succeeds_when_recovery_compact_fails(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path, monkeypatch
):
    """A failed post-commit compaction must not turn a saved chapter into an error."""

    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    assert client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": "edit-1", "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], "你好"),
    ).status_code == 201

    from app.use_cases import chapters as chapters_module

    def broken_compact(self, chapter_id, last_applied_seq):
        raise OSError("simulated recovery log problem")

    monkeypatch.setattr(chapters_module.RecoveryStore, "compact", broken_compact)

    saved = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/saves",
        headers={**headers, "Idempotency-Key": "save-1", "If-Match": chapter["fileHash"]},
        json={},
    )
    assert saved.status_code == 200, saved.text
    new_hash = saved.json()["data"]["fileHash"]
    markdown = (tmp_path / "作品" / chapter["relativePath"]).read_text("utf-8")
    assert "你好" in markdown

    # A follow-up save with the returned hash keeps working instead of conflict-copying.
    again = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/saves",
        headers={**headers, "Idempotency-Key": "save-2", "If-Match": new_hash},
        json={},
    )
    assert again.status_code == 200, again.text


def test_recovery_disposal_rejects_traversal_chapter_id(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    url = f"/api/v1/projects/{project['projectId']}/recovery-disposal"
    for bad_id in ("../outside", "c-1/../../escape", "c-1.log", "c-1\\..\\x"):
        response = client.post(
            url, headers=headers,
            json={"confirmation": "确认丢弃恢复数据", "chapterId": bad_id},
        )
        assert response.status_code == 400, (bad_id, response.text)
        assert response.json()["code"] == "VALIDATION_FAILED"
    assert not (tmp_path / "outside.log").exists()

    # Defense in depth at the storage layer even when called without the contract.
    store = RecoveryStore(tmp_path / "作品")
    with pytest.raises(NotFoundError):
        store.quarantine("../outside")