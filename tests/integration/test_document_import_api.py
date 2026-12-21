"""P1-12: TXT / Markdown / DOCX import preview and persistence."""

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from tests.integration.test_chapters_api import open_project
from tests.unit.test_document_import import make_docx

MARKDOWN_BOOK = (
    "# 雪中行\n\n"
    "## 第一章 初遇\n风雪夜里，他推开了客栈的门。\n\n"
    "## 第二章 旧剑\n掌柜打量着他手里的旧剑。\n"
)
DOCX_BOOK = make_docx([
    ("第一章 初遇", "Heading1"),
    ("风雪夜里，他推开了客栈的门。", ""),
    ("第二章 旧剑", "Heading1"),
    ("掌柜打量着他手里的旧剑。", ""),
])


def test_preview_document_parses_markdown_and_docx_without_writing(
    client: TestClient, auth_headers: dict[str, str]
):
    markdown = client.post(
        "/api/v1/imports/preview",
        headers=auth_headers,
        json={"filename": "雪中行.md", "content": MARKDOWN_BOOK},
    )
    assert markdown.status_code == 200, markdown.text
    data = markdown.json()["data"]
    assert data["format"] == "markdown"
    assert data["chapterCount"] == 2
    assert [item["title"] for item in data["chapters"]] == ["第一章 初遇", "第二章 旧剑"]
    assert data["totalChars"] > 0
    assert "风雪夜里" in data["chapters"][0]["preview"]

    docx = client.post(
        "/api/v1/imports/preview",
        headers=auth_headers,
        json={
            "filename": "雪中行.docx",
            "contentBase64": base64.b64encode(DOCX_BOOK).decode("ascii"),
        },
    )
    assert docx.status_code == 200, docx.text
    assert docx.json()["data"]["format"] == "docx"
    assert docx.json()["data"]["chapterCount"] == 2


def test_import_document_persists_markdown_and_docx_chapters(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "文档导入")
    pid = project["projectId"]
    markdown = client.post(
        f"/api/v1/projects/{pid}/imports/document",
        headers={**headers, "Idempotency-Key": "md-1"},
        json={"filename": "雪中行.md", "content": MARKDOWN_BOOK},
    )
    assert markdown.status_code == 201, markdown.text
    assert markdown.json()["data"]["chapterCount"] == 2

    retry = client.post(
        f"/api/v1/projects/{pid}/imports/document",
        headers={**headers, "Idempotency-Key": "md-1"},
        json={"filename": "雪中行.md", "content": MARKDOWN_BOOK},
    )
    assert retry.status_code == 201
    assert retry.json()["data"] == markdown.json()["data"]

    docx = client.post(
        f"/api/v1/projects/{pid}/imports/document",
        headers={**headers, "Idempotency-Key": "docx-1"},
        json={
            "filename": "雪中行.docx",
            "contentBase64": base64.b64encode(DOCX_BOOK).decode("ascii"),
        },
    )
    assert docx.status_code == 201, docx.text
    assert docx.json()["data"]["chapterCount"] == 2

    chapters = client.get(f"/api/v1/projects/{pid}/chapters", headers=headers).json()["data"]
    assert [item["title"] for item in chapters] == [
        "第一章 初遇", "第二章 旧剑", "第一章 初遇", "第二章 旧剑",
    ]
    assert [item["order"] for item in chapters] == [1, 2, 3, 4]


def test_import_document_rejects_unsupported_or_corrupted_files(
    client: TestClient, auth_headers: dict[str, str], tmp_path: Path
):
    project, headers = open_project(client, auth_headers, tmp_path / "格式校验")
    pid = project["projectId"]
    cases = [
        ("pdf", {"filename": "参考.pdf", "content": "正文"}),
        ("docx-text", {"filename": "旧梦.docx", "content": "正文"}),
        ("docx-bad-b64", {"filename": "旧梦.docx", "contentBase64": "!!!"}),
        ("md-blank", {"filename": "空.md", "content": "  \n"}),
    ]
    for key, body in cases:
        response = client.post(
            f"/api/v1/projects/{pid}/imports/document",
            headers={**headers, "Idempotency-Key": key},
            json=body,
        )
        assert response.status_code == 422, response.text
    assert client.get(f"/api/v1/projects/{pid}/chapters", headers=headers).json()["data"] == []