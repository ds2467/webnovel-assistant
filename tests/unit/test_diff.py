"""Unit tests for read-only Chinese and Unicode version diffs."""

from app.domain.diff import build_diff


def test_diff_chinese_sentence_has_inline_replacements():
    operations, stats = build_diff("林岚抵达雾都。", "林岚离开雾都。")
    replace = next(item for item in operations if item.op == "replace")
    inline = replace.sentences[0].inline
    changed = next(item for item in inline if item.op == "replace")
    assert changed.left_text == "抵达" and changed.right_text == "离开"
    assert stats.changed_paragraphs == 1


def test_diff_inline_offsets_use_unicode_code_points():
    operations, _ = build_diff("甲😀乙。", "甲😀丙。")
    changed = next(item for item in operations[0].sentences[0].inline if item.op == "replace")
    assert (changed.left_start, changed.left_end) == (2, 3)
    assert (changed.right_start, changed.right_end) == (2, 3)
    assert changed.left_text == "乙" and changed.right_text == "丙"


def test_diff_paragraph_stats_and_equal_content():
    operations, stats = build_diff("甲\n\n乙", "甲\n\n乙\n\n丙")
    assert [item.op for item in operations] == ["equal", "insert"]
    assert stats.equal_paragraphs == 2
    assert stats.added_paragraphs == 1


def test_diff_same_text_has_no_changes():
    operations, stats = build_diff("相同😀", "相同😀")
    assert all(item.op == "equal" for item in operations)
    assert stats.changed_paragraphs == 0
