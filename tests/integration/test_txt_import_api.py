"""TXT import API: parsed chapters become normal manuscripts on disk."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.storage.journal import JournalStore

from tests.integration.test_chapters_api import open_project


BOOK = (
    "序言一段。\n\n"
    "第一章 初遇\n风雪夜里，他推开了客栈的门。\n\n"
    "第二章 旧剑\n掌柜打量着他手里的旧剑。\n"
)


def test_import_txt_persists_chapters_and_returns_catalog(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "导入作品")
    pid = project["projectId"]
    response = client.post(
        f"/api/v1/projects/{pid}/imports/txt",
        headers={**headers, "Idempotency-Key": "import-1"},
        json={"filename": "雪中行.txt", "content": BOOK},
    )
    assert response.status_code == 201, response.text
    result = response.json()["data"]
    assert result["volume"] == "卷一"
    assert result["chapterCount"] == 3
    assert [item["title"] for item in result["chapters"]] == ["序章", "第一章 初遇", "第二章 旧剑"]
    assert result["totalWords"] > 0

    chapters = client.get(f"/api/v1/projects/{pid}/chapters", headers=headers).json()["data"]
    assert [item["title"] for item in chapters] == ["序章", "第一章 初遇", "第二章 旧剑"]
    assert [item["order"] for item in chapters] == [1, 2, 3]
    assert chapters[1]["wordCount"] == result["chapters"][1]["wordCount"]

    body = (tmp_path / "导入作品" / "05-正文" / "卷一" / "第02章.md").read_text("utf-8")
    assert "风雪夜里，他推开了客栈的门。" in body
    provenance = (tmp_path / "导入作品" / "12-索引" / "ai-provenance.json").read_text("utf-8")
    assert '"origin": "unknown"' in provenance


def test_import_txt_is_idempotent_and_requires_key(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "幂等导入")
    pid = project["projectId"]
    missing = client.post(
        f"/api/v1/projects/{pid}/imports/txt",
        headers=headers,
        json={"filename": "书.txt", "content": BOOK},
    )
    assert missing.status_code == 400

    first = client.post(
        f"/api/v1/projects/{pid}/imports/txt",
        headers={**headers, "Idempotency-Key": "import-same"},
        json={"filename": "书.txt", "content": BOOK},
    )
    second = client.post(
        f"/api/v1/projects/{pid}/imports/txt",
        headers={**headers, "Idempotency-Key": "import-same"},
        json={"filename": "书.txt", "content": BOOK},
    )
    assert first.status_code == second.status_code == 201
    assert first.json()["data"] == second.json()["data"]
    chapters = client.get(f"/api/v1/projects/{pid}/chapters", headers=headers).json()["data"]
    assert len(chapters) == 3


def test_import_retry_after_chapter_failure_does_not_duplicate_committed_chapters(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path, monkeypatch
):
    project, headers = open_project(client, auth_headers, tmp_path / "导入原子性")
    pid = project["projectId"]
    original_execute = JournalStore.execute

    def fail_second_chapter(self, operations):
        if any(operation.path == "05-正文/卷一/第02章.md" for operation in operations):
            raise OSError("simulated second chapter failure")
        return original_execute(self, operations)

    monkeypatch.setattr(JournalStore, "execute", fail_second_chapter)
    with pytest.raises(OSError, match="second chapter failure"):
        client.post(
            f"/api/v1/projects/{pid}/imports/txt",
            headers={**headers, "Idempotency-Key": "atomic-import"},
            json={"filename": "书.txt", "content": BOOK},
        )
    monkeypatch.setattr(JournalStore, "execute", original_execute)

    retried = client.post(
        f"/api/v1/projects/{pid}/imports/txt",
        headers={**headers, "Idempotency-Key": "atomic-import"},
        json={"filename": "书.txt", "content": BOOK},
    )

    assert retried.status_code == 201, retried.text
    chapters = client.get(f"/api/v1/projects/{pid}/chapters", headers=headers).json()["data"]
    assert [item["title"] for item in chapters] == ["序章", "第一章 初遇", "第二章 旧剑"]
    assert len(chapters) == 3


def test_import_txt_rejects_non_txt_and_blank_files(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "格式校验")
    pid = project["projectId"]
    for key, filename, content in [
        ("bad-ext", "设定.docx", "正文"),
        ("blank", "空.txt", "   \n"),
    ]:
        response = client.post(
            f"/api/v1/projects/{pid}/imports/txt",
            headers={**headers, "Idempotency-Key": key},
            json={"filename": filename, "content": content},
        )
        assert response.status_code == 422, response.text
    chapters = client.get(f"/api/v1/projects/{pid}/chapters", headers=headers).json()["data"]
    assert chapters == []
