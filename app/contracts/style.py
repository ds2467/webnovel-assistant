"""Local style profile, samples and banned-term contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from app.contracts.base import ContractModel

# 2.0 A10: local, deterministic style profile — banned terms, style samples,
# sentence-shape parameters, and a pre-submission banned-word filter.
# Everything here is computed locally; no model call happens in A10. The
# profile is the input A11 will later bind to a candidate draft.
# ---------------------------------------------------------------------------

STYLE_SAMPLE_MIN = 5          # provisional: enough for a first impression
STYLE_SAMPLE_READY = 10       # ready: enough to trust the derived parameters
STYLE_CORPUS_MIN_WORDS = 100_000
STYLE_CORPUS_READY_WORDS = 200_000
STYLE_DELETE_CONFIRMATION = "确认删除"


class StyleSample(ContractModel):
    """An author-curated excerpt that serves as a style baseline."""

    sample_id: str = Field(pattern=r"^st-[0-9a-f]{12}$")
    label: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20_000)
    source_chapter_id: str | None = Field(default=None, pattern=r"^c-[0-9]+$")
    word_count: int = Field(ge=0)
    text_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime


class BannedTerm(ContractModel):
    """A word or phrase that must not reach a submitted draft."""

    term_id: str = Field(pattern=r"^bt-[0-9a-f]{12}$")
    term: str = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=200)
    created_at: datetime


class StyleTargets(ContractModel):
    """Author-set goals for A11 drafts; None means follow the measured sample."""

    avg_sentence_chars: float | None = Field(default=None, ge=1, le=500)
    dialogue_ratio: float | None = Field(default=None, ge=0, le=1)


class StyleImitationDraft(ContractModel):
    """A model-extracted reference-style guide; advisory until explicitly saved."""

    label: str = Field(min_length=1, max_length=80)
    summary: str = Field(default="", max_length=600)
    narrative: str = Field(default="", max_length=400)
    sentences: str = Field(default="", max_length=400)
    diction: str = Field(default="", max_length=400)
    dialogue: str = Field(default="", max_length=400)
    atmosphere: str = Field(default="", max_length=400)
    techniques: list[str] = Field(default_factory=list, max_length=12)
    avoid: list[str] = Field(default_factory=list, max_length=12)
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class StyleImitationProfile(StyleImitationDraft):
    """A saved reference-style guide usable as a rewrite/generation target."""

    imitation_id: str = Field(pattern=r"^si-[0-9a-f]{12}$")
    created_at: datetime


class StylePreset(ContractModel):
    """A built-in broad style direction, not a specific living author."""

    id: str
    label: str
    description: str


class StyleDocument(ContractModel):
    """Sole authority at 12-索引/风格档案.json; never embeds in chapter files."""

    samples: dict[str, StyleSample] = Field(default_factory=dict)
    banned: dict[str, BannedTerm] = Field(default_factory=dict)
    imitations: dict[str, StyleImitationProfile] = Field(default_factory=dict)
    targets: StyleTargets = Field(default_factory=StyleTargets)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class StyleParameters(ContractModel):
    """Deterministic statistics derived only from the saved style samples."""

    sample_count: int = Field(ge=0)
    total_sample_words: int = Field(ge=0)
    avg_sentence_chars: float = Field(default=0, ge=0)
    median_sentence_chars: float = Field(default=0, ge=0)
    dialogue_ratio: float = Field(default=0, ge=0, le=1)
    avg_paragraph_chars: float = Field(default=0, ge=0)
    exclamation_per_1k: float = Field(default=0, ge=0)
    ellipsis_per_1k: float = Field(default=0, ge=0)
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


StyleReadinessLevel = Literal["insufficient", "provisional", "ready"]


class StyleReadiness(ContractModel):
    """Gate that keeps thin-sample parameters honest until data accumulates."""

    level: StyleReadinessLevel
    ready: bool
    sample_count: int = Field(ge=0)
    corpus_words: int = Field(ge=0)
    min_samples: int
    min_corpus_words: int
    missing: list[str] = Field(default_factory=list)
    note: str = ""


class StyleProfileView(ContractModel):
    document: StyleDocument
    parameters: StyleParameters
    readiness: StyleReadiness
    corpus_words: int = Field(ge=0)
    corpus_chapters: int = Field(ge=0)
    presets: list[StylePreset] = Field(default_factory=list)


class StyleImitationExtractRequest(ContractModel):
    label: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=20_000)
    consentSendContext: bool = False

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.label.strip():
            raise ValueError("Style imitation label must not be blank")
        if not self.text.strip():
            raise ValueError("Style imitation text must not be blank")
        return self


class StyleImitationExtractResult(ContractModel):
    draft: StyleImitationDraft
    latencyMs: int = Field(ge=0)
    model: str
    totalTokens: int = Field(ge=0)
    estimatedCostCny: float = Field(default=0, ge=0)
    note: str = ""


class StyleSampleCreateRequest(ContractModel):
    label: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20_000)
    source_chapter_id: str | None = Field(default=None, pattern=r"^c-[0-9]+$")

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.label.strip():
            raise ValueError("Style sample label must not be blank")
        if not self.text.strip():
            raise ValueError("Style sample text must not be blank")
        return self


class BannedTermCreateRequest(ContractModel):
    term: str = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.term.strip():
            raise ValueError("Banned term must not be blank")
        return self


class StyleTargetsUpdateRequest(ContractModel):
    """Partial target patch; at least one field must be present (null clears one)."""

    avg_sentence_chars: float | None = Field(default=None, ge=1, le=500)
    dialogue_ratio: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def validate_change(self):
        if not self.model_fields_set:
            raise ValueError("A style target update requires at least one field")
        return self


class FilterPreviewRequest(ContractModel):
    text: str = Field(min_length=1, max_length=20_000)


class BannedHit(ContractModel):
    term_id: str
    term: str
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    excerpt: str


class FilterPreviewResult(ContractModel):
    text_length: int = Field(ge=0)
    hit_count: int = Field(ge=0)
    hits: list[BannedHit] = Field(default_factory=list)


# ---------------------------------------------------------------------------

__all__ = [
    "STYLE_SAMPLE_MIN",
    "STYLE_SAMPLE_READY",
    "STYLE_CORPUS_MIN_WORDS",
    "STYLE_CORPUS_READY_WORDS",
    "STYLE_DELETE_CONFIRMATION",
    "StyleSample",
    "BannedTerm",
    "StyleTargets",
    "StyleImitationDraft",
    "StyleImitationProfile",
    "StylePreset",
    "StyleDocument",
    "StyleParameters",
    "StyleReadinessLevel",
    "StyleReadiness",
    "StyleProfileView",
    "StyleImitationExtractRequest",
    "StyleImitationExtractResult",
    "StyleSampleCreateRequest",
    "BannedTermCreateRequest",
    "StyleTargetsUpdateRequest",
    "FilterPreviewRequest",
    "BannedHit",
    "FilterPreviewResult",
]
