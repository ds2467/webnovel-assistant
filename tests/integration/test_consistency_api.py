"""Integration tests for ephemeral rules-only consistency reports."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_versions_api import edit_and_save


def test_consistency_report_binds_current_hash_and_writes_no_review_artifact(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    saved = edit_and_save(
        client, headers, project["projectId"], chapter["id"], chapter["fileHash"],
        0, "林岚抵达雾都。", 0, 0, "body",
    )
    response = client.post(
        f"/api/v1/projects/{project['projectId']}/consistency-checks",
        headers=headers, json={"chapterId": chapter["id"]},
    )
    assert response.status_code == 200, response.text
    report = response.json()["data"]
    assert report["mode"] == "rules"
    assert report["sourceHashes"] == {chapter["id"]: saved["contentHash"]}
    assert list((root / "06-审稿").iterdir()) == []


def test_broken_frontmatter_refs_are_errors_and_next_session_is_read_only(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    path = root / chapter["relativePath"]
    path.write_text(
        path.read_text("utf-8").replace("characters: []", "characters:\n- s-missing")
            .replace("foreshadowIds: []", "foreshadowIds:\n- f-missing"),
        encoding="utf-8",
    )
    report = client.post(
        f"/api/v1/projects/{project['projectId']}/consistency-checks",
        headers=headers, json={},
    ).json()["data"]
    codes = {issue["code"] for issue in report["issues"]}
    assert "BROKEN_CHAPTER_SETTING_REF" in codes
    assert "BROKEN_CHAPTER_FORESHADOW_REF" in codes
    session = client.post(f"/api/v1/projects/{project['projectId']}/sessions", headers=headers)
    assert session.json()["data"]["readOnly"] is True
    assert "BROKEN_CHAPTER_SETTING_REF" in session.json()["data"]["readOnlyReasons"]


def test_focus_report_excludes_other_chapter_errors(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    broken = create_chapter(client, headers, project["projectId"])
    clean = create_chapter(client, headers, project["projectId"], "create-chapter-2")
    path = root / broken["relativePath"]
    path.write_text(path.read_text("utf-8").replace("characters: []", "characters:\n- s-missing"), encoding="utf-8")
    report = client.post(
        f"/api/v1/projects/{project['projectId']}/consistency-checks",
        headers=headers, json={"chapterId": clean["id"]},
    ).json()["data"]
    assert report["checkedChapterCount"] == 1
    assert not any(issue["code"] == "BROKEN_CHAPTER_SETTING_REF" for issue in report["issues"])


def test_unknown_focus_chapter_and_invalid_dto_are_rejected(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    missing = client.post(
        f"/api/v1/projects/{project['projectId']}/consistency-checks",
        headers=headers, json={"chapterId": "c-999"},
    )
    assert missing.status_code == 404
    invalid = client.post(
        f"/api/v1/projects/{project['projectId']}/consistency-checks",
        headers=headers, json={"chapterId": "bad", "extra": True},
    )
    assert invalid.status_code == 400
