"""Integration tests for the setting cold-start API (1.2 T1-4)."""

import json
from pathlib import Path

from app.domain.bible import parse_bible
from app.storage.cold_start import COLD_START_IGNORED_PATH
from app.storage.repositories import BIBLE_PATH
from tests.conftest import create_project


def open_project(client, headers, root: Path):
    project = create_project(client, headers, root)
    session = client.post(
        f"/api/v1/projects/{project['projectId']}/sessions", headers=headers
    ).json()["data"]
    return project, {**headers, "X-Page-Token": session["pageToken"]}


def add_chapter(client, headers, project_id, title, body, seq=1):
    created = client.post(
        f"/api/v1/projects/{project_id}/chapters",
        headers={**headers, "Idempotency-Key": f"ch-{seq}"},
        json={"title": title, "volume": "卷一"},
    ).json()["data"]
    chapter_id = created["id"]
    file_hash = created["fileHash"]
    edit = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/edits",
        headers={**headers, "Idempotency-Key": f"edit-{seq}", "If-Match": file_hash},
        json={
            "baseFileHash": file_hash,
            "editorRevision": 0,
            "textOps": [{"start": 0, "end": 0, "text": body}],
            "provenanceOps": [
                {"origin": "human", "start": 0, "end": 0, "newEnd": len(body)}
            ],
        },
    )
    assert edit.status_code == 201, edit.text
    saved = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/saves",
        headers={**headers, "Idempotency-Key": f"save-{seq}", "If-Match": file_hash},
        json={},
    )
    assert saved.status_code == 200, saved.text
    return chapter_id


PROSE = (
    "林澈走出青云宗。林澈说道：此地乃苍云城。\n"
    "林澈修炼青云诀。青云宗的弟子说林澈厉害。\n"
    "苍云城很大，林澈来自苍云城。林澈又修炼青云诀。\n"
)


def test_扫描正文产出候选且不写圣经(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    add_chapter(client, headers, project["projectId"], "第一章", PROSE)

    assert not (root / BIBLE_PATH).exists()
    response = client.get(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start", headers=headers
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["chaptersScanned"] == 1
    names = {item["name"]: item for item in data["candidates"]}
    assert "林澈" in names and names["林澈"]["type"] == "character"
    assert "青云宗" in names
    assert "苍云城" in names
    assert names["林澈"]["samples"]
    # Scan is read-only: bible still absent.
    assert not (root / BIBLE_PATH).exists()


def test_采纳候选写进圣经并派生物同步(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    add_chapter(client, headers, project["projectId"], "第一章", PROSE)

    scan = client.get(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start", headers=headers
    ).json()["data"]
    picks = [
        {"key": item["key"], "name": item["name"], "type": item["type"]}
        for item in scan["candidates"]
    ]
    response = client.post(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start",
        headers={**headers, "Idempotency-Key": "adopt-1"},
        json={"adopt": picks},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert set(data["adopted"]) == {item["name"] for item in picks}
    assert data["skipped"] == []

    # Bible file exists, contains the adopted names, and parses back cleanly.
    bible_text = (root / BIBLE_PATH).read_text("utf-8")
    document = parse_bible(bible_text)
    assert {entry.name for entry in document.entries} >= set(data["adopted"])

    # A second scan no longer offers adopted names.
    scan2 = client.get(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start", headers=headers
    ).json()["data"]
    assert all(item["name"] not in data["adopted"] for item in scan2["candidates"])


def test_重复采纳已入库名称被跳过(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    add_chapter(client, headers, project["projectId"], "第一章", PROSE)
    scan = client.get(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start", headers=headers
    ).json()["data"]
    pick = next(item for item in scan["candidates"] if item["name"] == "林澈")
    payload = {"adopt": [{"key": pick["key"], "name": "林澈", "type": "character"}]}

    first = client.post(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start",
        headers={**headers, "Idempotency-Key": "a1"}, json=payload,
    ).json()["data"]
    assert "林澈" in first["adopted"]

    second = client.post(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start",
        headers={**headers, "Idempotency-Key": "a2"}, json=payload,
    ).json()["data"]
    assert second["adopted"] == []
    assert "林澈" in second["skipped"]
    document = parse_bible((root / BIBLE_PATH).read_text("utf-8"))
    assert sum(1 for entry in document.entries if entry.name == "林澈") == 1


def test_忽略候选后不再出现且可持久化(client, auth_headers, tmp_path):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    add_chapter(client, headers, project["projectId"], "第一章", PROSE)
    scan = client.get(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start", headers=headers
    ).json()["data"]
    assert any(item["name"] == "林澈" for item in scan["candidates"])

    response = client.post(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start",
        headers={**headers, "Idempotency-Key": "ignore-1"},
        json={"ignore": ["林澈"]},
    )
    assert response.status_code == 200, response.text
    assert "林澈" in response.json()["data"]["ignored"]

    stored = json.loads((root / COLD_START_IGNORED_PATH).read_text("utf-8"))
    assert "林澈" in stored["names"]
    scan2 = client.get(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start", headers=headers
    ).json()["data"]
    assert all(item["name"] != "林澈" for item in scan2["candidates"])


def test_空决策被拒绝(client, auth_headers, tmp_path):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    response = client.post(
        f"/api/v1/projects/{project['projectId']}/bible/cold-start",
        headers={**headers, "Idempotency-Key": "empty"}, json={},
    )
    assert response.status_code == 422
