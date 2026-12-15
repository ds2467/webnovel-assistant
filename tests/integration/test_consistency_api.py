"""Integration tests for ephemeral rules-only consistency reports."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_versions_api import edit_and_save


def add_setting(client: TestClient, headers: dict, project_id: str, key: str) -> None:
    response = client.post(
        f"/api/v1/projects/{project_id}/bible/entries",
        headers={**headers, "Idempotency-Key": key},
        json={"type": "worldview", "name": "雾都"},
    )
    assert response.status_code == 201, response.text


def add_card(client: TestClient, headers: dict, project_id: str, chapter_id: str, key: str) -> None:
    response = client.patch(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/card",
        headers={**headers, "Idempotency-Key": key},
        json={"goal": "抵达雾都", "summary": "情节要点。"},
    )
    assert response.status_code == 200, response.text


def add_foreshadow(client: TestClient, headers: dict, project_id: str, chapter_id: str, key: str) -> None:
    response = client.post(
        f"/api/v1/projects/{project_id}/foreshadows",
        headers={**headers, "Idempotency-Key": key},
        json={
            "type": "物品", "plantedChapterId": chapter_id, "plantedExcerpt": "旧钥匙",
            "entityRefs": [], "expectedVolume": "卷一", "expectedChapterStart": 1,
            "expectedChapterEnd": 2, "importance": "高", "notes": "后续开门",
        },
    )
    assert response.status_code == 201, response.text


def add_summary(client: TestClient, headers: dict, project_id: str, chapter_id: str, key: str) -> None:
    response = client.post(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}/summary-generations",
        headers={**headers, "Idempotency-Key": key},
        json={"maxSentences": 3, "maxChars": 200},
    )
    assert response.status_code == 200, response.text


def seed_full_inputs(client: TestClient, headers: dict, project_id: str, chapter_id: str) -> None:
    add_setting(client, headers, project_id, "seed-setting")
    add_card(client, headers, project_id, chapter_id, "seed-card")
    add_foreshadow(client, headers, project_id, chapter_id, "seed-foreshadow")
    add_summary(client, headers, project_id, chapter_id, "seed-summary")


def check(client: TestClient, headers: dict, project_id: str, chapter_id: str | None = None) -> dict:
    response = client.post(
        f"/api/v1/projects/{project_id}/consistency-checks",
        headers=headers,
        json={"chapterId": chapter_id} if chapter_id else {},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_consistency_report_binds_current_hash_and_writes_no_review_artifact(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    saved = edit_and_save(
        client, headers, project["projectId"], chapter["id"], chapter["fileHash"],
        0, "林岚抵达雾都。旧钥匙在桌上。", 0, 0, "body",
    )
    seed_full_inputs(client, headers, project["projectId"], chapter["id"])
    report = check(client, headers, project["projectId"], chapter["id"])
    assert report["mode"] == "rules"
    assert report["sourceHashes"] == {chapter["id"]: saved["contentHash"]}
    assert report["readiness"]["ready"] is True
    assert report["readiness"]["missing"] == []
    assert [item["key"] for item in report["readiness"]["inputs"]] == [
        "settings", "cards", "foreshadows", "summaries",
    ]
    assert list((root / "06-审稿").iterdir()) == []


def test_broken_frontmatter_refs_are_errors_and_next_session_is_read_only(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    chapter = create_chapter(client, headers, project["projectId"])
    edit_and_save(
        client, headers, project["projectId"], chapter["id"], chapter["fileHash"],
        0, "林岚握紧旧钥匙。", 0, 0, "body",
    )
    seed_full_inputs(client, headers, project["projectId"], chapter["id"])
    path = root / chapter["relativePath"]
    path.write_text(
        path.read_text("utf-8").replace("characters: []", "characters:\n- s-missing")
            .replace("foreshadowIds: []", "foreshadowIds:\n- f-missing"),
        encoding="utf-8",
    )
    report = check(client, headers, project["projectId"])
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
    edit_and_save(
        client, headers, project["projectId"], broken["id"], broken["fileHash"],
        0, "林岚握紧旧钥匙。", 0, 0, "body",
    )
    add_setting(client, headers, project["projectId"], "focus-setting")
    add_card(client, headers, project["projectId"], clean["id"], "focus-card")
    add_foreshadow(client, headers, project["projectId"], broken["id"], "focus-foreshadow")
    add_summary(client, headers, project["projectId"], broken["id"], "focus-summary")
    path = root / broken["relativePath"]
    path.write_text(path.read_text("utf-8").replace("characters: []", "characters:\n- s-missing"), encoding="utf-8")
    report = check(client, headers, project["projectId"], clean["id"])
    assert report["readiness"]["ready"] is True
    assert report["checkedChapterCount"] == 1
    assert not any(issue["code"] == "BROKEN_CHAPTER_SETTING_REF" for issue in report["issues"])


def test_readiness_gate_hides_findings_until_all_four_inputs_exist(
    client: TestClient, auth_headers: dict, tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    project_id = project["projectId"]
    chapter = create_chapter(client, headers, project_id)
    edit_and_save(
        client, headers, project_id, chapter["id"], chapter["fileHash"],
        0, "林岚握紧旧钥匙。", 0, 0, "gate-body",
    )
    path = root / chapter["relativePath"]
    path.write_text(
        path.read_text("utf-8").replace("characters: []", "characters:\n- s-missing")
            .replace("foreshadowIds: []", "foreshadowIds:\n- f-missing"),
        encoding="utf-8",
    )

    empty = check(client, headers, project_id)
    assert empty["readiness"]["ready"] is False
    assert empty["readiness"]["missing"] == ["settings", "cards", "foreshadows", "summaries"]
    assert [item["count"] for item in empty["readiness"]["inputs"]] == [0, 0, 0, 0]
    assert empty["issues"] == []
    health = client.get(f"/api/v1/projects/{project_id}/health", headers=headers).json()["data"]
    assert "BROKEN_CHAPTER_SETTING_REF" not in {issue["code"] for issue in health["issues"]}

    add_setting(client, headers, project_id, "gate-setting")
    after_setting = check(client, headers, project_id)
    assert after_setting["readiness"]["missing"] == ["cards", "foreshadows", "summaries"]
    assert after_setting["issues"] == []

    add_card(client, headers, project_id, chapter["id"], "gate-card")
    after_card = check(client, headers, project_id)
    assert after_card["readiness"]["missing"] == ["foreshadows", "summaries"]
    assert after_card["issues"] == []

    add_foreshadow(client, headers, project_id, chapter["id"], "gate-foreshadow")
    after_foreshadow = check(client, headers, project_id)
    assert after_foreshadow["readiness"]["missing"] == ["summaries"]
    assert after_foreshadow["issues"] == []

    add_summary(client, headers, project_id, chapter["id"], "gate-summary")
    ready = check(client, headers, project_id)
    assert ready["readiness"]["ready"] is True
    assert [item["count"] for item in ready["readiness"]["inputs"]] == [1, 1, 1, 1]
    codes = {issue["code"] for issue in ready["issues"]}
    assert {"BROKEN_CHAPTER_SETTING_REF", "BROKEN_CHAPTER_FORESHADOW_REF"} <= codes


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
