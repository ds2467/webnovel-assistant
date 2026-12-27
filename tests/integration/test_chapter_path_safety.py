"""Regression coverage for chapter path consistency, move/rename relocations, and legacy repair."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import open_project
from tests.integration.test_transfers_api import create_volume_chapter, save_body


def _chapter(
    client: TestClient, headers: dict[str, str], project_id: str, chapter_id: str
) -> dict:
    response = client.get(
        f"/api/v1/projects/{project_id}/chapters/{chapter_id}", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _chapters(client: TestClient, headers: dict[str, str], project_id: str) -> list[dict]:
    response = client.get(f"/api/v1/projects/{project_id}/chapters", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _health_codes(client: TestClient, headers: dict[str, str], project_id: str) -> list[dict]:
    response = client.get(f"/api/v1/projects/{project_id}/health", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["data"]["issues"]


def test_move_chapter_relocates_file_and_new_chapter_never_overwrites(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    c1 = create_volume_chapter(client, headers, pid, "第一章", "卷一", "mv-1")
    c2 = create_volume_chapter(client, headers, pid, "第二章", "卷一", "mv-2")
    c3 = create_volume_chapter(client, headers, pid, "第三章", "卷一", "mv-3")
    save_body(client, headers, pid, c1, "正文一", "mv-s1")
    save_body(client, headers, pid, c2, "正文二", "mv-s2")
    save_body(client, headers, pid, c3, "正文三-重要内容", "mv-s3")

    moved = client.post(
        f"/api/v1/projects/{pid}/chapters/{c3['id']}/moves",
        headers=headers,
        json={"volume": "卷二", "position": 0},
    )
    assert moved.status_code == 200, moved.text
    moved_data = moved.json()["data"]
    assert moved_data["relativePath"] == "05-正文/卷二/第01章.md"
    assert moved_data["metadata"]["volume"] == "卷二"
    assert moved_data["metadata"]["order"] == 1
    assert not (root / "05-正文/卷一/第03章.md").exists()
    assert "正文三-重要内容" in (root / "05-正文/卷二/第01章.md").read_text("utf-8")

    fresh = create_volume_chapter(client, headers, pid, "新第三章", "卷一", "mv-4")
    assert fresh["relativePath"] == "05-正文/卷一/第03章.md"
    assert fresh["relativePath"] != moved_data["relativePath"]
    stored = _chapter(client, headers, pid, c3["id"])
    assert stored["relativePath"] == "05-正文/卷二/第01章.md"
    assert "正文三-重要内容" in stored["body"]
    assert [item["title"] for item in _chapters(client, headers, pid)] == [
        "第一章", "第二章", "新第三章", "第三章",
    ]


def test_move_chapter_rejects_source_changed_after_read(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path, monkeypatch
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    chapter = create_volume_chapter(client, headers, pid, "第一章", "卷一", "race-1")
    save_body(client, headers, pid, chapter, "原正文", "race-s1")
    source = root / chapter["relativePath"]
    service = client.app.state.chapter_service
    original = service._relocation_operations

    def change_source_after_read(root, records, updated):
        source.write_text(
            source.read_text("utf-8").replace("原正文", "并发新正文"),
            "utf-8",
        )
        return original(root, records, updated)

    monkeypatch.setattr(service, "_relocation_operations", change_source_after_read)
    moved = client.post(
        f"/api/v1/projects/{pid}/chapters/{chapter['id']}/moves",
        headers=headers,
        json={"volume": "卷二", "position": 0},
    )

    assert moved.status_code == 409, moved.text
    assert "并发新正文" in source.read_text("utf-8")
    assert not (root / "05-正文/卷二/第01章.md").exists()


def test_reorder_within_volume_swaps_files_without_losing_bodies(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    a = create_volume_chapter(client, headers, pid, "甲", "卷一", "swap-1")
    b = create_volume_chapter(client, headers, pid, "乙", "卷一", "swap-2")
    save_body(client, headers, pid, a, "甲正文", "swap-s1")
    save_body(client, headers, pid, b, "乙正文", "swap-s2")

    reordered = client.post(
        f"/api/v1/projects/{pid}/chapters/{b['id']}/moves",
        headers=headers,
        json={"volume": "卷一", "position": 0},
    )
    assert reordered.status_code == 200, reordered.text
    assert reordered.json()["data"]["relativePath"] == "05-正文/卷一/第01章.md"
    stored_a = _chapter(client, headers, pid, a["id"])
    stored_b = _chapter(client, headers, pid, b["id"])
    assert stored_a["relativePath"] == "05-正文/卷一/第02章.md"
    assert stored_b["relativePath"] == "05-正文/卷一/第01章.md"
    assert stored_a["body"] == "甲正文"
    assert stored_b["body"] == "乙正文"
    assert "乙正文" in (root / "05-正文/卷一/第01章.md").read_text("utf-8")
    assert "甲正文" in (root / "05-正文/卷一/第02章.md").read_text("utf-8")


def test_rename_volume_moves_folder_and_updates_order_in_same_transaction(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    a = create_volume_chapter(client, headers, pid, "卷一章", "卷一", "rn-1")
    b = create_volume_chapter(client, headers, pid, "卷二章", "卷二", "rn-2")
    save_body(client, headers, pid, a, "卷一正文", "rn-s1")
    save_body(client, headers, pid, b, "卷二正文", "rn-s2")

    renamed = client.patch(
        f"/api/v1/projects/{pid}/volumes/卷二",
        headers=headers,
        json={"name": "第二卷"},
    )
    assert renamed.status_code == 200, renamed.text
    assert [item["name"] for item in renamed.json()["data"]] == ["卷一", "第二卷"]

    stored_b = _chapter(client, headers, pid, b["id"])
    assert stored_b["relativePath"] == "05-正文/第二卷/第01章.md"
    assert stored_b["metadata"]["volume"] == "第二卷"
    assert "卷二正文" in stored_b["body"]
    assert not (root / "05-正文" / "卷二").exists()
    assert (root / "05-正文" / "第二卷" / "第01章.md").is_file()

    # Re-creating a volume with the old name must not collide with renamed files.
    recreated = create_volume_chapter(client, headers, pid, "新卷二章", "卷二", "rn-3")
    assert recreated["relativePath"] == "05-正文/卷二/第01章.md"
    assert "卷二正文" in _chapter(client, headers, pid, b["id"])["body"]
    assert "卷一正文" in _chapter(client, headers, pid, a["id"])["body"]


def test_legacy_mismatched_paths_are_reported_repaired_and_never_overwritten(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    pid = project["projectId"]
    c1 = create_volume_chapter(client, headers, pid, "第一章", "卷一", "legacy-1")
    c2 = create_volume_chapter(client, headers, pid, "第二章", "卷一", "legacy-2")
    c3 = create_volume_chapter(client, headers, pid, "第三章", "卷一", "legacy-3")
    save_body(client, headers, pid, c1, "正文一", "legacy-s1")
    save_body(client, headers, pid, c2, "正文二", "legacy-s2")
    save_body(client, headers, pid, c3, "正文三-重要内容", "legacy-s3")

    moved = client.post(
        f"/api/v1/projects/{pid}/chapters/{c3['id']}/moves",
        headers=headers,
        json={"volume": "卷二", "position": 0},
    )
    assert moved.status_code == 200, moved.text
    # Recreate the legacy state produced before the fix: the chapter metadata
    # says 卷二 but its file still sits in the old 卷一 folder.
    (root / "05-正文" / "卷二" / "第01章.md").rename(root / "05-正文" / "卷一" / "第03章.md")

    mismatched = [
        issue for issue in _health_codes(client, headers, pid)
        if issue["code"] == "CHAPTER_PATH_MISMATCH"
    ]
    assert len(mismatched) == 1
    assert mismatched[0]["entryId"] == c3["id"]

    # Creating a chapter in 卷一 must not overwrite the misplaced file.
    fresh = create_volume_chapter(client, headers, pid, "新章", "卷一", "legacy-4")
    assert fresh["relativePath"] == "05-正文/卷一/第04章.md"
    assert "正文三-重要内容" in (root / "05-正文" / "卷一" / "第03章.md").read_text("utf-8")

    repaired = client.post(
        f"/api/v1/projects/{pid}/chapters/path-repairs", headers=headers
    )
    assert repaired.status_code == 200, repaired.text
    assert repaired.json()["data"]["repaired"] == 1
    assert repaired.json()["data"]["chapterIds"] == [c3["id"]]
    assert not (root / "05-正文" / "卷一" / "第03章.md").exists()
    stored_c3 = _chapter(client, headers, pid, c3["id"])
    assert stored_c3["relativePath"] == "05-正文/卷二/第01章.md"
    assert "正文三-重要内容" in stored_c3["body"]
    assert not [
        issue for issue in _health_codes(client, headers, pid)
        if issue["code"] == "CHAPTER_PATH_MISMATCH"
    ]

    again = client.post(
        f"/api/v1/projects/{pid}/chapters/path-repairs", headers=headers
    )
    assert again.status_code == 200, again.text
    assert again.json()["data"]["repaired"] == 0