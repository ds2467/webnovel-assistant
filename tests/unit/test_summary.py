"""Unit tests for deterministic local TextRank extraction."""

import pytest

from app.domain.summary import extract_summary, split_sentences


def test_split_sentences_chinese_punctuation_and_lines():
    assert split_sentences("林岚醒来。雾都下雨！\n她推门？") == ["林岚醒来。", "雾都下雨！", "她推门？"]


def test_extract_summary_is_deterministic_and_respects_sentence_limit():
    body = "林岚抵达雾都。雾都的钟楼敲响。林岚寻找失踪的父亲。城外出现新的敌人。"
    first = extract_summary(body, max_sentences=2, max_chars=200)
    second = extract_summary(body, max_sentences=2, max_chars=200)
    assert first == second
    assert len(split_sentences(first)) == 2


def test_extract_summary_short_input_preserves_text():
    assert extract_summary("唯一一句。", 3, 200) == "唯一一句。"


def test_extract_summary_char_limit_is_unicode_safe():
    result = extract_summary("😀" * 100 + "。", 1, 40)
    assert len(result) <= 40
    assert result.endswith("…")


def test_extract_summary_empty_input_raises_value_error():
    with pytest.raises(ValueError):
        extract_summary(" \n", 3, 200)
