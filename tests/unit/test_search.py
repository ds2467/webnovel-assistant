"""Unit tests for Chinese search tokenization and name matching."""

from app.domain.search import match_name_entries, search_tokens, snippet_for


def test_search_tokens_chinese_generates_unigrams_and_bigrams():
    tokens = search_tokens("林岚在雾都醒来")
    assert "林岚" in tokens
    assert "雾都" in tokens
    assert "林" in tokens


def test_search_tokens_english_is_case_insensitive_and_deduplicated():
    assert search_tokens("Alpha alpha beta") == ["alpha", "beta"]


def test_snippet_for_unicode_preserves_emoji_and_marks_truncation():
    result = snippet_for("前文😀" * 30 + "雾都" + "后文" * 30, "雾都", radius=20)
    assert "雾都" in result
    assert "😀" in result
    assert result.startswith("…") and result.endswith("…")


def test_match_name_entries_aliases_counts_and_sorts():
    entries = [
        {"id": "s-a", "type": "character", "name": "林岚", "aliases": ["岚子"]},
        {"id": "s-b", "type": "worldview", "name": "雾都", "aliases": ["雾港"]},
    ]
    matches = match_name_entries(entries, "林岚与岚子进入雾都，林岚驻足。")
    assert matches[0].setting_id == "s-a"
    assert matches[0].count == 3
    assert matches[0].matched_terms == ["林岚", "岚子"]
    assert matches[1].setting_id == "s-b"


def test_match_name_entries_regex_characters_are_literal():
    entries = [{"id": "s-a", "type": "rule", "name": "A+B", "aliases": []}]
    assert match_name_entries(entries, "A+B")[0].count == 1
    assert match_name_entries(entries, "AAAB") == []
