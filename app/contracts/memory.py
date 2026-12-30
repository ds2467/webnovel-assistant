"""Long-form memory 2.0: auto-extracted memory ledger, canon adoption and recall.

Extraction never writes the bible or the foreshadow ledger. It lands in a
pending memory ledger (13-记忆/记忆账本.json) where the author confirms each
item into canon ("入典") or dismisses it, mirroring the candidate workflow.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.contracts.ai import ContextPreview
from app.contracts.base import ContractModel


#: Explicit confirmation phrase required before a pending item writes canon.
MEMORY_CONFIRM_CONFIRMATION = "确认入典"
MAX_MEMORY_SUMMARY_CHARS = 600

MemoryItemKind = Literal["character_state", "relationship", "foreshadow"]
MemoryItemStatus = Literal["pending", "confirmed", "dismissed"]
MemoryForeshadowAction = Literal["plant", "advance", "resolve"]
MemoryItemSource = Literal["manual", "save", "adopt"]


class MemoryItem(ContractModel):
    """One extracted change waiting for author review (or its resolved record)."""

    item_id: str = Field(pattern=r"^mem-[0-9a-f]{12}$")
    kind: MemoryItemKind
    status: MemoryItemStatus = "pending"
    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    chapter_number: int = Field(default=0, ge=0)
    subject: str = Field(default="", max_length=100)
    counterpart: str = Field(default="", max_length=100)
    action: str = Field(default="", max_length=20)
    foreshadow_type: str = Field(default="", max_length=50)
    summary: str = Field(min_length=1, max_length=MAX_MEMORY_SUMMARY_CHARS)
    detail: str = Field(default="", max_length=1200)
    evidence: str = Field(default="", max_length=300)
    target_id: str = Field(default="", max_length=100)
    adopted_id: str = Field(default="", max_length=100)
    source: MemoryItemSource = "manual"
    model: str = Field(default="", max_length=120)
    created_at: datetime
    updated_at: datetime


class MemoryExtractionRecord(ContractModel):
    """Which saved body was last sent for extraction, to detect pending chapters."""

    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    body_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    extracted_at: datetime
    model: str = Field(default="", max_length=120)
    item_count: int = Field(default=0, ge=0)


class MemoryDocument(ContractModel):
    """The sole memory authority for one project (13-记忆/记忆账本.json)."""

    auto_extract: bool = False
    items: dict[str, MemoryItem] = Field(default_factory=dict)
    extractions: dict[str, MemoryExtractionRecord] = Field(default_factory=dict)
    updated_at: datetime | None = None


class MemoryPendingChapter(ContractModel):
    """A chapter whose saved body is newer than its last extraction."""

    chapter_id: str
    title: str
    chapter_number: int = 0
    volume: str = ""
    word_count: int = 0
    reason: Literal["new", "changed"]


class MemoryView(ContractModel):
    """Memory workbench read model; pending chapters are computed, never stored."""

    auto_extract: bool = False
    pending: list[MemoryItem] = Field(default_factory=list)
    confirmed: list[MemoryItem] = Field(default_factory=list)
    dismissed: list[MemoryItem] = Field(default_factory=list)
    pending_chapters: list[MemoryPendingChapter] = Field(default_factory=list)
    extracted_chapter_count: int = 0
    updated_at: datetime | None = None


class MemorySettingsUpdateRequest(ContractModel):
    auto_extract: bool


class MemoryExtractRequest(ContractModel):
    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    consent_send_context: bool = False


class MemoryExtractResult(ContractModel):
    chapter_id: str
    added: int = 0
    replaced: int = 0
    skipped: int = 0
    items: list[MemoryItem] = Field(default_factory=list)
    model: str = ""
    total_tokens: int = 0
    estimated_cost_cny: float = 0.0
    latency_ms: int = 0
    context_preview: ContextPreview | None = None
    note: str = ""


class MemoryItemConfirmRequest(ContractModel):
    confirmation: str = Field(min_length=1)


class MemoryItemDismissRequest(ContractModel):
    note: str = Field(default="", max_length=200)


class MemoryAdoptResult(ContractModel):
    item: MemoryItem
    adopted_id: str = ""
    bible_source_hash: str = ""
    foreshadow_id: str = ""
    note: str = ""


class MemoryRecallRequest(ContractModel):
    query: str = Field(min_length=1, max_length=500)
    chapter_id: str | None = Field(default=None, pattern=r"^c-[0-9]+$")
    limit: int = Field(default=5, ge=1, le=20)


class MemoryRecallHit(ContractModel):
    kind: str
    resource_id: str
    title: str
    text: str
    score: float = 0.0
    lexical_score: float = 0.0
    vector_score: float = 0.0


class MemoryRecallResult(ContractModel):
    query: str
    hits: list[MemoryRecallHit] = Field(default_factory=list)
    mode: Literal["hybrid"] = "hybrid"
    searched: int = 0
