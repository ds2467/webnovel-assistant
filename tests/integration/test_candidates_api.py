import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.storage.candidates import CANDIDATE_PATH
from app.storage.journal import JournalStore

from tests.integration.test_chapters_api import (
    create_chapter,
    edit_payload,
    open_project,
)


def edit_and_save(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    chapter_id: str,
    file_hash: str,
    revision: int,
    text: str,
    start: int,
    end: int,
    key_prefix: str,
):
    edit = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/edits",
        headers={**headers, "Idempotency-Key": f"{key_prefix}-edit", "If-Match": file_hash},
        json=edit_payload(file_hash, text, revision, start, end),
    )
    assert edit.status_code == 201, edit.text
    saved = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/saves",
        headers={**headers, "Idempotency-Key": f"{key_prefix}-save", "If-Match": file_hash},
        json={},
    )
    assert saved.status_code == 200, saved.text
    return saved.json()["data"]


def create_candidate(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    chapter_id: str,
    text: str,
    *,
    title: str = "候选稿",
    source: str = "manual",
    key: str = "cand-1",
):
    return client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/candidates",
        headers={**headers, "Idempotency-Key": key},
        json={"title": title, "source": source, "text": text},
    )


def adopt_candidate(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    chapter_id: str,
    candidate_id: str,
    file_hash: str,
    *,
    mode: str = "replace",
    confirmation: str = "确认采纳",
    key: str = "adopt-1",
):
    return client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/candidates/{candidate_id}/adoptions",
        headers={**headers, "Idempotency-Key": key, "If-Match": file_hash},
        json={"mode": mode, "confirmation": confirmation},
    )


def list_candidates(client: TestClient, headers: dict[str, str], project_id: str, chapter_id: str):
    response = client.get(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/candidates",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def get_chapter(client: TestClient, headers: dict[str, str], project_id: str, chapter_id: str):
    response = client.get(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_candidate_lifecycle_create_adopt_rollback(client, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    first = edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"], 0, "旧正文", 0, 0, "base"
    )

    created = create_candidate(client, headers, pid, chapter["id"], "新正文候选", title="重写")
    assert created.status_code == 201, created.text
    candidate = created.json()["data"]["candidate"]
    assert candidate["status"] == "pending"
    assert candidate["baseFileHash"] == first["fileHash"]
    assert created.json()["data"]["stale"] is False
    # A candidate never touches the manuscript by itself.
    assert get_chapter(client, headers, pid, chapter["id"])["body"] == "旧正文"

    listed = list_candidates(client, headers, pid, chapter["id"])
    assert [item["candidate"]["candidateId"] for item in listed] == [candidate["candidateId"]]

    adopted = adopt_candidate(
        client, headers, pid, chapter["id"], candidate["candidateId"], first["fileHash"]
    )
    assert adopted.status_code == 200, adopted.text
    payload = adopted.json()["data"]
    assert payload["candidate"]["status"] == "adopted"
    assert payload["candidate"]["adoption"]["mode"] == "replace"
    assert payload["snapshotId"] == payload["candidate"]["adoption"]["snapshotId"]
    assert payload["fileHash"] != first["fileHash"]

    current = get_chapter(client, headers, pid, chapter["id"])
    assert current["body"] == "新正文候选"
    assert current["fileHash"] == payload["fileHash"]
    assert current["metadata"]["wordCount"] == 5

    snapshots = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/snapshots", headers=headers
    ).json()["data"]
    assert any(
        item["snapshotId"] == payload["snapshotId"]
        and item["reason"] == "采纳候选前：重写"
        and item["fileHash"] == first["fileHash"]
        for item in snapshots
    )
    provenance = json.loads(
        (tmp_path / "作品" / "12-索引" / "ai-provenance.json").read_text("utf-8")
    )["chapters"][chapter["id"]]
    assert provenance["spans"][0]["origin"] == "human"
    assert provenance["spans"][0]["candidateId"] == candidate["candidateId"]
    assert provenance["spans"][0]["adoptedTextHash"]

    rolled_back = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates/{candidate['candidateId']}/rollbacks",
        headers={**headers, "Idempotency-Key": "rollback-1", "If-Match": payload["fileHash"]},
        json={"confirmation": "确认回滚"},
    )
    assert rolled_back.status_code == 200, rolled_back.text
    assert rolled_back.json()["data"]["candidate"]["status"] == "rolled_back"
    restored = get_chapter(client, headers, pid, chapter["id"])
    assert restored["body"] == "旧正文"
    assert restored["fileHash"] == rolled_back.json()["data"]["fileHash"]
    assert list_candidates(client, headers, pid, chapter["id"])[0]["candidate"]["status"] == "rolled_back"


