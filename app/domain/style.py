"""Deterministic, local-only style statistics over author-curated samples.

No model call, no semantic judgment: every number here is a reproducible
function of the saved sample text. A10 only measures; A11 will later bind these
parameters and banned terms to a candidate draft.
"""

import re
from statistics import median

from app.domain.text import body_hash, count_words
from app.models import (
    STYLE_CORPUS_MIN_WORDS,
    STYLE_CORPUS_READY_WORDS,
    STYLE_SAMPLE_MIN,
    STYLE_SAMPLE_READY,
    BannedHit,
    BannedTerm,
    StyleParameters,
    StyleReadiness,
    StyleSample,
)


_SENTENCE_END = re.compile(r"[。！？!?；;…]+|\.{1,}(?=\s|$)")
_DIALOGUE_SPAN = re.compile(r"[「『“\"'](.*?)[」』”\"']", re.DOTALL)
_EXCLAMATION = re.compile(r"[!！]")
_ELLIPSIS = re.compile(r"…+|\.{3,}")


def style_source_hash(samples: list[StyleSample]) -> str:
    """Stable digest over ordered (id, text_hash) pairs for A11 provenance."""

    ordered = sorted((item.sample_id, item.text_hash) for item in samples)
    payload = "|".join(f"{sid}:{th}" for sid, th in ordered)
    return body_hash(payload)


def split_sentences(text: str) -> list[str]:
    """Split prose into non-empty sentences at CJK/ASCII sentence boundaries."""

    pieces = _SENTENCE_END.split(text)
    return [piece.strip() for piece in pieces if piece.strip()]


def compute_parameters(
    samples: list[StyleSample], source_hash: str
) -> StyleParameters:
    """Derive sentence-shape metrics from sample text; empty samples yield zeros."""

    total_words = sum(item.word_count for item in samples)
    sentence_lengths: list[int] = []
    dialogue_words = 0
    exclamation_count = 0
    ellipsis_count = 0
    paragraph_lengths: list[int] = []

    for item in samples:
        text = item.text
        sentence_lengths.extend(
            count_words(sentence) for sentence in split_sentences(text)
        )
        for match in _DIALOGUE_SPAN.finditer(text):
            dialogue_words += count_words(match.group(1))
        exclamation_count += len(_EXCLAMATION.findall(text))
        ellipsis_count += len(_ELLIPSIS.findall(text))
        for paragraph in (part.strip() for part in re.split(r"\n\s*\n", text)):
            if paragraph:
                paragraph_lengths.append(count_words(paragraph))

    avg_sentence = _mean(sentence_lengths)
    avg_paragraph = _mean(paragraph_lengths)
    per_1k = 1000.0 / total_words if total_words > 0 else 0.0
    return StyleParameters(
        sample_count=len(samples),
        total_sample_words=total_words,
        avg_sentence_chars=round(avg_sentence, 2),
        median_sentence_chars=round(float(median(sentence_lengths)), 2) if sentence_lengths else 0.0,
        dialogue_ratio=round(min(dialogue_words / total_words, 1.0), 4) if total_words else 0.0,
        avg_paragraph_chars=round(avg_paragraph, 2),
        exclamation_per_1k=round(exclamation_count * per_1k, 2),
        ellipsis_per_1k=round(ellipsis_count * per_1k, 2),
        source_hash=source_hash,
    )


def build_readiness(sample_count: int, corpus_words: int) -> StyleReadiness:
    """Gate derived parameters until both samples and manuscript reach a threshold."""

    missing: list[str] = []
    if sample_count < STYLE_SAMPLE_READY:
        missing.append("风格样本")
    if corpus_words < STYLE_CORPUS_READY_WORDS:
        missing.append("真实正文")

    provisional = (
        sample_count >= STYLE_SAMPLE_MIN and corpus_words >= STYLE_CORPUS_MIN_WORDS
    )
    ready = sample_count >= STYLE_SAMPLE_READY and corpus_words >= STYLE_CORPUS_READY_WORDS
    if ready:
        level = "ready"
        note = "样本与正文规模充足，参数可作为草稿生成的风格约束。"
    elif provisional:
        level = "provisional"
        note = "已有初步画像，参数仅供参考；继续积累样本后再用于生成。"
    else:
        level = "insufficient"
        note = "依据不足，参数仅供参考，暂不建议据此生成草稿。"

    return StyleReadiness(
        level=level,
        ready=ready,
        sample_count=sample_count,
        corpus_words=corpus_words,
        min_samples=STYLE_SAMPLE_READY,
        min_corpus_words=STYLE_CORPUS_READY_WORDS,
        missing=missing,
        note=note,
    )


def find_banned_hits(text: str, banned: list[BannedTerm]) -> list[BannedHit]:
    """Locate every non-overlapping occurrence of each banned term in text."""

    hits: list[BannedHit] = []
    for term in banned:
        word = term.term.strip()
        if not word:
            continue
        start = 0
        while True:
            found = text.find(word, start)
            if found < 0:
                break
            end = found + len(word)
            snippet = text[max(0, found - 6):min(len(text), end + 6)]
            hits.append(BannedHit(
                term_id=term.term_id,
                term=word,
                start=found,
                end=end,
                excerpt=snippet,
            ))
            start = end
    return sorted(hits, key=lambda hit: (hit.start, hit.term))


def _mean(values: list[int]) -> float:
    return sum(values) / len(values) if values else 0.0
