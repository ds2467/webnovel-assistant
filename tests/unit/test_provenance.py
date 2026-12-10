import pytest

from app.domain.provenance import (
    apply_edit,
    initial_spans,
    unknown_spans,
    validate_spans,
)
from app.models import ProvenanceOperation, TextOperation


def operation(start: int, end: int, text: str, origin: str = "human"):
    text_operation = TextOperation(start=start, end=end, text=text)
    provenance = ProvenanceOperation(
        origin=origin,
        start=start,
        end=end,
        new_end=start + len(text),
    )
    return text_operation, provenance


def test_initial_spans_human_body_returns_full_coverage():
    spans = initial_spans("甲乙", "human")

    assert len(spans) == 1
    assert spans[0].origin == "human"
    assert spans[0].start_offset == 0
    assert spans[0].end_offset == 2
    assert spans[0].word_count == 2


def test_apply_edit_insert_unknown_text_returns_split_sources():
    text_operation, provenance = operation(1, 1, "外部", "unknown")

    result = apply_edit("甲乙", initial_spans("甲乙"), [text_operation], [provenance])

    assert result.body == "甲外部乙"
    assert [span.origin for span in result.spans] == ["human", "unknown", "human"]
    validate_spans(result.body, result.spans)


def test_apply_edit_delete_all_returns_empty_spans():
    text_operation, provenance = operation(0, 2, "")

    result = apply_edit("甲乙", initial_spans("甲乙"), [text_operation], [provenance])

    assert result.body == ""
    assert result.spans == []


def test_validate_spans_overlap_raises_value_error():
    spans = initial_spans("甲乙")
    overlapping = [spans[0], spans[0].model_copy(update={"span_id": "other"})]

    with pytest.raises(ValueError, match="coverage"):
        validate_spans("甲乙", overlapping)


def test_unknown_spans_external_body_returns_unknown_source():
    spans = unknown_spans("外部修改")

    assert len(spans) == 1
    assert spans[0].origin == "unknown"
