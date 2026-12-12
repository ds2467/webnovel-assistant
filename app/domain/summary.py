"""Deterministic local TextRank extraction for Chinese chapter summaries."""

import math
import re

from app.domain.search import search_tokens
from app.domain.text import normalize_text


DAMPING_FACTOR = 0.85
MAX_ITERATIONS = 40
CONVERGENCE_TOLERANCE = 1e-6
SENTENCE_SPLIT_PATTERN = re.compile(r"(?<=[。！？!?；;])|\n+")
STOP_TOKENS = {
    "的", "了", "和", "与", "在", "是", "都", "也", "又", "着", "把", "被",
    "让", "从", "到", "有", "就", "我", "你", "他", "她", "它", "们",
}


def extract_summary(body: str, max_sentences: int, max_chars: int) -> str:
    """Rank sentence similarity locally and preserve source order in the extract."""

    sentences = split_sentences(body)
    if not sentences:
        raise ValueError("Cannot summarize empty text")
    if len(sentences) <= max_sentences:
        return _limit_chars("".join(sentences), max_chars)
    token_sets = [
        {token for token in search_tokens(sentence) if token not in STOP_TOKENS}
        for sentence in sentences
    ]
    weights = _similarity_graph(token_sets)
    scores = _text_rank(weights)
    selected = sorted(sorted(range(len(sentences)), key=lambda i: (-scores[i], i))[:max_sentences])
    return _limit_chars("".join(sentences[index] for index in selected), max_chars)


def split_sentences(body: str) -> list[str]:
    """Split normalized Chinese prose without decoding or executing Markdown."""

    normalized = normalize_text(body).strip()
    return [part.strip() for part in SENTENCE_SPLIT_PATTERN.split(normalized) if part.strip()]


def _similarity_graph(token_sets: list[set[str]]) -> list[list[float]]:
    size = len(token_sets)
    weights = [[0.0] * size for _ in range(size)]
    for left in range(size):
        for right in range(left + 1, size):
            similarity = _similarity(token_sets[left], token_sets[right])
            weights[left][right] = similarity
            weights[right][left] = similarity
    return weights


def _similarity(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    denominator = math.log(len(left) + 1) + math.log(len(right) + 1)
    return len(left & right) / denominator if denominator else 0.0


def _text_rank(weights: list[list[float]]) -> list[float]:
    size = len(weights)
    scores = [1.0 / size] * size
    outgoing = [sum(row) for row in weights]
    for _ in range(MAX_ITERATIONS):
        updated = [(1.0 - DAMPING_FACTOR) / size] * size
        for source in range(size):
            if not outgoing[source]:
                continue
            for target in range(size):
                updated[target] += (
                    DAMPING_FACTOR * scores[source] * weights[source][target] / outgoing[source]
                )
        difference = sum(abs(updated[index] - scores[index]) for index in range(size))
        scores = updated
        if difference < CONVERGENCE_TOLERANCE:
            break
    return scores


def _limit_chars(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars - 1].rstrip() + "…"