def test_candidate_rollback_manifest_failure_preserves_adopted_state(
    client, auth_headers, tmp_path: Path, monkeypatch
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    base = edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"], 0, "旧正文", 0, 0, "base"
    )
    candidate = create_candidate(
        client, headers, pid, chapter["id"], "新正文候选"
    ).json()["data"]["candidate"]
    adopted = adopt_candidate(
        client, headers, pid, chapter["id"], candidate["candidateId"], base["fileHash"]
    ).json()["data"]
    original_execute = JournalStore.execute

    def fail_manifest_write(self, operations):
        if any(operation.path == CANDIDATE_PATH for operation in operations):
            raise OSError("simulated candidate manifest failure")
        return original_execute(self, operations)

    monkeypatch.setattr(JournalStore, "execute", fail_manifest_write)
    with pytest.raises(OSError, match="candidate manifest failure"):
        client.post(
            f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates/{candidate['candidateId']}/rollbacks",
            headers={**headers, "Idempotency-Key": "rollback-failure", "If-Match": adopted["fileHash"]},
            json={"confirmation": "确认回滚"},
        )

    assert get_chapter(client, headers, pid, chapter["id"])["body"] == "新正文候选"
    assert list_candidates(client, headers, pid, chapter["id"])[0]["candidate"]["status"] == "adopted"


def test_candidate_append_mode_keeps_existing_text_and_spans(client, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    base = edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"], 0, "甲", 0, 0, "base"
    )
    candidate = create_candidate(
        client, headers, pid, chapter["id"], "乙丙", title="续写", source="ai", key="cand-ai"
    ).json()["data"]["candidate"]

    adopted = adopt_candidate(
        client, headers, pid, chapter["id"], candidate["candidateId"], base["fileHash"],
        mode="append", key="adopt-append",
    )
    assert adopted.status_code == 200, adopted.text

    current = get_chapter(client, headers, pid, chapter["id"])
    assert current["body"] == "甲\n\n乙丙"
    spans = json.loads(
        (tmp_path / "作品" / "12-索引" / "ai-provenance.json").read_text("utf-8")
    )["chapters"][chapter["id"]]["spans"]
    assert [span["origin"] for span in spans] == ["human", "ai"]
    assert spans[1]["candidateId"] == candidate["candidateId"]
    assert spans[1]["startOffset"] == 1
    assert spans[1]["endOffset"] == len("甲\n\n乙丙")


def test_candidate_goes_stale_when_chapter_changes(client, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    first = edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"], 0, "旧正文", 0, 0, "base"
    )
    candidate = create_candidate(
        client, headers, pid, chapter["id"], "候选正文"
    ).json()["data"]["candidate"]

    # The author keeps typing: the candidate now refers to an older version.
    second = edit_and_save(
        client, headers, pid, chapter["id"], first["fileHash"], 1, "又改了一句", 3, 3, "later"
    )
    listed = list_candidates(client, headers, pid, chapter["id"])
    assert listed[0]["stale"] is True

    rejected = adopt_candidate(
        client, headers, pid, chapter["id"], candidate["candidateId"], second["fileHash"]
    )
    assert rejected.status_code == 409, rejected.text
    assert get_chapter(client, headers, pid, chapter["id"])["body"] == "旧正文又改了一句"
    assert list_candidates(client, headers, pid, chapter["id"])[0]["candidate"]["status"] == "pending"


