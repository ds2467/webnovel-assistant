"""Model gateway, context preview, AI generation, continuation, review and cost ledger contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from app.contracts.base import ContractModel

# 2.0 A13/A14/A15: model gateway configuration, context assembly and budget.
# The API key is NEVER a field in any of these contracts; only non-secret
# settings and masked labels cross the HTTP boundary.
# ---------------------------------------------------------------------------

class ModelConfigSaveRequest(ContractModel):
    provider: str = Field(min_length=1, max_length=40)
    baseUrl: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=120)
    apiKey: str = Field(default="", max_length=512)


class ModelProfileSaveRequest(ContractModel):
    name: str = Field(min_length=1, max_length=60)
    provider: str = Field(min_length=1, max_length=40)
    baseUrl: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=120)
    apiKey: str = Field(default="", max_length=512)


class ModelProfileView(ContractModel):
    id: str
    name: str
    provider: str
    baseUrl: str
    model: str
    keyConfigured: bool
    keyLabel: str
    active: bool = False


class ModelConfigView(ContractModel):
    provider: str
    baseUrl: str
    model: str
    keyConfigured: bool
    keyLabel: str
    stats: dict = Field(default_factory=dict)
    profiles: list[ModelProfileView] = Field(default_factory=list)
    active_profile_id: str = ""
    # Client mode only: non-secret summary of the logged-in user's central AI grants.
    central: dict | None = None


class ConnectionCheckResult(ContractModel):
    ok: bool
    latencyMs: int = 0
    model: str = ""
    code: str = ""
    message: str = ""


# A14 context assembly: what would be sent to the provider, shown before any
# generation so the author can exercise the privacy boundary. No secret here.
class ContextBlock(ContractModel):
    key: str
    label: str
    text: str
    chars: int = Field(ge=0)


class ContextPreview(ContractModel):
    blocks: list[ContextBlock] = Field(default_factory=list)
    totalChars: int = Field(ge=0)
    estimatedPromptTokens: int = Field(ge=0)
    containsManuscript: bool = False
    styleSourceHash: str = ""


class PromptTemplateFields(ContractModel):
    """Optional prompt-template binding for in-project AI tools.

    Both fields default to empty so older clients remain valid; when a template
    is supplied the service folds it into the instruction sent to the model.
    """

    template_title: str = Field(default="", max_length=120)
    template_content: str = Field(default="", max_length=4000)


# A11 draft generation request: a bounded, explicit instruction. The body is
# assembled from the library by the service, not pasted wholesale by the client.
class DraftGenerateRequest(PromptTemplateFields):
    chapterId: str = Field(pattern=r"^c-[0-9]+$")
    instruction: str = Field(default="", max_length=500)
    maxChars: int = Field(default=1200, ge=200, le=4000)
    temperature: float = Field(default=0.8, ge=0, le=2)
    # Privacy gate: generation is opt-in per call; server refuses if false.
    consentSendContext: bool = False

    @model_validator(mode="after")
    def validate_instruction(self):
        if self.instruction and not self.instruction.strip():
            raise ValueError("Instruction must not be blank")
        return self


class BannedHitView(ContractModel):
    term: str
    excerpt: str
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class DraftGenerateResult(ContractModel):
    candidateId: str
    chapterId: str
    text: str
    filteredHits: list[BannedHitView] = Field(default_factory=list)
    latencyMs: int = Field(ge=0)
    model: str
    totalTokens: int = Field(ge=0)
    estimatedCostCny: float = Field(default=0, ge=0)
    contextPreview: ContextPreview
    readinessLevel: str
    note: str = ""
    # True when the model stopped at its output-token limit; text may be cut off.
    truncated: bool = False


# ---------------------------------------------------------------------------
# 2.0 A11 extension: AI continuation (explicit manuscript tail) and AI review
# (read-only suspicious-point findings with cited entries). Continuation stores
# an AI candidate through the same A9 base; review persists nothing.
# ---------------------------------------------------------------------------

class ContinueGenerateRequest(PromptTemplateFields):
    """Continuation request: carries a bounded tail of the open chapter.

    The tail is part of the preview/consent boundary — nothing is sent unless
    ``consentSendContext`` is true for this call.
    """

    chapterId: str = Field(pattern=r"^c-[0-9]+$")
    instruction: str = Field(default="", max_length=500)
    maxChars: int = Field(default=800, ge=100, le=4000)
    tailChars: int = Field(default=1200, ge=0, le=3000)
    temperature: float = Field(default=0.8, ge=0, le=2)
    consentSendContext: bool = False

    @model_validator(mode="after")
    def validate_instruction(self):
        if self.instruction and not self.instruction.strip():
            raise ValueError("Instruction must not be blank")
        return self


class ContinueGenerateResult(ContractModel):
    candidateId: str
    chapterId: str
    text: str
    filteredHits: list[BannedHitView] = Field(default_factory=list)
    latencyMs: int = Field(ge=0)
    model: str
    totalTokens: int = Field(ge=0)
    estimatedCostCny: float = Field(default=0, ge=0)
    contextPreview: ContextPreview
    readinessLevel: str
    note: str = ""
    tailCharsSent: int = Field(default=0, ge=0)
    truncated: bool = False


class ReviewGenerateRequest(PromptTemplateFields):
    """AI review request: advisory only; never stores or rewrites a chapter."""

    chapterId: str = Field(pattern=r"^c-[0-9]+$")
    focus: str = Field(default="", max_length=300)
    consentSendContext: bool = False

    @model_validator(mode="after")
    def validate_focus(self):
        if self.focus and not self.focus.strip():
            raise ValueError("Focus must not be blank")
        return self


class ReviewFinding(ContractModel):
    """One suspicious point flagged by the model; never a verdict of error."""

    category: str = "其他"
    excerpt: str = ""
    reason: str
    suggestion: str = ""
    source: str = ""
    chapter_id: str | None = None


class ReviewResult(ContractModel):
    chapterId: str
    findings: list[ReviewFinding] = Field(default_factory=list)
    citedEntries: list[str] = Field(default_factory=list)
    latencyMs: int = Field(ge=0)
    model: str
    totalTokens: int = Field(ge=0)
    estimatedCostCny: float = Field(default=0, ge=0)
    contextPreview: ContextPreview
    note: str = ""


# ---------------------------------------------------------------------------
# 2.0 A15 (persistent): per-project cost ledger kept at 12-索引/成本台账.json.
# Records call metadata only — never prompt text, manuscript, or credentials.
# ---------------------------------------------------------------------------

COST_LEDGER_MAX_ENTRIES = 200
# A call is allowed while spend is below the cap; once today's or this month's
# spend reaches the configured cap (or 100%) further AI calls are rejected.
AI_BUDGET_WARNING_RATIO = 0.8
AI_BUDGET_MAX_CNY = 1_000_000.0
CostBudgetLevel = Literal["unconfigured", "ok", "warning", "exceeded"]
CostLedgerOperation = Literal[
    "draft", "continue", "review", "outline", "deflavor", "rewrite",
    "book_meta", "emergence", "creative", "book_analysis", "style_imitation",
]


class CostLedgerEntry(ContractModel):
    """One gateway call outcome; metadata only, no prompt or prose content."""

    entry_id: str = Field(pattern=r"^ce-[0-9a-f]{12}$")
    timestamp: datetime
    operation: CostLedgerOperation
    chapter_id: str | None = Field(default=None, pattern=r"^c-[0-9]+$")
    model: str = ""
    ok: bool = True
    error_code: str = ""
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    latency_ms: int = Field(default=0, ge=0)
    usage_reported: bool = True
    attempts: int = Field(default=1, ge=1)


class CostOperationTotals(ContractModel):
    calls: int = Field(default=0, ge=0)
    failed_calls: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)


class CostLedgerTotals(ContractModel):
    """All-time totals across retained and dropped entries alike."""

    calls: int = Field(default=0, ge=0)
    failed_calls: int = Field(default=0, ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    last_error_code: str = ""
    by_operation: dict[str, CostOperationTotals] = Field(default_factory=dict)


class CostBudgetSettings(ContractModel):
    """Optional daily/monthly AI spend caps in CNY; ``None`` means unlimited.

    Stored inside the ledger document so the cap travels with the project (and
    its backup/export) instead of living in process memory.
    """

    daily_limit_cny: float | None = Field(default=None, ge=0, le=AI_BUDGET_MAX_CNY)
    monthly_limit_cny: float | None = Field(default=None, ge=0, le=AI_BUDGET_MAX_CNY)


class CostBudgetUpdateRequest(ContractModel):
    """Full replacement of both caps; ``null`` clears that cap."""

    daily_limit_cny: float | None = None
    monthly_limit_cny: float | None = None


class CostPeriodSpend(ContractModel):
    """Local-day / local-month spend accumulators kept in the ledger document.

    Accumulators (not entry scans) so trimming the 200-entry history window
    never undercounts what was spent today or this month.
    """

    daily_key: str = ""
    daily_cost_cny: float = Field(default=0.0, ge=0)
    monthly_key: str = ""
    monthly_cost_cny: float = Field(default=0.0, ge=0)


class CostBudgetStatus(ContractModel):
    """Computed budget view: caps, current period spend and warning level."""

    daily_limit_cny: float | None = None
    monthly_limit_cny: float | None = None
    today_cost_cny: float = Field(default=0.0, ge=0)
    month_cost_cny: float = Field(default=0.0, ge=0)
    daily_ratio: float | None = Field(default=None, ge=0)
    monthly_ratio: float | None = Field(default=None, ge=0)
    level: CostBudgetLevel = "unconfigured"
    warning_ratio: float = AI_BUDGET_WARNING_RATIO
    message: str = ""


class CostLedgerDocument(ContractModel):
    """Sole authority at 12-索引/成本台账.json."""

    entries: list[CostLedgerEntry] = Field(default_factory=list)
    totals: CostLedgerTotals = Field(default_factory=CostLedgerTotals)
    dropped_entries: int = Field(default=0, ge=0)
    updated_at: datetime | None = None
    budget: CostBudgetSettings = Field(default_factory=CostBudgetSettings)
    spend: CostPeriodSpend = Field(default_factory=CostPeriodSpend)


class CostLedgerView(ContractModel):
    """API view: all-time totals + newest-first retained entries + budget state."""

    totals: CostLedgerTotals
    entries: list[CostLedgerEntry] = Field(default_factory=list)
    dropped_entries: int = Field(default=0, ge=0)
    max_entries: int = Field(ge=0)
    updated_at: datetime | None = None
    budget: CostBudgetStatus = Field(default_factory=CostBudgetStatus)


# ---------------------------------------------------------------------------
# 2.0 right-rail extension: AI detailed outline (advisory only) and AI
# de-flavor (rewrite stored only as an AI candidate; manuscript untouched).
# ---------------------------------------------------------------------------

OUTLINE_SCENE_MAX_BEATS = 8


class CreativeBriefFields(ContractModel):
    """Rich, reusable creative brief shared by all AI creative generators.

    All fields are optional so older clients remain valid. The service folds
    them into the instruction sent to the model and appends only the selected
    local knowledge cards to the visible context preview.
    """

    instruction: str = Field(default="", max_length=4000)
    template_title: str = Field(default="", max_length=120)
    template_content: str = Field(default="", max_length=4000)
    genre: str = Field(default="", max_length=80)
    style: str = Field(default="", max_length=120)
    premise: str = Field(default="", max_length=2000)
    core_directive_1: str = Field(default="", max_length=1200)
    core_directive_2: str = Field(default="", max_length=1200)
    extra_notes: str = Field(default="", max_length=2000)
    knowledge_card_ids: list[str] = Field(default_factory=list, max_length=20)
    include_memo: bool | None = None
    # None keeps legacy behavior (all entries); a list (even empty) selects
    # exactly those local setting entries.
    reference_entry_ids: list[str] | None = Field(default=None, max_length=100)


class OutlineGenerateRequest(CreativeBriefFields):
    chapterId: str = Field(pattern=r"^c-[0-9]+$")
    sceneCount: int = Field(default=4, ge=2, le=8)
    temperature: float = Field(default=0.7, ge=0, le=2)
    consentSendContext: bool = False

    @model_validator(mode="after")
    def validate_instruction(self):
        if self.instruction and not self.instruction.strip():
            raise ValueError("Instruction must not be blank")
        return self


class OutlineScene(ContractModel):
    index: int = Field(ge=1)
    title: str
    purpose: str = ""
    beats: list[str] = Field(default_factory=list)
    conflict: str = ""
    turn: str = ""


class OutlineResult(ContractModel):
    """Advisory outline; never writes the manuscript, card, or candidates."""

    chapterId: str
    scenes: list[OutlineScene] = Field(default_factory=list)
    latencyMs: int = Field(ge=0)
    model: str
    totalTokens: int = Field(ge=0)
    estimatedCostCny: float = Field(default=0, ge=0)
    contextPreview: ContextPreview
    note: str = ""


class DeflavorGenerateRequest(PromptTemplateFields):
    chapterId: str = Field(pattern=r"^c-[0-9]+$")
    instruction: str = Field(default="", max_length=300)
    consentSendContext: bool = False

    @model_validator(mode="after")
    def validate_instruction(self):
        if self.instruction and not self.instruction.strip():
            raise ValueError("Instruction must not be blank")
        return self


class DeflavorGenerateResult(ContractModel):
    candidateId: str
    chapterId: str
    text: str
    filteredHits: list[BannedHitView] = Field(default_factory=list)
    latencyMs: int = Field(ge=0)
    model: str
    totalTokens: int = Field(ge=0)
    estimatedCostCny: float = Field(default=0, ge=0)
    contextPreview: ContextPreview
    note: str = ""
    original_chars: int = Field(default=0, ge=0)
    rewritten_chars: int = Field(default=0, ge=0)


# ---------------------------------------------------------------------------

__all__ = [
    "ModelConfigSaveRequest",
    "ModelProfileSaveRequest",
    "ModelProfileView",
    "ModelConfigView",
    "ConnectionCheckResult",
    "ContextBlock",
    "ContextPreview",
    "PromptTemplateFields",
    "DraftGenerateRequest",
    "BannedHitView",
    "DraftGenerateResult",
    "ContinueGenerateRequest",
    "ContinueGenerateResult",
    "ReviewGenerateRequest",
    "ReviewFinding",
    "ReviewResult",
    "COST_LEDGER_MAX_ENTRIES",
    "AI_BUDGET_WARNING_RATIO",
    "AI_BUDGET_MAX_CNY",
    "CostBudgetLevel",
    "CostLedgerOperation",
    "CostLedgerEntry",
    "CostOperationTotals",
    "CostLedgerTotals",
    "CostBudgetSettings",
    "CostBudgetUpdateRequest",
    "CostPeriodSpend",
    "CostBudgetStatus",
    "CostLedgerDocument",
    "CostLedgerView",
    "OUTLINE_SCENE_MAX_BEATS",
    "CreativeBriefFields",
    "OutlineGenerateRequest",
    "OutlineScene",
    "OutlineResult",
    "DeflavorGenerateRequest",
    "DeflavorGenerateResult",
]
