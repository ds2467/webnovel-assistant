"""TXT book import parser: TXT-only validation and predictable chapter splitting."""

import pytest

from app.domain.txt_import import (
    MAX_TXT_CHAPTERS,
    PREFACE_TITLE,
    parse_txt_chapters,
)
from app.models import BusinessRuleError


def test_parse_txt_splits_by_chapter_heading_and_keeps_preface():
    content = (
        "\ufeff雪落青冥，山门未开。\r\n\r\n"
        "第一章 初遇\r\n风雪夜里，他推开了客栈的门。\r\n\r\n"
        "第二章 旧剑\n掌柜打量着他手里的旧剑。\n"
    )
    chapters = parse_txt_chapters("雪中行.txt", content)
    assert [item.title for item in chapters] == [PREFACE_TITLE, "第一章 初遇", "第二章 旧剑"]
    assert chapters[0].body == "雪落青冥，山门未开。"
    assert chapters[1].body == "风雪夜里，他推开了客栈的门。"
    assert chapters[2].body == "掌柜打量着他手里的旧剑。"


def test_parse_txt_without_headings_uses_filename_as_single_chapter():
    chapters = parse_txt_chapters("旧梦.txt", "只有一段正文。\n第二段。\n")
    assert len(chapters) == 1
    assert chapters[0].title == "旧梦"
    assert chapters[0].body == "只有一段正文。\n第二段。"


def test_parse_txt_sentence_starting_with_chapter_word_stays_in_body():
    content = "第一章 开端\n第一章写得很糟，他想。\n第二章 转折\n他继续往下读。\n"
    chapters = parse_txt_chapters("书.txt", content)
    assert [item.title for item in chapters] == ["第一章 开端", "第二章 转折"]
    assert "第一章写得很糟，他想。" in chapters[0].body


def test_parse_txt_rejects_non_txt_blank_and_oversized_inputs():
    with pytest.raises(BusinessRuleError, match="TXT"):
        parse_txt_chapters("树状图.md", "正文")
    with pytest.raises(BusinessRuleError, match="为空"):
        parse_txt_chapters("空.txt", " \n\r\n")
    with pytest.raises(BusinessRuleError, match="上限"):
        parse_txt_chapters("空.txt", "字" * 2_000_001)
    too_many = "\n".join(f"第{i}章 标题\n正文。" for i in range(1, MAX_TXT_CHAPTERS + 2))
    with pytest.raises(BusinessRuleError, match="章上限"):
        parse_txt_chapters("太多.txt", too_many)
