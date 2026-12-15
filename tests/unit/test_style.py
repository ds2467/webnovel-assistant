"""Unit tests for deterministic style statistics and the readiness gate."""

from datetime import datetime, timezone

from app.domain.style import (
    build_readiness,
    compute_parameters,
    find_banned_hits,
    split_sentences,
    style_source_hash,
)
from app.models import BannedTerm, StyleSample


def sample(text: str, sid: str = "st-000000000001", words: int | None = None) -> StyleSample:
    return StyleSample(
        sample_id=sid,
        label="样本",
        text=text,
        source_chapter_id=None,
        word_count=len(text) if words is None else words,
        text_hash="a" * 64,
        created_at=datetime.now(timezone.utc),
    )


def test_split_sentences_handles_cjk_and_ascii_boundaries():
    parts = split_sentences("他握紧剑。你走！为何？算了;really done.  next")
    assert parts == ["他握紧剑", "你走", "为何", "算了", "really done", "next"]


def test_parameters_are_deterministic_and_bounded():
    first = compute_parameters([sample("他走。「你走。」她喊！这雪……真大。")], "f" * 64)
    second = compute_parameters([sample("他走。「你走。」她喊！这雪……真大。")], "f" * 64)
    assert first.model_dump() == second.model_dump()
    assert 0 <= first.dialogue_ratio <= 1
    assert first.avg_sentence_chars > 0
    assert first.exclamation_per_1k > 0
    assert first.ellipsis_per_1k > 0


def test_empty_samples_produce_zero_parameters():
    params = compute_parameters([], "f" * 64)
    assert params.sample_count == 0
    assert params.total_sample_words == 0
    assert params.avg_sentence_chars == 0
    assert params.dialogue_ratio == 0


def test_source_hash_depends_on_sample_identity():
    a = style_source_hash([sample("甲", "st-000000000001")])
    b = style_source_hash([sample("甲", "st-000000000002")])
    c = style_source_hash([sample("乙", "st-000000000001")])
    assert a != b  # id changes
    assert a == c  # id/text_hash decide, not body text here


def test_readiness_three_levels_follow_both_thresholds():
    assert build_readiness(2, 1000).level == "insufficient"
    assert build_readiness(2, 1000).ready is False
    assert build_readiness(5, 100_000).level == "provisional"
    assert build_readiness(5, 100_000).ready is False
    assert build_readiness(10, 200_000).level == "ready"
    assert build_readiness(10, 200_000).ready is True
    assert build_readiness(10, 200_000).missing == []


def test_readiness_reports_missing_categories():
    gate = build_readiness(10, 1000)
    assert gate.missing == ["真实正文"]
    gate = build_readiness(2, 200_000)
    assert gate.missing == ["风格样本"]


def test_banned_hits_are_non_overlapping_and_sorted():
    banned = [
        BannedTerm(term_id="bt-000000000001", term="突然", note="", created_at=datetime.now(timezone.utc)),
        BannedTerm(term_id="bt-000000000002", term="这时", note="", created_at=datetime.now(timezone.utc)),
    ]
    hits = find_banned_hits("这时他突然站起，突然又坐下。", banned)
    assert [hit.term for hit in hits] == ["这时", "突然", "突然"]
    assert hits == sorted(hits, key=lambda hit: hit.start)
    assert all(hit.start < hit.end for hit in hits)
    assert all(hit.excerpt for hit in hits)


def test_banned_hits_skip_blank_terms():
    banned = [BannedTerm(term_id="bt-000000000001", term="  ", note="", created_at=datetime.now(timezone.utc))]
    assert find_banned_hits("任意文本", banned) == []
