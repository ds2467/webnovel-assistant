"""Unit tests for the shared prompt-template instruction composer (P1-10)."""

from app.domain.creative_brief import MAX_BRIEF_CHARS, compose_prompt_instruction


def test_without_template_returns_stripped_instruction_unchanged():
    assert compose_prompt_instruction("  收住情绪  ") == "收住情绪"
    assert compose_prompt_instruction("  收住情绪  ", "只有标题", "   ") == "收住情绪"
    assert compose_prompt_instruction("", "", "") == ""


def test_template_only_renders_header_and_content():
    composed = compose_prompt_instruction("", "续写模板", "保留雨声意象，收束情绪。")
    assert composed == "请参考提示词模板《续写模板》：\n保留雨声意象，收束情绪。"

    untitled = compose_prompt_instruction("", "", "只用内容")
    assert untitled == "请参考提示词模板：\n只用内容"


def test_template_and_instruction_are_both_included():
    composed = compose_prompt_instruction("少用形容词", "去味模板", "删掉空洞比喻")
    assert "请参考提示词模板《去味模板》" in composed
    assert "删掉空洞比喻" in composed
    assert "作者补充要求：少用形容词" in composed


def test_composed_instruction_is_bounded():
    composed = compose_prompt_instruction("要求", "标题", "长" * (MAX_BRIEF_CHARS + 500))
    assert len(composed) == MAX_BRIEF_CHARS