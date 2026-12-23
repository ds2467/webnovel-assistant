"""Batch-2 regression coverage: O(1) chapter lookups and read-time write baselines."""

import json
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from app.storage.candidates import CANDIDATE_PATH, CandidateRepository
from app.storage.emergence import EmergenceRepository
from app.storage.repositories import EMERGENCE_PATH, ChapterRepository
from tests.integration.test_candidates_api import create_candidate
from tests.integration.test_chapters_api import (
    create_chapter,
    edit_payload,
    open_project,
)
from tests.integration.test_emergence_api import (
    default_transport,
    make_gateway,
    prepare_state,
)


def _deny_list(*args, **kwargs):
    raise AssertionError("chapter lookup must not rescan the whole library")


def test_chapter_edit_uses_cached_path_without_rescanning_library(
    client: TestClient, auth_headers, tmp_path: Path, monkeypatch
):
    """Editing a chapter must not rglob+hash every chapter file on disk."""

    root = tmp_path / "缓存索引"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    first = create_chapter(client, headers, pid)
    second = create_chapter(client, headers, pid, idempotency_key="create-chapter-2")

    monkeypatch.setattr(ChapterRepository, "list", _deny_list)

    repo = ChapterRepository()
    assert repo.get(root, first["id"]).metadata.id == first["id"]
    assert repo.get(root, second["id"]).metadata.id == second["id"]

    edit = client.post(
        f"/api/v1/projects/{pid}/chapters/{first['id']}/edits",
        headers={**headers, "Idempotency-Key": "cached-edit", "If-Match": first["fileHash"]},
        json=edit_payload(first["fileHash"], "缓存命中后的编辑"),
    )
    assert edit.status_code == 201, edit.text


def test_chapter_lookup_recovers_after_external_move(
    client: TestClient, auth_headers, tmp_path: Path
):
    """A stale cache entry falls back to a full scan and self-heals."""

    root = tmp_path / "外部移动"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])

    repo = ChapterRepository()
    assert repo.get(root, chapter["id"]).relative_path == chapter["relativePath"]

    original = root / chapter["relativePath"]
    moved = root / "05-正文" / "手动搬迁.md"
    shutil.move(str(original), str(moved))

    refreshed = repo.get(root, chapter["id"])
    assert refreshed.relative_path == "05-正文/手动搬迁.md"
    assert repo.get(root, chapter["id"]).relative_path == "05-正文/手动搬迁.md"


