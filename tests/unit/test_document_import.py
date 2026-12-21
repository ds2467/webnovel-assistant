"""TXT / Markdown / DOCX import parser tests (P1-12)."""

import base64
import io
import xml.sax.saxutils as saxutils
import zipfile

import pytest

from app.domain.txt_import import (
    PREFACE_TITLE,
    parse_document,
    parse_docx_chapters,
    parse_markdown_chapters,
)
from app.models import BusinessRuleError


def make_docx(paragraphs: list[tuple[str, str]]) -> bytes:
    body = []
    for text, style in paragraphs:
        style_xml = f'<w:pPr><w:pStyle w:val="{saxutils.escape(style)}"/></w:pPr>' if style else ""
        body.append(
            f"<w:p>{style_xml}<w:r><w:t>{saxutils.escape(text)}</w:t></w:r></w:p>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(body)}</w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


def test_markdown_splits_by_headings_and_skips_book_title():
    content = (
        "# 雪中行\n\n"
        "## 第一章 初遇\n风雪夜里，他推开了客栈的门。\n\n"
        "## 第二章 旧剑\n掌柜打量着他手里的旧剑。\n"
    )
    preview = parse_document("雪中行.md", content=content)
    assert preview.format == "markdown"
    assert [item.title for item in preview.chapters] == ["第一章 初遇", "第二章 旧剑"]
    assert preview.chapters[0].body == "风雪夜里，他推开了客栈的门。"


def test_markdown_keeps_preface_and_handles_no_headings():
    with_preface = parse_document(
        "旧梦.md", content="序言一段。\n\n## 第一章\n正文。\n"
    )
    assert [item.title for item in with_preface.chapters] == [PREFACE_TITLE, "第一章"]

    no_headings = parse_markdown_chapters("旧梦.markdown", "只有正文。\n第二段。")
    assert len(no_headings) == 1
    assert no_headings[0].title == "旧梦"
    assert no_headings[0].body == "只有正文。\n第二段。"


def test_docx_parses_styled_and_plain_chapter_headings():
    raw = make_docx([
        ("第一章 初遇", "Heading1"),
        ("风雪夜里，他推开了客栈的门。", ""),
        ("第二章 旧剑", ""),
        ("掌柜打量着他手里的旧剑。", ""),
    ])
    doc = parse_document(
        "旧梦.docx", content_base64=base64.b64encode(raw).decode("ascii")
    )
    assert doc.format == "docx"
    assert [item.title for item in doc.chapters] == ["第一章 初遇", "第二章 旧剑"]
    assert doc.chapters[1].body == "掌柜打量着他手里的旧剑。"


def test_docx_rejects_invalid_payloads_and_missing_document_xml():
    with pytest.raises(BusinessRuleError, match="base64"):
        parse_document("坏.docx", content_base64="not-base64!!!")
    with pytest.raises(BusinessRuleError, match="DOCX"):
        parse_docx_chapters("坏.docx", b"not a zip")
    empty_zip = io.BytesIO()
    with zipfile.ZipFile(empty_zip, "w") as archive:
        archive.writestr("word/other.xml", "<x/>")
    with pytest.raises(BusinessRuleError, match="document.xml"):
        parse_docx_chapters("坏.docx", empty_zip.getvalue())


def test_parse_document_rejects_unsupported_or_mismatched_sources():
    with pytest.raises(BusinessRuleError, match="仅支持导入"):
        parse_document("参考.pdf", content="正文")
    with pytest.raises(BusinessRuleError, match="base64"):
        parse_document("旧梦.docx", content="纯文本")
    with pytest.raises(BusinessRuleError, match="文本内容"):
        parse_document("旧梦.txt", content_base64="aGVsbG8=")
    with pytest.raises(BusinessRuleError, match="为空"):
        parse_document("空.md", content="  \n")