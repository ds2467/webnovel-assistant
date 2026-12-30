"""B4: chapter checkup API — one-click deterministic warn/fail report, advisory only."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import create_chapter, open_project
from tests.integration.test_versions_api import edit_and_save
from tests.unit.test_checkup_domain import good_body

SHORT_BODY = "林岚把钥匙拍在桌上。\n门开了。\n他没有回头。"


def run_checkup(client: TestClient, headers: dict[str, str], project_id: str, chapter_id: str):
    return client.post(
        f"/api/v1/projects/{project_id}/checkups",
        headers=headers,
        json={"chapterId": chapter_id},
    )


def test_checkup_reports_warn_fail_items_and_never_mutates_the_chapter(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"],
        0, SHORT_BODY, 0, 0, "checkup-short",
    )
    detail = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers
    ).json()["data"]
    chapter_path = tmp_path / "作品" / detail["relativePath"]
    before = chapter_path.read_text("utf-8")

    response = run_checkup(client, headers, pid, chapter["id"])
    assert response.status_code == 200, response.text
    report = response.json()["data"]
    assert report["chapterId"] == chapter["id"]
    assert report["chapterTitle"] == "第一章"
    assert report["verdict"] == "fail"
    assert report["counts"]["failCount"] >= 3
    assert report["wordCount"] == 17  # 林岚把钥匙拍在桌上 + 门开了 + 他没有回头
    assert len(report["sourceHash"]) == 64
    items = {item["code"]: item for item in report["items"]}
    assert len(items) == 12
    assert items["S0"]["status"] == "fail" and items["S0"]["veto"] is True
    assert items["S0"]["value"] == "17 字"
    assert items["S3"]["status"] == "fail" and items["S3"]["veto"] is True
    assert items["D1"]["status"] == "fail" and items["D1"]["value"] == "0.0%"
    assert "不阻止保存与发布" in report["note"]
    assert any("默认量化规则" in line for line in report["appliedTargets"])
    # 体检只是读取与计算：章节文件必须保持原样
    assert chapter_path.read_text("utf-8") == before


def test_checkup_passes_clean_chapter_and_applies_style_profile(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid)
    edit_and_save(
        client, headers, pid, chapter["id"], chapter["fileHash"],
        0, good_body(), 0, 0, "checkup-good",
    )

    first = run_checkup(client, headers, pid, chapter["id"])
    assert first.status_code == 200, first.text
    report = first.json()["data"]
    assert report["verdict"] == "pass"
    assert report["counts"] == {"passCount": 12, "warnCount": 0, "failCount": 0}
    assert all(item["status"] == "pass" for item in report["items"])

    targets = client.patch(
        f"/api/v1/projects/{pid}/style-profile/targets",
        headers={**headers, "Idempotency-Key": "checkup-targets"},
        json={"avgSentenceChars": 16.5, "dialogueRatio": 0.1},
    )
    assert targets.status_code == 200, targets.text
    banned = client.post(
        f"/api/v1/projects/{pid}/style-profile/banned",
        headers={**headers, "Idempotency-Key": "checkup-banned"},
        json={"term": "旧书摊", "note": "测试禁用词"},
    )
    assert banned.status_code == 201, banned.text

    changed = run_checkup(client, headers, pid, chapter["id"]).json()["data"]
    items = {item["code"]: item for item in changed["items"]}
    assert changed["verdict"] == "fail"
    assert items["S1"]["status"] == "pass"
    assert items["D1"]["status"] == "fail"
    assert items["S6"]["status"] == "fail"
    assert "旧书摊×" in items["S6"]["value"]
    assert any("平均句长目标：16.5 字" in line for line in changed["appliedTargets"])
    assert any("对话占比目标：10%" in line for line in changed["appliedTargets"])
    assert any("风格档案禁用词：1 个" in line for line in changed["appliedTargets"])


def test_checkup_rejects_unknown_chapter_bad_payload_and_missing_token(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "作品")
    pid = project["projectId"]
    create_chapter(client, headers, pid)

    missing = run_checkup(client, headers, pid, "c-99")
    assert missing.status_code == 404

    bad_payload = run_checkup(client, headers, pid, "chapter-1")
    assert bad_payload.status_code == 400

    unauth = client.post(
        f"/api/v1/projects/{pid}/checkups", json={"chapterId": "c-1"}
    )
    assert unauth.status_code == 401