def test_emergence_state_update_rejects_concurrent_file_change(
    client: TestClient, auth_headers, tmp_path: Path, monkeypatch
):
    """A write landing between the read and the commit must not be overwritten."""

    root = tmp_path / "涌现并发保存"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    view = prepare_state(client, headers, pid)
    state_path = root / EMERGENCE_PATH
    original = EmergenceRepository.get_with_hash
    injected = {"done": False}

    def racy_get(self, base_root):
        document, base_hash = original(self, base_root)
        if not injected["done"]:
            injected["done"] = True
            data = json.loads(state_path.read_text("utf-8"))
            data["ledger"][0]["description"] = "外部并发写入"
            state_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        return document, base_hash

    ledger = [dict(view["ledger"][0], description="我的修改")]
    monkeypatch.setattr(EmergenceRepository, "get_with_hash", racy_get)
    response = client.put(
        f"/api/v1/projects/{pid}/emergence/state",
        headers=headers,
        json={
            "expectedRevision": view["revision"],
            "characters": view["characters"],
            "ledger": ledger,
        },
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "STALE_FILE"
    on_disk = json.loads(state_path.read_text("utf-8"))
    assert on_disk["ledger"][0]["description"] == "外部并发写入"


def test_emergence_preview_aborts_when_state_changes_mid_generation(
    client: TestClient, auth_headers, tmp_path: Path
):
    """Staged preview commits must detect an external write during LLM calls."""

    root = tmp_path / "涌现并发预览"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    view = prepare_state(client, headers, pid)
    state_path = root / EMERGENCE_PATH
    base_transport = default_transport([])
    injected = {"done": False}

    def transport(url, request_headers, body, timeout):
        payload = json.loads(body.decode("utf-8"))
        user = payload["messages"][1]["content"]
        if "【角色：" in user and not injected["done"]:
            injected["done"] = True
            data = json.loads(state_path.read_text("utf-8"))
            data["ledger"][0]["description"] = "生成期间的外部改动"
            state_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        return base_transport(url, request_headers, body, timeout)

    make_gateway(client, tmp_path, transport)
    response = client.post(
        f"/api/v1/projects/{pid}/emergence/preview",
        headers={**headers, "Idempotency-Key": "emg-race-preview"},
        json={
            "chapterId": chapter["id"], "hint": "", "consentSendContext": True,
            "expectedRevision": view["revision"],
        },
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "STALE_FILE"
    on_disk = json.loads(state_path.read_text("utf-8"))
    assert on_disk["ledger"][0]["description"] == "生成期间的外部改动"


def test_candidate_dismiss_rejects_concurrent_manifest_change(
    client: TestClient, auth_headers, tmp_path: Path, monkeypatch
):
    root = tmp_path / "候选并发清单"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    created = create_candidate(client, headers, pid, chapter["id"], "候选正文")
    assert created.status_code == 201, created.text
    candidate_id = created.json()["data"]["candidate"]["candidateId"]
    manifest_path = root / CANDIDATE_PATH
    original = CandidateRepository.get_with_hash
    injected = {"done": False}

    def racy_get(self, base_root):
        document, base_hash = original(self, base_root)
        if not injected["done"]:
            injected["done"] = True
            data = json.loads(manifest_path.read_text("utf-8"))
            data["candidates"][candidate_id]["title"] = "外部并发改名"
            manifest_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        return document, base_hash

    monkeypatch.setattr(CandidateRepository, "get_with_hash", racy_get)
    response = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates/{candidate_id}/dismissals",
        headers={**headers, "Idempotency-Key": "dismiss-race"},
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "STALE_FILE"
    on_disk = json.loads(manifest_path.read_text("utf-8"))
    assert on_disk["candidates"][candidate_id]["title"] == "外部并发改名"
    assert on_disk["candidates"][candidate_id]["status"] == "pending"


def test_emergence_candidate_dismiss_rejects_concurrent_state_change(
    client: TestClient, auth_headers, tmp_path: Path, monkeypatch
):
    """Dismissing a linked candidate rolls back both files or neither."""

    root = tmp_path / "涌现候选并发回滚"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    view = prepare_state(client, headers, pid)
    make_gateway(client, tmp_path, default_transport([]))
    generated = client.post(
        f"/api/v1/projects/{pid}/emergence/preview",
        headers={**headers, "Idempotency-Key": "dismiss-race-preview"},
        json={
            "chapterId": chapter["id"], "hint": "", "consentSendContext": True,
            "expectedRevision": view["revision"],
        },
    )
    assert generated.status_code == 200, generated.text
    data = generated.json()["data"]
    adopted = client.post(
        f"/api/v1/projects/{pid}/emergence/adopt",
        headers={**headers, "Idempotency-Key": "dismiss-race-adopt"},
        json={
            "previewId": data["pendingPreview"]["previewId"],
            "expectedRevision": data["revision"], "confirmation": "采纳本章",
        },
    )
    assert adopted.status_code == 200, adopted.text
    candidate_id = adopted.json()["data"]["candidate"]["candidateId"]

    state_path = root / EMERGENCE_PATH
    manifest_path = root / CANDIDATE_PATH
    original = EmergenceRepository.get_with_hash
    injected = {"done": False}

    def racy_get(self, base_root):
        document, base_hash = original(self, base_root)
        if not injected["done"]:
            injected["done"] = True
            state = json.loads(state_path.read_text("utf-8"))
            state["ledger"][0]["description"] = "采纳后的外部改动"
            state_path.write_text(
                json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        return document, base_hash

    monkeypatch.setattr(EmergenceRepository, "get_with_hash", racy_get)
    response = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates/{candidate_id}/dismissals",
        headers={**headers, "Idempotency-Key": "dismiss-race-linked"},
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "STALE_FILE"
    state_on_disk = json.loads(state_path.read_text("utf-8"))
    assert state_on_disk["ledger"][0]["description"] == "采纳后的外部改动"
    manifest_on_disk = json.loads(manifest_path.read_text("utf-8"))
    assert manifest_on_disk["candidates"][candidate_id]["status"] == "pending"