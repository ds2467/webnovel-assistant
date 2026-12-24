"""Pure text-range provenance operations for human and unknown S0 edits."""

from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from app.domain.text import body_hash, count_words, normalize_text
from app.models import (
    ProvenanceOperation,
    ProvenanceSpan,
    TextOperation,
)


Origin = Literal["human", "ai", "ai-edited", "unknown"]


@dataclass(frozen=True)
class EditResult:
    body: str
    spans: list[ProvenanceSpan]


def initial_spans(body: str, origin: Origin = "human") -> list[ProvenanceSpan]:
    """Create one full-coverage span for the first non-blank body."""

    body = normalize_text(body)
    if not body.strip():
        return []
    return [_new_span(0, len(body), origin, body)]


def unknown_spans(body: str) -> list[ProvenanceSpan]:
    """Mark externally changed text as unknown instead of human."""

    return initial_spans(body, "unknown")


def apply_edit(
    body: str,
    spans: list[ProvenanceSpan],
    text_operations: list[TextOperation],
    provenance_operations: list[ProvenanceOperation],
) -> EditResult:
    """Apply sequential text edits and relocate source ranges atomically."""

    current_body = normalize_text(body)
    current_spans = list(spans)
    validate_spans(current_body, current_spans)
    if len(text_operations) != len(provenance_operations):
        raise ValueError("Text and provenance operation counts must match")

    for text_operation, provenance in zip(text_operations, provenance_operations, strict=True):
        replacement = normalize_text(text_operation.text)
        _validate_operation(text_operation, provenance, replacement, len(current_body))
        new_body = (
            current_body[: text_operation.start]
            + replacement
            + current_body[text_operation.end :]
        )
        current_spans = _replace_spans(
            current_spans,
            text_operation.start,
            text_operation.end,
            replacement,
            provenance.origin,
            current_body,
            new_body,
        )
        current_body = new_body
        validate_spans(current_body, current_spans)
    return EditResult(current_body, current_spans)


def validate_spans(body: str, spans: list[ProvenanceSpan]) -> None:
    """Require complete, ordered, non-overlapping coverage for non-blank text."""

    if not body.strip():
        if spans:
            raise ValueError("Invalid provenance coverage for a blank body")
        return
    if not spans or spans[0].start_offset != 0 or spans[-1].end_offset != len(body):
        raise ValueError("Invalid provenance coverage: non-blank body must be fully covered")
    previous_end = 0
    for span in spans:
        if span.start_offset != previous_end or span.end_offset > len(body):
            raise ValueError("Invalid provenance coverage: overlap, gap, or out-of-range span")
        previous_end = span.end_offset


def _validate_operation(
    text_operation: TextOperation,
    provenance: ProvenanceOperation,
    replacement: str,
    body_length: int,
) -> None:
    if text_operation.end > body_length:
        raise ValueError("Text operation exceeds the current body")
    expected_new_end = text_operation.start + len(replacement)
    if (
        provenance.start != text_operation.start
        or provenance.end != text_operation.end
        or provenance.new_end != expected_new_end
    ):
        raise ValueError("Provenance operation does not match the text operation")


def _replace_spans(
    spans: list[ProvenanceSpan],
    start: int,
    end: int,
    replacement: str,
    origin: Origin,
    old_body: str,
    new_body: str,
) -> list[ProvenanceSpan]:
    if start == end:
        return _insert_span(spans, start, replacement, origin, new_body)
    return _replace_range(spans, start, end, replacement, origin, new_body)


def _insert_span(
    spans: list[ProvenanceSpan],
    position: int,
    replacement: str,
    origin: Origin,
    new_body: str,
) -> list[ProvenanceSpan]:
    result = []
    for span in spans:
        if span.end_offset <= position:
            result.append(span)
        elif span.start_offset >= position:
            result.append(_shift(span, len(replacement)))
        else:
            result.extend(_split_for_insert(span, position, len(replacement), new_body))
    if replacement:
        result.append(_new_span(position, position + len(replacement), origin, new_body))
    return _normalize_spans(result, new_body)


def _replace_range(
    spans: list[ProvenanceSpan],
    start: int,
    end: int,
    replacement: str,
    origin: Origin,
    new_body: str,
) -> list[ProvenanceSpan]:
    result = []
    delta = len(replacement) - (end - start)
    for span in spans:
        if span.end_offset <= start:
            result.append(span)
        elif span.start_offset >= end:
            result.append(_shift(span, delta))
        else:
            result.extend(_remaining_edges(span, start, end, delta, new_body))
    if replacement:
        result.append(_new_span(start, start + len(replacement), origin, new_body))
    return _normalize_spans(result, new_body)


def _split_for_insert(
    span: ProvenanceSpan,
    position: int,
    inserted_length: int,
    new_body: str,
) -> list[ProvenanceSpan]:
    left = _new_span(span.start_offset, position, span.origin, new_body, span)
    right = _new_span(
        position + inserted_length,
        span.end_offset + inserted_length,
        span.origin,
        new_body,
        span,
    )
    return [left, right]


def _remaining_edges(
    span: ProvenanceSpan,
    start: int,
    end: int,
    delta: int,
    new_body: str,
) -> list[ProvenanceSpan]:
    result = []
    if span.start_offset < start:
        result.append(_new_span(span.start_offset, start, span.origin, new_body, span))
    if span.end_offset > end:
        suffix_start = end + delta
        result.append(
            _new_span(suffix_start, span.end_offset + delta, span.origin, new_body, span)
        )
    return result


def _normalize_spans(
    spans: list[ProvenanceSpan],
    new_body: str,
) -> list[ProvenanceSpan]:
    ordered = sorted(spans, key=lambda span: (span.start_offset, span.end_offset))
    merged = []
    for span in ordered:
        if merged and merged[-1].origin == span.origin and merged[-1].end_offset == span.start_offset:
            previous = merged.pop()
            span = _new_span(
                previous.start_offset,
                span.end_offset,
                previous.origin,
                new_body,
                previous,
            )
        merged.append(span)
    return merged


def _shift(span: ProvenanceSpan, delta: int) -> ProvenanceSpan:
    return span.model_copy(
        update={
            "start_offset": span.start_offset + delta,
            "end_offset": span.end_offset + delta,
        }
    )


def _new_span(
    start: int,
    end: int,
    origin: Origin,
    body: str,
    parent: ProvenanceSpan | None = None,
) -> ProvenanceSpan:
    text = body[start:end] if end <= len(body) else ""
    return ProvenanceSpan(
        span_id=parent.span_id if parent and start == parent.start_offset else f"s-{uuid4().hex}",
        start_offset=start,
        end_offset=end,
        text_hash=body_hash(text),
        origin=origin,
        candidate_id=parent.candidate_id if parent else None,
        adopted_text=parent.adopted_text if parent else None,
        adopted_text_hash=parent.adopted_text_hash if parent else None,
        edit_ratio=parent.edit_ratio if parent else 0,
        word_count=count_words(text),
    )
