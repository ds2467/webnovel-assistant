"""P0-2 domain: deterministic compliance checks and idempotent formatting."""

from app.domain.compliance import check_text
from app.domain.formatting import format_manuscript


def _categories(text: str) -> set[str]:
    return {issue.category for issue in check_text(text)}


def test_risk_terms_typos_and_repetition_are_reported_with_spans():
    text = "他即然说要加微信，的的确确吓人。"
    issues = check_text(text)
    by_category = {}
    for issue in issues:
        by_category.setdefault(issue.category, []).append(issue)
    assert any("加微信" in issue.message and issue.severity == "high" for issue in by_category["risk"])
    risk = by_category["risk"][0]
    assert text[risk.start:risk.end] == "加微信"
    assert any("即然" in issue.message and issue.suggestion == "既然" for issue in by_category["typo"])
    assert any("的的" in issue.message for issue in by_category["repetition"])


def test_punctuation_rules():
    text = "他说,好...真的吗！！！！“没关完"
    issues = check_text(text)
    messages = [issue.message for issue in issues]
    assert any("半角标点「,」" in message for message in messages)
    assert any("省略号" in message for message in messages)
    assert any("感叹号" in message for message in messages)
    assert any("双引号不成对" in message for message in messages)
    assert "punctuation" in _categories(text)


def test_paragraph_rules_and_clean_text():
    text = " 开头留空格。\n\n" + "一" * 810
    issues = check_text(text)
    paragraph_issues = [issue for issue in issues if issue.category == "paragraph"]
    assert any("半角空白开头" in issue.message for issue in paragraph_issues)
    assert any("段落偏长" in issue.message for issue in paragraph_issues)
    assert check_text("雨夜里，他推开了门。\n\n她抬起头。") == []
    assert check_text("   ") == []


def test_format_normalizes_punctuation_indent_and_is_idempotent():
    raw = "  第一段,他说:快了...  \r\n\r\n\r\n第二段!好?版本 3.14 保留.\r\n"
    formatted, total, changed = format_manuscript(raw)
    assert total == 2
    assert changed == 2
    lines = formatted.split("\n")
    assert lines[0] == "　　第一段，他说：快了……"
    assert lines[1] == "　　第二段！好？版本 3.14 保留。"
    again, total2, changed2 = format_manuscript(formatted)
    assert again == formatted
    assert total2 == 2 and changed2 == 0


def test_format_options_can_disable_indent_and_punctuation():
    raw = "甲,乙。\n\n丙"
    formatted, total, _ = format_manuscript(
        raw, indent=False, normalize_punctuation=False, collapse_blank_lines=False,
    )
    assert total == 2
    assert formatted == "甲,乙。\n\n丙"


def test_format_pairs_straight_quotes_in_chinese_text():
    formatted, _, _ = format_manuscript('他说"走吧"。')
    assert formatted == '　　他说“走吧”。'