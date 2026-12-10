from pathlib import Path

import pytest

from app.domain.text import (
    content_hash,
    count_words,
    file_hash,
    normalize_text,
    split_frontmatter,
)


def test_content_hash_frontmatter_change_returns_same_hash():
    first = "---\nid: c-0001\ncontentHash: old\n---\n正文。\n"
    second = "---\nid: c-0001\ncontentHash: new\n---\n正文。\n"

    assert content_hash(first) == content_hash(second)


def test_file_hash_crlf_and_lf_returns_different_hash(tmp_path: Path):
    crlf_path = tmp_path / "crlf.md"
    lf_path = tmp_path / "lf.md"
    crlf_path.write_bytes(b"first\r\nsecond\r\n")
    lf_path.write_bytes(b"first\nsecond\n")

    assert file_hash(crlf_path) != file_hash(lf_path)


def test_word_count_mixed_chinese_and_english_returns_expected_count():
    assert count_words("你好，world！中文 test-case") == 6


def test_split_frontmatter_invalid_structure_raises_value_error():
    with pytest.raises(ValueError, match="frontmatter"):
        split_frontmatter("---\nid: c-0001\n正文")


def test_normalize_text_windows_newlines_returns_lf():
    assert normalize_text("甲\r\n乙\r丙") == "甲\n乙\n丙"
