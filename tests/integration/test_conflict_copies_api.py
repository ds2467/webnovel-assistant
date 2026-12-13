"""Conflict copies are discoverable, warn in health, and safely disposable."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import open_project

DISK_COPY = "0" * 32 + "-disk.md"
MEMORY_COPY = "1" * 32 + "-memory.md"


def _conflict_dir(root: Path) -> Path:
    return root / ".recovery" / "conflicts"


def test_conflict_copies_listed_health_warn_and_dispose(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    conflicts = _conflict_dir(root)
    conflicts.mkdir(parents=True, exist_ok=True)
    (conflicts / DISK_COPY).write_text("磁盘版本", encoding="utf-8")
    (conflicts / MEMORY_COPY).write_text("内存版本", encoding="utf-8")

    listed = client.get(
        f"/api/v1/projects/{project['projectId']}/conflict-copies", headers=headers
    )
    assert listed.status_code == 200, listed.text
    assert {item["name"] for item in listed.json()["data"]} == {DISK_COPY, MEMORY_COPY}

    health = client.get(
        f"/api/v1/projects/{project['projectId']}/health", headers=headers
    )
    assert health.status_code == 200, health.text
    assert "CONFLICT_COPIES_PENDING" in {
        issue["code"] for issue in health.json()["data"]["issues"]
    }

    rejected = client.post(
        f"/api/v1/projects/{project['projectId']}/conflict-copies/disposal",
        headers=headers,
        json={"confirmation": "no", "names": [DISK_COPY]},
    )
    assert rejected.status_code == 422
    assert (conflicts / DISK_COPY).exists()

    disposed = client.post(
        f"/api/v1/projects/{project['projectId']}/conflict-copies/disposal",
        headers=headers,
        json={"confirmation": "确认清理冲突副本", "names": [DISK_COPY]},
    )
    assert disposed.status_code == 200, disposed.text
    assert disposed.json()["data"]["removed"] == [f".recovery/conflicts/{DISK_COPY}"]
    assert disposed.json()["data"]["remaining"] == 1
    assert not (conflicts / DISK_COPY).exists()
    assert (conflicts / MEMORY_COPY).exists()


def test_conflict_disposal_ignores_path_traversal_names(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    root = tmp_path / "作品"
    project, headers = open_project(client, auth_headers, root)
    conflicts = _conflict_dir(root)
    conflicts.mkdir(parents=True, exist_ok=True)
    (conflicts / DISK_COPY).write_text("磁盘版本", encoding="utf-8")
    outside = tmp_path / "重要.md"
    outside.write_text("不应被删除", encoding="utf-8")

    disposed = client.post(
        f"/api/v1/projects/{project['projectId']}/conflict-copies/disposal",
        headers=headers,
        json={"confirmation": "确认清理冲突副本", "names": ["../重要.md"]},
    )
    assert disposed.status_code == 200, disposed.text
    assert disposed.json()["data"]["removed"] == []
    assert outside.exists()
    assert (conflicts / DISK_COPY).exists()
