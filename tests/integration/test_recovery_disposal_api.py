"""End-to-end coverage for the recovery deadlock escape hatch (P0-1).

A damaged recovery log used to lock a project permanently: the read-only gate
blocked ordinary writes while no disposal endpoint existed. These tests prove
the project is diagnosable, recoverable, and writable again after an explicit,
confirmed quarantine that never touches authoritative chapter bodies.
"""

from pathlib import Path

from fastapi.testclient import TestClient

import json

from app.domain.text import hash_bytes
from app.models import RECOVERY_BASE_HASH_MISMATCH
from tests.integration.test_chapters_api import create_chapter, edit_payload, open_project


def _retamper_log(log_path: Path, mutate) -> None:
    """Rewrite the single log entry with a mutation and a valid checksum.

    Recomputing the checksum isolates the specific mismatch under test (e.g.
    base-file hash) instead of tripping the earlier checksum guard.
    """

    entry = json.loads(log_path.read_text(encoding="utf-8").strip())
    mutate(entry)
    checksum = hash_bytes(json.dumps(
        {key: value for key, value in entry.items() if key != "checksum"},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8"))
    entry["checksum"] = checksum
    log_path.write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")


def _append_pending_edit(client, headers, project_id, chapter):
    return client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter['id']}/edits",
        headers={**headers, "Idempotency-Key": "pending-edit", "If-Match": chapter["fileHash"]},
        json=edit_payload(chapter["fileHash"], "待恢复正文"),
    )


def test_recovery_health_classifies_recoverable_and_invalid(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """Health diagnostics distinguish a usable candidate from a damaged log."""

    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    assert _append_pending_edit(
        client, headers, project["projectId"], chapter
    ).status_code == 201

    valid = client.get(
        f"/api/v1/projects/{project['projectId']}/recovery-health", headers=headers
    )
    assert valid.status_code == 200, valid.text
    assert any(
        item["state"] == "recoverable" and item["chapterId"] == chapter["id"]
        for item in valid.json()["data"]
    )

    # Corrupt the base hash of the only log entry so replay can no longer match disk.
    log_path = tmp_path / "作品" / ".recovery" / f"{chapter['id']}.log"
    _retamper_log(log_path, lambda item: item.update(
        baseFileHash=hash_bytes(b"a different disk version")
    ))

    invalid = client.get(
        f"/api/v1/projects/{project['projectId']}/recovery-health", headers=headers
    )
    assert invalid.status_code == 200, invalid.text
    target = [item for item in invalid.json()["data"] if item["chapterId"] == chapter["id"]]
    assert len(target) == 1
    assert target[0]["state"] == "invalid"
    assert target[0]["code"] == RECOVERY_BASE_HASH_MISMATCH


def test_damaged_candidate_carries_fine_grained_code(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """A 409 from a damaged log exposes a routing code, not just STALE_FILE."""

    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    assert _append_pending_edit(
        client, headers, project["projectId"], chapter
    ).status_code == 201

    log_path = tmp_path / "作品" / ".recovery" / f"{chapter['id']}.log"
    _retamper_log(log_path, lambda item: item.update(
        baseFileHash=hash_bytes(b"changed on disk by another program")
    ))

    response = client.get(
        f"/api/v1/projects/{project['projectId']}"
        f"/chapters/{chapter['id']}/recovery-candidates",
        headers=headers,
    )
    assert response.status_code == 409
    assert response.json()["code"] == RECOVERY_BASE_HASH_MISMATCH


def test_dispose_recovery_unlocks_project_without_touching_body(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    """The disposal flow clears the deadlock and keeps the disk chapter intact."""

    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    original = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}",
        headers=headers,
    ).json()["data"]
    assert _append_pending_edit(
        client, headers, project["projectId"], chapter
    ).status_code == 201

    log_path = tmp_path / "作品" / ".recovery" / f"{chapter['id']}.log"
    _retamper_log(log_path, lambda item: item.update(checksum="tampered"))
    # Rewriting with a tampered checksum yields an invalid (unreplayable) log.
    raw = json.loads(log_path.read_text(encoding="utf-8").strip())
    raw["checksum"] = "tampered"
    log_path.write_text(json.dumps(raw, ensure_ascii=False) + "\n", encoding="utf-8")

    # Reopen: damaged candidate makes the project read-only.
    reopened = client.post(
        f"/api/v1/projects/{project['projectId']}/sessions", headers=auth_headers
    )
    session = reopened.json()["data"]
    assert session["readOnly"] is True
    assert "RECOVERY_INVALID" in session["readOnlyReasons"]
    headers = {**auth_headers, "X-Page-Token": session["pageToken"]}

    blocked = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters",
        headers={**headers, "Idempotency-Key": "blocked"},
        json={"title": "不应创建", "volume": "卷一"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "PROJECT_READ_ONLY"

    # Wrong confirmation must not quarantine anything.
    rejected = client.post(
        f"/api/v1/projects/{project['projectId']}/recovery-disposal",
        headers=headers,
        json={"confirmation": "随便", "chapterId": chapter["id"]},
    )
    assert rejected.status_code == 422
    assert log_path.exists()

    # Explicit confirmation disposes the damaged log and unlocks writes.
    disposed = client.post(
        f"/api/v1/projects/{project['projectId']}/recovery-disposal",
        headers={**headers, "Idempotency-Key": "dispose-1"},
        json={"confirmation": "确认丢弃恢复数据", "chapterId": chapter["id"]},
    )
    assert disposed.status_code == 200, disposed.text
    result = disposed.json()["data"]
    assert result["readOnly"] is False
    assert result["remainingInvalid"] == 0
    assert result["quarantinedFiles"]
    assert not log_path.exists()
    assert any("quarantine" in name for name in result["quarantinedFiles"])

    # Authoritative body is byte-for-byte unchanged.
    after = client.get(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}",
        headers=headers,
    ).json()["data"]
    assert after["body"] == original["body"]
    assert after["fileHash"] == original["fileHash"]

    created = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters",
        headers={**headers, "Idempotency-Key": "after-dispose"},
        json={"title": "解锁后可写", "volume": "卷一"},
    )
    assert created.status_code == 201, created.text
