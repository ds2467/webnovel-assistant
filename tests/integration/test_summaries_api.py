"""Integration tests for local summaries, source hashes, and manual candidates."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_versions_api import edit_and_save


def save_body(client, headers, project_id, chapter, body, key="body", revision=0, start=0, end=0):
    return edit_and_save(
        client, headers, project_id, chapter["id"], chapter["fileHash"], revision,
        body, start, end, key,
    )


def generate_chapter(client, headers, project_id, chapter_id, key="summary-1", **options):
    response = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/summary-generations",
        headers={**headers, "Idempotency-Key": key},
        json={"maxSentences": 3, "maxChars": 200, **options},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_chapter_summary_uses_single_json_authority_and_current_content_hash(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    saved = save_body(client, headers, project["projectId"], chapter, "林岚抵达雾都。钟楼敲响。")
    result = generate_chapter(client, headers, project["projectId"], chapter["id"])
    item = result["item"]
    assert item["origin"] == "local"
    assert item["sourceHashes"] == {chapter["id"]: saved["contentHash"]}
    document = json.loads((root / "12-索引/摘要.json").read_text("utf-8"))
    assert item["summaryId"] in document["items"]
    chapter_text = (root / chapter["relativePath"]).read_text("utf-8")
    assert "summaryId" not in chapter_text and "摘要.json" not in chapter_text


def test_changed_chapter_marks_summary_stale_and_regeneration_rebinds_hash(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    first = save_body(client, headers, project["projectId"], chapter, "林岚抵达雾都。")
    generated = generate_chapter(client, headers, project["projectId"], chapter["id"])
    second = save_body(
        client, headers, project["projectId"], {**chapter, "fileHash": first["fileHash"]},
        "林岚离开雾都。", key="second", revision=1,
    )
    listed = client.get(f"/api/v1/projects/{project['projectId']}/summaries", headers=headers)
    view = listed.json()["data"][0]
    assert view["stale"] is True
    refreshed = generate_chapter(client, headers, project["projectId"], chapter["id"], "summary-2")
    assert refreshed["item"]["sourceHashes"] == {chapter["id"]: second["contentHash"]}
    assert refreshed["stale"] is False


def test_manual_summary_gets_candidate_without_overwrite_then_explicit_adoption(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    first = save_body(client, headers, project["projectId"], chapter, "林岚抵达雾都。她寻找父亲。")
    generated = generate_chapter(client, headers, project["projectId"], chapter["id"])
    summary_id = generated["item"]["summaryId"]
    manual = client.patch(
        f"/api/v1/projects/{project['projectId']}/summaries/{summary_id}",
        headers={**headers, "Idempotency-Key": "manual"},
        json={"text": "人工梗概"},
    )
    assert manual.status_code == 200
    save_body(
        client, headers, project["projectId"], {**chapter, "fileHash": first["fileHash"]},
        "林岚抵达雾都。她发现父亲留下的信。", key="changed", revision=1,
    )
    suggestion = generate_chapter(client, headers, project["projectId"], chapter["id"], "candidate")
    assert suggestion["item"]["text"] == "人工梗概"
    assert suggestion["stale"] is True
    candidate = suggestion["candidate"]
    assert candidate and "信" in candidate["text"]
    adopted = client.post(
        f"/api/v1/projects/{project['projectId']}/summary-candidates/{candidate['candidateId']}/adoptions",
        headers={**headers, "Idempotency-Key": "adopt"},
        json={"confirmation": "确认采纳"},
    )
    assert adopted.status_code == 200, adopted.text
    assert adopted.json()["data"]["item"]["text"] == candidate["text"]
    assert adopted.json()["data"]["item"]["origin"] == "manual"


def test_stale_candidate_cannot_be_adopted(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    first = save_body(client, headers, project["projectId"], chapter, "第一句。")
    generated = generate_chapter(client, headers, project["projectId"], chapter["id"])
    summary_id = generated["item"]["summaryId"]
    client.patch(
        f"/api/v1/projects/{project['projectId']}/summaries/{summary_id}",
        headers={**headers, "Idempotency-Key": "manual"}, json={"text": "人工"},
    )
    second = save_body(
        client, headers, project["projectId"], {**chapter, "fileHash": first["fileHash"]},
        "第一句。第二句。", key="second", revision=1,
    )
    candidate = generate_chapter(client, headers, project["projectId"], chapter["id"], "candidate")["candidate"]
    save_body(
        client, headers, project["projectId"], {**chapter, "fileHash": second["fileHash"]},
        "第一句。第二句。第三句。", key="third", revision=2,
    )
    rejected = client.post(
        f"/api/v1/projects/{project['projectId']}/summary-candidates/{candidate['candidateId']}/adoptions",
        headers={**headers, "Idempotency-Key": "stale-adopt"}, json={"confirmation": "确认采纳"},
    )
    assert rejected.status_code == 409


def test_volume_and_book_summaries_require_fresh_lower_levels(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    first = create_chapter(client, headers, project["projectId"])
    second = create_chapter(client, headers, project["projectId"], "create-chapter-2")
    save_body(client, headers, project["projectId"], first, "第一章内容。", "first-body")
    save_body(client, headers, project["projectId"], second, "第二章内容。", "second-body")
    for chapter in (first, second):
        generate_chapter(client, headers, project["projectId"], chapter["id"], f"summary-{chapter['id']}")
    volume = client.post(
        f"/api/v1/projects/{project['projectId']}/volumes/卷一/summary-generations",
        headers={**headers, "Idempotency-Key": "volume"}, json={},
    )
    assert volume.status_code == 200, volume.text
    assert len(volume.json()["data"]["item"]["sourceHashes"]) == 2
    book = client.post(
        f"/api/v1/projects/{project['projectId']}/book/summary-generations",
        headers={**headers, "Idempotency-Key": "book"}, json={},
    )
    assert book.status_code == 200, book.text
    assert len(book.json()["data"]["item"]["sourceHashes"]) == 1


def test_empty_input_and_changed_idempotency_request_are_rejected(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    chapter = create_chapter(client, headers, project["projectId"])
    empty = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/summary-generations",
        headers={**headers, "Idempotency-Key": "empty"}, json={},
    )
    assert empty.status_code == 422
    save_body(client, headers, project["projectId"], chapter, "正文。")
    generate_chapter(client, headers, project["projectId"], chapter["id"], "same")
    conflict = client.post(
        f"/api/v1/projects/{project['projectId']}/chapters/{chapter['id']}/summary-generations",
        headers={**headers, "Idempotency-Key": "same"}, json={"maxSentences": 1},
    )
    assert conflict.status_code == 409


def test_new_volume_restarts_order_but_keeps_previous_volume_summary_in_context(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "多卷摘要")
    pid = project["projectId"]
    first = create_chapter(client, headers, pid, "vol1-ch1")
    second = client.post(
        f"/api/v1/projects/{pid}/chapters",
        headers={**headers, "Idempotency-Key": "vol2-ch1"},
        json={"title": "卷二第一章", "volume": "卷二"},
    ).json()["data"]
    assert first["metadata"]["order"] == 1 and second["metadata"]["order"] == 1
    save_body(client, headers, pid, first, "卷一结尾的关键线索。", "vol1-body")
    generate_chapter(client, headers, pid, first["id"], "vol1-summary")

    preview = client.get(
        f"/api/v1/projects/{pid}/draft/context-preview",
        headers=headers, params={"chapterId": second["id"]},
    )
    assert preview.status_code == 200, preview.text
    text = json.dumps(preview.json()["data"], ensure_ascii=False)
    assert "卷一结尾的关键线索" in text


def test_corrupt_summary_json_is_an_error_health_issue(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    (root / "12-索引/摘要.json").write_text("not-json", encoding="utf-8")
    health = client.get(f"/api/v1/projects/{project['projectId']}/health", headers=headers)
    issue = next(item for item in health.json()["data"]["issues"] if item["code"] == "SUMMARY_INVALID")
    assert issue["severity"] == "error"