def test_candidate_adopt_and_rollback_guards(client, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    base = edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"], 0, "正文", 0, 0, "base"
    )
    other = create_chapter(client, headers, pid, "create-chapter-2")
    candidate = create_candidate(
        client, headers, pid, chapter["id"], "候选正文"
    ).json()["data"]["candidate"]

    wrong_phrase = adopt_candidate(
        client, headers, pid, chapter["id"], candidate["candidateId"], base["fileHash"],
        confirmation="随便",
    )
    assert wrong_phrase.status_code == 422
    wrong_hash = adopt_candidate(
        client, headers, pid, chapter["id"], candidate["candidateId"], "f" * 64
    )
    assert wrong_hash.status_code == 409
    other_chapter = adopt_candidate(
        client, headers, pid, other["id"], candidate["candidateId"], other["fileHash"]
    )
    assert other_chapter.status_code == 404
    # Rollback is only meaningful after adoption.
    not_adopted = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates/{candidate['candidateId']}/rollbacks",
        headers={**headers, "Idempotency-Key": "rollback-too-early", "If-Match": base["fileHash"]},
        json={"confirmation": "确认回滚"},
    )
    assert not_adopted.status_code == 422
    assert get_chapter(client, headers, pid, chapter["id"])["body"] == "正文"

    adopted = adopt_candidate(
        client, headers, pid, chapter["id"], candidate["candidateId"], base["fileHash"]
    )
    assert adopted.status_code == 200, adopted.text
    # Adopting the same candidate twice is refused; an exact retry returns the first result.
    again = adopt_candidate(
        client, headers, pid, chapter["id"], candidate["candidateId"],
        adopted.json()["data"]["fileHash"], key="adopt-2",
    )
    assert again.status_code == 422
    retry = adopt_candidate(
        client, headers, pid, chapter["id"], candidate["candidateId"], base["fileHash"]
    )
    assert retry.status_code == 200
    assert retry.json()["data"]["snapshotId"] == adopted.json()["data"]["snapshotId"]

    # After adoption the author can keep editing and saving through the normal path.
    adopted_hash = adopted.json()["data"]["fileHash"]
    continued = edit_and_save(
        client, headers, pid, chapter["id"], adopted_hash, base["lastAppliedSeq"],
        "，续一句", 4, 4, "after-adopt",
    )
    assert get_chapter(client, headers, pid, chapter["id"])["body"] == "候选正文，续一句"
    # Rollback must not silently drop those later edits.
    late = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates/{candidate['candidateId']}/rollbacks",
        headers={**headers, "Idempotency-Key": "rollback-late", "If-Match": continued["fileHash"]},
        json={"confirmation": "确认回滚"},
    )
    assert late.status_code == 409
    assert get_chapter(client, headers, pid, chapter["id"])["body"] == "候选正文，续一句"


def test_candidate_dismiss_is_non_destructive(client, auth_headers, tmp_path: Path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    base = edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"], 0, "正文", 0, 0, "base"
    )
    candidate = create_candidate(
        client, headers, pid, chapter["id"], "不要的候选"
    ).json()["data"]["candidate"]

    dismissed = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/candidates/{candidate['candidateId']}/dismissals",
        headers={**headers, "Idempotency-Key": "dismiss-1"},
    )
    assert dismissed.status_code == 200, dismissed.text
    assert dismissed.json()["data"]["candidate"]["status"] == "dismissed"
    assert get_chapter(client, headers, pid, chapter["id"])["body"] == "正文"

    adopt_dismissed = adopt_candidate(
        client, headers, pid, chapter["id"], candidate["candidateId"], base["fileHash"]
    )
    assert adopt_dismissed.status_code == 422
    assert get_chapter(client, headers, pid, chapter["id"])["body"] == "正文"
