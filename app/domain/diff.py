"""Read-only paragraph, Chinese-sentence, and Unicode inline diff rules."""

from difflib import SequenceMatcher

from app.domain.summary import split_sentences
from app.domain.text import normalize_text
from app.models import (
    ComparisonStats,
    InlineDiff,
    ParagraphDiff,
    SentenceDiff,
)


def build_diff(left: str, right: str) -> tuple[list[ParagraphDiff], ComparisonStats]:
    """Compare normalized saved text without producing merge or adoption operations."""

    left_paragraphs = normalize_text(left).split("\n\n")
    right_paragraphs = normalize_text(right).split("\n\n")
    matcher = SequenceMatcher(a=left_paragraphs, b=right_paragraphs, autojunk=False)
    operations: list[ParagraphDiff] = []
    stats = ComparisonStats()
    for op, left_start, left_end, right_start, right_end in matcher.get_opcodes():
        operation = _paragraph_operation(
            op, left_paragraphs, right_paragraphs,
            left_start, left_end, right_start, right_end,
        )
        operations.append(operation)
        _accumulate(stats, op, left_end - left_start, right_end - right_start)
    return operations, stats


def _paragraph_operation(op, left, right, left_start, left_end, right_start, right_end):
    left_text = "\n\n".join(left[left_start:left_end])
    right_text = "\n\n".join(right[right_start:right_end])
    sentences = _sentence_diffs(left_text, right_text) if op == "replace" else []
    return ParagraphDiff(
        op=op, left_start=left_start, left_end=left_end,
        right_start=right_start, right_end=right_end,
        left_text=left_text, right_text=right_text, sentences=sentences,
    )


def _sentence_diffs(left: str, right: str) -> list[SentenceDiff]:
    left_sentences = split_sentences(left)
    right_sentences = split_sentences(right)
    matcher = SequenceMatcher(a=left_sentences, b=right_sentences, autojunk=False)
    result: list[SentenceDiff] = []
    for op, left_start, left_end, right_start, right_end in matcher.get_opcodes():
        left_text = "".join(left_sentences[left_start:left_end])
        right_text = "".join(right_sentences[right_start:right_end])
        inline = _inline_diffs(left_text, right_text) if op == "replace" else []
        result.append(SentenceDiff(
            op=op, left_start=left_start, left_end=left_end,
            right_start=right_start, right_end=right_end,
            left_text=left_text, right_text=right_text, inline=inline,
        ))
    return result


def _inline_diffs(left: str, right: str) -> list[InlineDiff]:
    matcher = SequenceMatcher(a=left, b=right, autojunk=False)
    return [
        InlineDiff(
            op=op, left_start=left_start, left_end=left_end,
            right_start=right_start, right_end=right_end,
            left_text=left[left_start:left_end], right_text=right[right_start:right_end],
        )
        for op, left_start, left_end, right_start, right_end in matcher.get_opcodes()
    ]


def _accumulate(stats: ComparisonStats, op: str, left_count: int, right_count: int) -> None:
    if op == "equal":
        stats.equal_paragraphs += left_count
    elif op == "insert":
        stats.added_paragraphs += right_count
    elif op == "delete":
        stats.deleted_paragraphs += left_count
    else:
        stats.changed_paragraphs += max(left_count, right_count)
