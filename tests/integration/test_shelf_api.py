"""Shelf management API: overview, rename, pin/archive state and removal."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import create_project


def make_project(client: TestClient, headers: dict[str, str], root: Path, name: str = "旧梦"):
    created = create_project(client, headers, root, name)
    return created["projectId"]


def test_projects_list_includes_created_at_and_shelf_flags(client: TestClient, auth_headers, tmp_path: Path):
    pid = make_project(client, auth_headers, tmp_path / "旧梦")
    data = client.get("/api/v1/projects", headers=auth_headers).json()["data"]
    assert [item["projectId"] for item in data] == [pid]
    assert data[0]["createdAt"]
    assert data[0]["pinned"] is False and data[0]["archived"] is False


def test_pin_and_archive_roundtrip_and_ordering(client: TestClient, auth_headers, tmp_path: Path):
    first = make_project(client, auth_headers, tmp_path / "甲", "甲")
    second = make_project(client, auth_headers, tmp_path / "乙", "乙")

    pinned = client.put(f"/api/v1/projects/{first}/shelf", headers=auth_headers, json={"pinned": True})
    assert pinned.status_code == 200, pinned.text
    assert pinned.json()["data"]["pinned"] is True

    # Pinned works come first regardless of name ordering.
    listed = client.get("/api/v1/projects", headers=auth_headers).json()["data"]
    assert [item["projectId"] for item in listed] == [first, second]

    # Pinning the other one puts the most recently pinned first.
    second_pinned = client.put(
        f"/api/v1/projects/{second}/shelf", headers=auth_headers, json={"pinned": True}
    )
    assert second_pinned.status_code == 200, second_pinned.text
    listed = client.get("/api/v1/projects", headers=auth_headers).json()["data"]
    assert [item["projectId"] for item in listed] == [second, first]

    unpinned = client.put(
        f"/api/v1/projects/{second}/shelf", headers=auth_headers, json={"pinned": False}
    )
    assert unpinned.status_code == 200 and unpinned.json()["data"]["pinned"] is False
    listed = client.get("/api/v1/projects", headers=auth_headers).json()["data"]
    assert [item["projectId"] for item in listed] == [first, second]

    archived = client.put(
        f"/api/v1/projects/{first}/shelf", headers=auth_headers, json={"archived": True}
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["data"]["archived"] is True
    assert archived.json()["data"]["pinned"] is True  # untouched by an archive-only update
    assert (tmp_path / "app-data" / "shelf.json").exists()

    missing = client.put(
        "/api/v1/projects/00000000-0000-0000-0000-000000000000/shelf",
        headers=auth_headers, json={"archived": True},
    )
    assert missing.status_code == 404, missing.text


def test_rename_updates_list_and_project_json(client: TestClient, auth_headers, tmp_path: Path):
    root = tmp_path / "旧梦"
    pid = make_project(client, auth_headers, root, "旧梦")

    renamed = client.patch(f"/api/v1/projects/{pid}", headers=auth_headers, json={"name": " 雾都余烬 "})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["data"]["name"] == "雾都余烬"
    assert root.exists()  # folder is never moved by a rename

    listed = client.get("/api/v1/projects", headers=auth_headers).json()["data"]
    assert listed[0]["name"] == "雾都余烬"
    assert "雾都余烬" in (root / "project.json").read_text("utf-8")

    blank = client.patch(f"/api/v1/projects/{pid}", headers=auth_headers, json={"name": "   "})
    assert blank.status_code == 422, blank.text
    too_long = client.patch(f"/api/v1/projects/{pid}", headers=auth_headers, json={"name": "长" * 201})
    # 请求体字段约束（max_length=200）由 pydantic 拦截，统一映射为 400 VALIDATION_FAILED。
    assert too_long.status_code == 400, too_long.text
    assert too_long.json()["code"] == "VALIDATION_FAILED"
    missing = client.patch(
        "/api/v1/projects/00000000-0000-0000-0000-000000000000",
        headers=auth_headers, json={"name": "新名"},
    )
    assert missing.status_code == 404, missing.text


def test_overview_reports_chapters_and_requires_token(client: TestClient, auth_headers, tmp_path: Path):
    from tests.integration.test_chapters_api import create_chapter, open_project

    project, headers = open_project(client, auth_headers, tmp_path / "作品概览")
    pid = project["projectId"]
    create_chapter(client, headers, pid, "overview-chapter")

    overview = client.get(f"/api/v1/projects/{pid}/overview", headers=auth_headers)
    assert overview.status_code == 200, overview.text
    data = overview.json()["data"]
    assert data["name"] == project["name"]
    assert data["chapterCount"] == 1 and data["totalWords"] == 0
    assert data["createdAt"]

    assert client.get(f"/api/v1/projects/{pid}/overview").status_code == 401
    assert client.get(
        "/api/v1/projects/00000000-0000-0000-0000-000000000000/overview",
        headers=auth_headers,
    ).status_code == 404


def test_remove_from_shelf_keeps_local_files_and_can_be_reopened(
    client: TestClient, auth_headers, tmp_path: Path
):
    root = tmp_path / "旧梦"
    pid = make_project(client, auth_headers, root, "旧梦")
    (root / "05-正文" / "一.md").write_text("正文", "utf-8")

    refused = client.request(
        "DELETE", f"/api/v1/projects/{pid}",
        headers=auth_headers, json={"confirmation": "不对"},
    )
    assert refused.status_code == 422, refused.text
    assert client.get("/api/v1/projects", headers=auth_headers).json()["data"] != []

    removed = client.request(
        "DELETE", f"/api/v1/projects/{pid}",
        headers=auth_headers, json={"confirmation": "确认删除"},
    )
    assert removed.status_code == 204, removed.text
    assert client.get("/api/v1/projects", headers=auth_headers).json()["data"] == []
    assert root.exists()
    assert (root / "05-正文" / "一.md").read_text("utf-8") == "正文"

    # Selecting the same folder again re-registers the same work id.
    reopened = create_project(client, auth_headers, root, "旧梦")
    assert reopened["projectId"] == pid


def test_remove_reports_404_for_unknown_project(client: TestClient, auth_headers):
    resp = client.request(
        "DELETE", "/api/v1/projects/00000000-0000-0000-0000-000000000000",
        headers=auth_headers, json={"confirmation": "确认删除"},
    )
    assert resp.status_code == 404, resp.text


def test_remove_with_files_requires_exact_work_name(
    client: TestClient, auth_headers, tmp_path: Path
):
    root = tmp_path / "旧梦"
    pid = make_project(client, auth_headers, root, "旧梦")

    wrong_name = client.request(
        "DELETE", f"/api/v1/projects/{pid}",
        headers=auth_headers,
        json={"confirmation": "确认删除", "deleteFiles": True, "confirmName": "旧"},
    )
    assert wrong_name.status_code == 422, wrong_name.text
    assert root.exists() and (root / "project.json").exists()

    # Without CSRF the request is rejected before touching any file.
    no_csrf = client.request(
        "DELETE", f"/api/v1/projects/{pid}",
        headers={"Authorization": auth_headers["Authorization"]},
        json={"confirmation": "确认删除", "deleteFiles": True, "confirmName": "旧梦"},
    )
    assert no_csrf.status_code == 401, no_csrf.text
    assert root.exists()

    deleted = client.request(
        "DELETE", f"/api/v1/projects/{pid}",
        headers=auth_headers,
        json={"confirmation": "确认删除", "deleteFiles": True, "confirmName": "旧梦"},
    )
    assert deleted.status_code == 204, deleted.text
    assert not root.exists()
    assert client.get("/api/v1/projects", headers=auth_headers).json()["data"] == []