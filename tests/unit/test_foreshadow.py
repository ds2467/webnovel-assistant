"""Unit tests for reversible foreshadow Markdown-table serialization."""

import pytest

from app.domain.foreshadow import parse_ledger, planted_paragraph, serialize_ledger
from app.models import ForeshadowEntry


def entry(entry_id="f-1234567890ab"):
    return ForeshadowEntry(
        id=entry_id, type="物品", planted_chapter_id="c-1", planted_excerpt="旧钥匙|铭文",
        entity_refs=["s-key"], expected_volume="卷一", expected_chapter_start=1,
        expected_chapter_end=2, importance="高", notes="第一行\n第二行<br>😀",
    )


def test_ledger_roundtrip_preserves_pipe_newline_html_and_emoji():
    parsed = parse_ledger(serialize_ledger([entry()]))
    assert parsed == [entry()]


def test_ledger_duplicate_stable_id_is_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        parse_ledger(serialize_ledger([entry(), entry()]))


def test_ledger_invalid_table_is_rejected():
    with pytest.raises(ValueError):
        parse_ledger("not a ledger")


def test_planted_paragraph_uses_normalized_unicode_text():
    assert planted_paragraph("第一段\r\n\r\n第二把旧钥匙😀", "旧钥匙") == 1
    assert planted_paragraph("第一段\n\n第二段", "跨段") is None
