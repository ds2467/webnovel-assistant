"""Pure text rules for proposing and adopting chapter candidates."""

from uuid import uuid4

from app.domain.provenance import Origin, initial_spans, validate_spans
from app.domain.text import body_hash, count_words, normalize_text
from app.models import ProvenanceSpan


ADOPT_CONFIRMATION = "确认采纳"
ROLLBACK_CONFIRMATION = "确认回滚"
APPEND_SEPARATOR = "\n\n"


def candidate_origin(source: str) -> Origin:
    """Manual pastes count as human text; future model output is marked ``ai``."""

    return "ai" if source == "ai" else "human"


def clean_candidate_text(text: str) -> str:
    """Normalize newlines and trim outer whitespace without touching inner text."""

    return normalize_text(text).strip()


def build_adoption_body(
    current_body: str,
    current_spans: list[ProvenanceSpan],
    candidate_text: str,
    origin: Origin,
    candidate_id: str,
    mode: str,
) -> tuple[str, list[ProvenanceSpan]]:
    """Return the adopted body and full-coverage provenance spans for one mode.

    ``replace`` swaps the whole chapter for the candidate text. ``append`` adds
    the candidate after the existing text, keeping the old spans intact (or
    marking them ``unknown`` when an external edit outran the index).
    """

    current_body = normalize_text(current_body)
    text = normalize_text(candidate_text)
    if not text.strip():
        raise ValueError("Candidate text must not be blank")
    if mode == "replace":
        return text, _candidate_spans(text, origin, candidate_id)
    if mode != "append":
        raise ValueError("Unknown adoption mode")
    if not current_body.strip():
        return text, _candidate_spans(text, origin, candidate_id)
    try:
        validate_spans(current_body, current_spans)
        base_spans = list(current_spans)
    except ValueError:
        base_spans = initial_spans(current_body, "unknown")
    addition = APPEND_SEPARATOR + text
    body = current_body + addition
    spans = [*base_spans, _span(
        start=len(current_body),
        end=len(body),
        text=addition,
        origin=origin,
        candidate_id=candidate_id,
        adopted_text=text,
    )]
    validate_spans(body, spans)
    return body, spans


def _candidate_spans(body: str, origin: Origin, candidate_id: str) -> list[ProvenanceSpan]:
    if not body.strip():
        return []
    return [_span(
        start=0,
        end=len(body),
        text=body,
        origin=origin,
        candidate_id=candidate_id,
        adopted_text=body,
    )]


def _span(
    start: int,
    end: int,
    text: str,
    origin: Origin,
    candidate_id: str,
    adopted_text: str,
) -> ProvenanceSpan:
    return ProvenanceSpan(
        span_id=f"s-{uuid4().hex}",
        start_offset=start,
        end_offset=end,
        text_hash=body_hash(text),
        origin=origin,
        candidate_id=candidate_id,
        adopted_text=adopted_text,
        adopted_text_hash=body_hash(adopted_text),
        edit_ratio=0,
        word_count=count_words(text),
    )
