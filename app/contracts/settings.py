"""Bible, emergence, outline, materials, search, summary, foreshadow and health contracts."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import Field, model_validator

from app.contracts.base import ContractModel
from app.contracts.ai import ContextPreview, PromptTemplateFields, ReviewFinding
from app.contracts.chapter import TextCandidate

# S1: Bible single-source setting domain contracts (#3, #4, #6)
# ---------------------------------------------------------------------------


class SettingEntryType(str, Enum):
    """Stable setting entry categories mirrored into read-only derivatives."""

    WORLDVIEW = "worldview"
    STORYLINE = "storyline"
    ENDING = "ending"
    CHARACTER = "character"
    RELATIONSHIP = "relationship"
    TIMELINE = "timeline"
    RULE = "rule"


class SettingEntry(ContractModel):
    """One authoritative setting block stored inside 圣经.md.

    Field set matches data contract #3; version/valid_from/valid_to are reserved
    for v1.x and intentionally not validated in v1.0.
    """

    id: str = Field(pattern=r"^s-[0-9a-zA-Z_-]+$")
    type: SettingEntryType
    name: str = Field(min_length=1, max_length=200)
    aliases: list[str] = Field(default_factory=list)
    fields: dict[str, str] = Field(default_factory=dict)
    refs: list[str] = Field(default_factory=list)
    body: str = ""
    version: int | None = None
    # Populated only during parsing to cross-check the heading line; never serialized.
    heading_id: str | None = Field(default=None, exclude=True)
    heading_name: str | None = Field(default=None, exclude=True)
    valid_from: str | None = None
    valid_to: str | None = None


class BibleDocument(ContractModel):
    """The parsed authoritative bible: an ordered list of setting entries."""

    entries: list[SettingEntry] = Field(default_factory=list)


class BibleDocumentResponse(ContractModel):
    """Bible read/write response carrying entries and the normalized source hash."""

    entries: list[SettingEntry] = Field(default_factory=list)
    source_hash: str


class HealthIssue(ContractModel):
    """A single unambiguous health-check finding for one project."""

    severity: Literal["error", "warning"]
    code: str
    message: str
    entry_id: str | None = None


class HealthReport(ContractModel):
    issues: list[HealthIssue] = Field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(issue.severity == "error" for issue in self.issues)


class DerivativeInfo(ContractModel):
    """Read-only derivative metadata with staleness against the bible source."""

    path: str
    kind: str
    source_hash: str
    stale: bool


class SettingEntryCreateRequest(ContractModel):
    type: SettingEntryType
    name: str = Field(min_length=1, max_length=200)
    aliases: list[str] = Field(default_factory=list)
    fields: dict[str, str] = Field(default_factory=dict)
    refs: list[str] = Field(default_factory=list)
    body: str = ""


class SettingEntryUpdateRequest(ContractModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    aliases: list[str] | None = None
    fields: dict[str, str] | None = None
    refs: list[str] | None = None
    body: str | None = None
    type: SettingEntryType | None = None


class SettingEntryDeleteRequest(ContractModel):
    confirmation: str = Field(min_length=1)


class MemoDocument(ContractModel):
    """Author memo stored at 01-设定/备忘录.md and injected into AI context."""

    content: str = ""
    source_hash: str = ""


class MemoUpdateRequest(ContractModel):
    content: str = Field(default="", max_length=50000)
    source_hash: str | None = None


class MemoItem(ContractModel):
    """One named memo inside the project memo list."""

    id: str
    title: str = ""
    content: str = ""
    updated_at: str = ""


class MemoListDocument(ContractModel):
    items: list[MemoItem] = Field(default_factory=list)
    source_hash: str = ""


class MemoCreateRequest(ContractModel):
    title: str = Field(default="", max_length=100)
    content: str = Field(default="", max_length=50000)
    source_hash: str | None = None


class MemoItemUpdateRequest(ContractModel):
    title: str | None = Field(default=None, max_length=100)
    content: str = Field(default="", max_length=50000)
    source_hash: str | None = None


class MemoDeleteRequest(ContractModel):
    confirmation: str = Field(min_length=1)
    source_hash: str | None = None


# --------------------------------------------------------------------------- #
# World emergence: character goals/plans/secrets, public ledger and previews
# --------------------------------------------------------------------------- #
EmergenceLedgerKind = Literal["debt", "holding", "favor", "event"]
EmergenceLedgerStatus = Literal["已记", "已了"]
EmergenceDeltaOp = Literal["add", "update", "settle"]


class EmergenceLedgerEntry(ContractModel):
    """One public account-book row; entry_id is the stable rollback/update anchor."""

    entry_id: str = Field(default="", max_length=64)
    subject: str = Field(default="", max_length=100)
    counterparty: str = Field(default="", max_length=100)
    kind: EmergenceLedgerKind = "event"
    description: str = Field(default="", max_length=500)
    amount: str = Field(default="", max_length=100)
    chapter: int = 0
    status: EmergenceLedgerStatus = "已记"


class EmergenceCharacterState(ContractModel):
    """A role-library character plus per-chapter emergence state (linked by entry_id)."""

    entry_id: str = Field(default="", max_length=100)
    name: str = Field(min_length=1, max_length=100)
    role: str = Field(default="", max_length=200)
    want: str = Field(default="", max_length=2000)
    plan: str = Field(default="", max_length=2000)
    secret: str = Field(default="", max_length=2000)


class EmergenceAction(ContractModel):
    character_id: str = ""
    character_name: str = ""
    action: str = ""
    hidden_motive: str = ""


class EmergenceLedgerDelta(ContractModel):
    op: EmergenceDeltaOp = "add"
    entry_id: str = ""
    subject: str = ""
    counterparty: str = ""
    kind: EmergenceLedgerKind = "event"
    description: str = ""
    amount: str = ""
    chapter: int = 0
    keyword: str = ""


class EmergenceCollision(ContractModel):
    events: list[str] = Field(default_factory=list)
    winners: list[str] = Field(default_factory=list)
    losers: list[str] = Field(default_factory=list)
    ledger_delta: list[EmergenceLedgerDelta] = Field(default_factory=list)


class EmergencePreview(ContractModel):
    preview_id: str = Field(pattern=r"^emp-[0-9a-f]{32}$")
    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    chapter_number: int = 0
    chapter_title: str = ""
    hint: str = ""
    base_revision: int = 0
    actions: list[EmergenceAction] = Field(default_factory=list)
    collision: EmergenceCollision = Field(default_factory=EmergenceCollision)
    title: str = ""
    prose: str = ""
    ledger_delta: list[EmergenceLedgerDelta] = Field(default_factory=list)
    ledger_after: list[EmergenceLedgerEntry] = Field(default_factory=list)
    truncated: bool = False
    model: str = ""
    total_tokens: int = 0
    estimated_cost_cny: float = 0.0
    created_at: datetime


class EmergenceRun(ContractModel):
    """Durable in-progress generation so retries never repay completed stages."""

    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    chapter_number: int = 0
    hint: str = ""
    base_revision: int = 0
    actions: list[EmergenceAction] = Field(default_factory=list)
    collision: EmergenceCollision | None = None
    draft_title: str = ""
    draft_prose: str = ""
    stage: Literal["actions", "collision", "write"] = "actions"
    truncated: bool = False
    model: str = ""
    total_tokens: int = 0
    estimated_cost_cny: float = 0.0


class EmergenceAdoptionRecord(ContractModel):
    adoption_id: str = Field(pattern=r"^ema-[0-9a-f]{32}$")
    candidate_id: str = Field(pattern=r"^cand-[0-9a-f]{32}$")
    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    chapter_number: int = 0
    title: str = ""
    adopted_at: datetime
    before_ledger: list[EmergenceLedgerEntry] = Field(default_factory=list)
    after_ledger: list[EmergenceLedgerEntry] = Field(default_factory=list)
    applied_deltas: list[EmergenceLedgerDelta] = Field(default_factory=list)
    rolled_back_at: datetime | None = None
    rollback_reason: str = ""


class EmergenceState(ContractModel):
    """Project-local emergence authority (09-涌现/涌现状态.json)."""

    revision: int = 0
    characters: list[EmergenceCharacterState] = Field(default_factory=list)
    ledger: list[EmergenceLedgerEntry] = Field(default_factory=list)
    pending_preview: EmergencePreview | None = None
    active_run: EmergenceRun | None = None
    adoptions: list[EmergenceAdoptionRecord] = Field(default_factory=list)
    updated_at: datetime | None = None


class EmergenceLibraryCharacter(ContractModel):
    entry_id: str
    name: str
    role: str = ""
    aliases: list[str] = Field(default_factory=list)
    imported: bool = False


class EmergenceView(ContractModel):
    revision: int
    characters: list[EmergenceCharacterState] = Field(default_factory=list)
    ledger: list[EmergenceLedgerEntry] = Field(default_factory=list)
    pending_preview: EmergencePreview | None = None
    adoptions: list[EmergenceAdoptionRecord] = Field(default_factory=list)
    library_characters: list[EmergenceLibraryCharacter] = Field(default_factory=list)
    updated_at: datetime | None = None


class EmergenceStateUpdateRequest(ContractModel):
    expected_revision: int
    characters: list[EmergenceCharacterState]
    ledger: list[EmergenceLedgerEntry]


class EmergenceSyncRequest(ContractModel):
    expected_revision: int


class EmergenceGenerateRequest(ContractModel):
    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    hint: str = Field(default="", max_length=500)
    consent_send_context: bool = False
    expected_revision: int


class EmergenceDiscardRequest(ContractModel):
    preview_id: str = Field(pattern=r"^emp-[0-9a-f]{32}$")


class EmergenceAdoptRequest(ContractModel):
    preview_id: str = Field(pattern=r"^emp-[0-9a-f]{32}$")
    expected_revision: int
    confirmation: str = Field(min_length=1)


class EmergenceAdoptResult(ContractModel):
    candidate: TextCandidate
    adoption: EmergenceAdoptionRecord
    ledger: list[EmergenceLedgerEntry]
    revision: int


# ---------------------------------------------------------------------------
# S1: Outline & chapter-card domain contracts (#5)
# ---------------------------------------------------------------------------


class OutlineChapter(ContractModel):
    """One chapter outline entry nested under a volume in 08-大纲/outline.md."""

    title: str = Field(min_length=1, max_length=300)
    summary: str = ""


class OutlineVolume(ContractModel):
    """A volume grouping chapter outlines; the heading text is the volume title."""

    title: str = Field(min_length=1, max_length=300)
    summary: str = ""
    chapters: list[OutlineChapter] = Field(default_factory=list)


class OutlineDocument(ContractModel):
    """The parsed authoritative outline: ordered volumes with chapter outlines."""

    volumes: list[OutlineVolume] = Field(default_factory=list)


class OutlineUpdateRequest(ContractModel):
    """Whole-document outline replace (outline is one authoritative document)."""

    volumes: list[OutlineVolume] = Field(default_factory=list)


class ChapterCardStatus(str, Enum):
    PLANNING = "规划中"
    WRITING = "写作中"
    DONE = "已完成"


class ChapterCard(ContractModel):
    """Per-chapter writing card stored at 08-大纲/cards/{chapterId}.md.

    characters/location hold bible setting refs; summary is the free-text body.
    """

    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    goal: str = ""
    pov: str = ""
    characters: list[str] = Field(default_factory=list)
    location: list[str] = Field(default_factory=list)
    date_in_story: str = ""
    foreshadow_ids: list[str] = Field(default_factory=list)
    emotion: str = ""
    conflict: str = ""
    status: ChapterCardStatus = ChapterCardStatus.PLANNING
    updated_at: datetime | None = None
    summary: str = ""


class ChapterCardUpsertRequest(ContractModel):
    goal: str = ""
    pov: str = ""
    characters: list[str] = Field(default_factory=list)
    location: list[str] = Field(default_factory=list)
    date_in_story: str = ""
    foreshadow_ids: list[str] = Field(default_factory=list)
    emotion: str = ""
    conflict: str = ""
    status: ChapterCardStatus = ChapterCardStatus.PLANNING
    summary: str = ""


# ---------------------------------------------------------------------------
# S1: Materials, name-dictionary consumption, and rebuildable FTS (#11)
# ---------------------------------------------------------------------------


class MaterialRecord(ContractModel):
    """Authoritative material metadata stored in 08-素材/index.json."""

    id: str = Field(pattern=r"^m-[0-9a-f]{12}$")
    title: str = Field(min_length=1, max_length=200)
    path: str
    tags: list[str] = Field(default_factory=list, max_length=20)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    updated_at: datetime

    @model_validator(mode="after")
    def validate_storage_contract(self):
        """Keep material paths and tags safe at the external JSON boundary."""

        expected_path = f"08-素材/files/{self.id}.md"
        if self.path != expected_path:
            raise ValueError("Material path does not match its stable ID")
        normalized_tags = [tag.strip() for tag in self.tags]
        if any(not tag or len(tag) > 50 for tag in normalized_tags):
            raise ValueError("Material tags must contain 1 to 50 characters")
        if len(set(normalized_tags)) != len(normalized_tags):
            raise ValueError("Material tags must be unique")
        self.tags = normalized_tags
        return self


class MaterialView(MaterialRecord):
    """A material together with its normalized plain-text body and lock hash."""

    body: str
    file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class MaterialWriteResult(ContractModel):
    """Report cache freshness separately from the committed material write."""

    material: MaterialView
    index_updated: bool


class MaterialDeleteResult(ContractModel):
    material_id: str
    index_updated: bool


class MaterialCreateRequest(ContractModel):
    title: str = Field(min_length=1, max_length=200)
    tags: list[str] = Field(default_factory=list, max_length=20)
    body: str = Field(max_length=2_000_000)


class MaterialUpdateRequest(ContractModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    tags: list[str] | None = Field(default=None, max_length=20)
    body: str | None = Field(default=None, max_length=2_000_000)

    @model_validator(mode="after")
    def validate_change(self):
        """Reject an empty patch instead of writing an unchanged transaction."""

        if all(value is None for value in (self.title, self.tags, self.body)):
            raise ValueError("A material update requires at least one changed field")
        return self


SearchResultKind = Literal["chapter", "material", "setting", "summary", "memory"]


class SearchResult(ContractModel):
    """One read-only hit from the rebuildable cross-authority search cache."""

    kind: SearchResultKind
    resource_id: str
    title: str
    volume: str = ""
    snippet: str
    score: float
    content_hash: str
    lexical_score: float = 0.0
    vector_score: float = 0.0


class SearchIndexStatus(ContractModel):
    document_count: int = Field(ge=0)
    rebuilt_at: datetime


class NameMatchRequest(ContractModel):
    text: str = Field(default="", max_length=2_000_000)


class NameMatch(ContractModel):
    """A setting matched through its authoritative name dictionary aliases."""

    setting_id: str
    entry_type: SettingEntryType
    name: str
    matched_terms: list[str]
    count: int = Field(ge=1)


# ---------------------------------------------------------------------------
# S1: Local extractive summaries and review (#24)
# ---------------------------------------------------------------------------


SummaryKind = Literal["chapter", "volume", "book"]
SummaryOrigin = Literal["local", "semantic", "manual"]


class SummaryItem(ContractModel):
    """One authoritative summary with every input content hash recorded."""

    summary_id: str = Field(pattern=r"^summary-[0-9a-f]{32}$")
    kind: SummaryKind
    parent_id: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=10_000)
    source_hashes: dict[str, str] = Field(min_length=1)
    origin: SummaryOrigin
    updated_at: datetime

    @model_validator(mode="after")
    def validate_source_hashes(self):
        """Reject missing or malformed content hashes at the JSON boundary."""

        if any(not key or not re_full_hash(value) for key, value in self.source_hashes.items()):
            raise ValueError("Summary source hashes must be SHA-256 values")
        return self


class SummaryCandidate(ContractModel):
    """A non-destructive local suggestion for a manual summary."""

    candidate_id: str = Field(pattern=r"^candidate-[0-9a-f]{32}$")
    target_summary_id: str = Field(pattern=r"^summary-[0-9a-f]{32}$")
    kind: SummaryKind
    parent_id: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=10_000)
    source_hashes: dict[str, str] = Field(min_length=1)
    created_at: datetime


class SummaryDocument(ContractModel):
    """The sole summary authority; no chapter frontmatter duplicate is allowed."""

    items: dict[str, SummaryItem] = Field(default_factory=dict)
    candidates: dict[str, SummaryCandidate] = Field(default_factory=dict)


class SummaryView(ContractModel):
    item: SummaryItem
    stale: bool
    current_source_hashes: dict[str, str]
    candidates: list[SummaryCandidate] = Field(default_factory=list)


class SummaryWriteResult(ContractModel):
    item: SummaryItem
    stale: bool
    candidate: SummaryCandidate | None = None


class SummaryGenerateRequest(ContractModel):
    max_sentences: int = Field(default=3, ge=1, le=5)
    max_chars: int = Field(default=200, ge=40, le=400)


class SummaryManualUpdateRequest(ContractModel):
    text: str = Field(min_length=1, max_length=10_000)

    @model_validator(mode="after")
    def validate_nonblank_text(self):
        if not self.text.strip():
            raise ValueError("Manual summary text must not be blank")
        return self


class SummaryCandidateAdoptionRequest(ContractModel):
    confirmation: str = Field(min_length=1)


def re_full_hash(value: str) -> bool:
    """Validate a lowercase SHA-256 digest without duplicating regex literals."""

    return len(value) == 64 and all(character in "0123456789abcdef" for character in value)


# ---------------------------------------------------------------------------
# S1: Foreshadow ledger and resolution reminders (#16)
# ---------------------------------------------------------------------------


ForeshadowImportance = Literal["高", "中", "低"]
ForeshadowStatus = Literal["未回收", "已回收", "已废弃"]


class ForeshadowEntry(ContractModel):
    """One authoritative table row with a reversible planted-chapter excerpt."""

    id: str = Field(pattern=r"^f-[0-9a-f]{12}$")
    type: str = Field(min_length=1, max_length=50)
    planted_chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    planted_excerpt: str = Field(min_length=1, max_length=2_000)
    entity_refs: list[str] = Field(default_factory=list)
    expected_volume: str = Field(default="", max_length=100)
    expected_chapter_start: int | None = Field(default=None, ge=1)
    expected_chapter_end: int | None = Field(default=None, ge=1)
    importance: ForeshadowImportance = "中"
    status: ForeshadowStatus = "未回收"
    resolved_chapter_id: str | None = Field(default=None, pattern=r"^c-[0-9]+$")
    notes: str = Field(default="", max_length=4_000)

    @model_validator(mode="after")
    def validate_ranges_and_resolution(self):
        """Keep expected ranges and resolution state internally consistent."""

        starts = self.expected_chapter_start
        ends = self.expected_chapter_end
        if (starts is None) != (ends is None) or (
            starts is not None and ends is not None and starts > ends
        ):
            raise ValueError("Expected chapter range must be complete and ordered")
        if self.status == "已回收" and not self.resolved_chapter_id:
            raise ValueError("A resolved foreshadow requires a resolution chapter")
        if self.status != "已回收" and self.resolved_chapter_id:
            raise ValueError("Only a resolved foreshadow can have a resolution chapter")
        if not self.planted_excerpt.strip():
            raise ValueError("Planted excerpt must not be blank")
        return self


class ForeshadowCreateRequest(ContractModel):
    type: str = Field(min_length=1, max_length=50)
    planted_chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    planted_excerpt: str = Field(min_length=1, max_length=2_000)
    entity_refs: list[str] = Field(default_factory=list)
    expected_volume: str = Field(default="", max_length=100)
    expected_chapter_start: int | None = Field(default=None, ge=1)
    expected_chapter_end: int | None = Field(default=None, ge=1)
    importance: ForeshadowImportance = "中"
    notes: str = Field(default="", max_length=4_000)


class ForeshadowUpdateRequest(ContractModel):
    type: str | None = Field(default=None, min_length=1, max_length=50)
    planted_chapter_id: str | None = Field(default=None, pattern=r"^c-[0-9]+$")
    planted_excerpt: str | None = Field(default=None, min_length=1, max_length=2_000)
    entity_refs: list[str] | None = None
    expected_volume: str | None = Field(default=None, max_length=100)
    expected_chapter_start: int | None = Field(default=None, ge=1)
    expected_chapter_end: int | None = Field(default=None, ge=1)
    importance: ForeshadowImportance | None = None
    notes: str | None = Field(default=None, max_length=4_000)

    @model_validator(mode="after")
    def validate_change(self):
        if not self.model_fields_set:
            raise ValueError("A foreshadow update requires at least one field")
        return self


class ForeshadowResolutionRequest(ContractModel):
    resolved_chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    confirmation: str = Field(min_length=1)


class ForeshadowView(ContractModel):
    entry: ForeshadowEntry
    planted_paragraph: int | None = Field(default=None, ge=0)
    due: bool = False


# ---------------------------------------------------------------------------
# S1: Minimal rule-based consistency checks (#10-min)
# ---------------------------------------------------------------------------


class ConsistencyIssue(ContractModel):
    """One deterministic rule finding; it is not a semantic review conclusion."""

    severity: Literal["error", "warning"]
    code: str
    message: str
    chapter_id: str | None = None
    entity_id: str | None = None
    quote: str = ""


ConsistencyInputKey = Literal["settings", "cards", "foreshadows", "summaries"]


class ConsistencyInputStatus(ContractModel):
    """Readiness of one consistency input category before rules may run."""

    key: ConsistencyInputKey
    label: str
    count: int = Field(ge=0)
    ready: bool


class ConsistencyReadiness(ContractModel):
    """Gate that keeps noisy rule output hidden until all four inputs exist."""

    ready: bool
    missing: list[ConsistencyInputKey] = Field(default_factory=list)
    inputs: list[ConsistencyInputStatus] = Field(default_factory=list)


class ConsistencyReport(ContractModel):
    """An ephemeral rules-only report bound to the exact checked chapter bodies."""

    chapter_id: str | None = None
    source_hashes: dict[str, str]
    generated_at: datetime
    mode: Literal["rules"] = "rules"
    checked_chapter_count: int = Field(ge=0)
    readiness: ConsistencyReadiness
    issues: list[ConsistencyIssue] = Field(default_factory=list)


class ConsistencyCheckRequest(ContractModel):
    chapter_id: str | None = Field(default=None, pattern=r"^c-[0-9]+$")


class ConsistencyAiCheckRequest(PromptTemplateFields):
    """P2-17: explicit-consent semantic consistency review; advisory only."""

    chapter_id: str | None = Field(default=None, pattern=r"^c-[0-9]+$")
    focus: str = Field(default="", max_length=300)
    consent_send_context: bool = False

    @model_validator(mode="after")
    def validate_focus(self):
        if self.focus and not self.focus.strip():
            raise ValueError("Focus must not be blank")
        return self


class ConsistencyAiCheckResult(ContractModel):
    """Rule report plus optional model suspicious points over saved chapter text."""

    chapter_id: str | None = None
    checked_chapter_count: int = Field(ge=0)
    source_hashes: dict[str, str]
    generated_at: datetime
    rule_report: ConsistencyReport
    findings: list[ReviewFinding] = Field(default_factory=list)
    cited_entries: list[str] = Field(default_factory=list)
    latency_ms: int = Field(ge=0)
    model: str
    total_tokens: int = Field(ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    context_preview: ContextPreview
    note: str = ""


# ---------------------------------------------------------------------------
# S1: Read-only paragraph/sentence/inline version comparison (#12-full)
# ---------------------------------------------------------------------------


DiffOperationKind = Literal["equal", "insert", "delete", "replace"]


class InlineDiff(ContractModel):
    """A Unicode-code-point range within one compared sentence pair."""

    op: DiffOperationKind
    left_start: int = Field(ge=0)
    left_end: int = Field(ge=0)
    right_start: int = Field(ge=0)
    right_end: int = Field(ge=0)
    left_text: str
    right_text: str


class SentenceDiff(ContractModel):
    op: DiffOperationKind
    left_start: int = Field(ge=0)
    left_end: int = Field(ge=0)
    right_start: int = Field(ge=0)
    right_end: int = Field(ge=0)
    left_text: str
    right_text: str
    inline: list[InlineDiff] = Field(default_factory=list)


class ParagraphDiff(ContractModel):
    op: DiffOperationKind
    left_start: int = Field(ge=0)
    left_end: int = Field(ge=0)
    right_start: int = Field(ge=0)
    right_end: int = Field(ge=0)
    left_text: str
    right_text: str
    sentences: list[SentenceDiff] = Field(default_factory=list)


class ComparisonSide(ContractModel):
    source: Literal["snapshot", "current"]
    snapshot_id: str | None = None
    label: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    word_count: int = Field(ge=0)


class ComparisonStats(ContractModel):
    equal_paragraphs: int = Field(default=0, ge=0)
    added_paragraphs: int = Field(default=0, ge=0)
    deleted_paragraphs: int = Field(default=0, ge=0)
    changed_paragraphs: int = Field(default=0, ge=0)


class VersionComparison(ContractModel):
    """A read-only diff; it never implies merge, adoption, or rollback."""

    chapter_id: str
    left: ComparisonSide
    right: ComparisonSide
    operations: list[ParagraphDiff]
    stats: ComparisonStats


# ---------------------------------------------------------------------------
# 1.2 T1-4: setting cold start — extract proper-name candidates from prose.
# Candidates are always suggestions; only an explicit adopt writes the bible.
# ---------------------------------------------------------------------------


class ColdStartCategory(str, Enum):
    """The four candidate kinds named in the 1.2 plan; mapped to entry types."""

    CHARACTER = "character"  # 人名
    PLACE = "place"  # 地名
    FACTION = "faction"  # 势力
    SKILL = "skill"  # 功法 / 规则


COLD_START_CATEGORY_TYPE: dict[ColdStartCategory, SettingEntryType] = {
    ColdStartCategory.CHARACTER: SettingEntryType.CHARACTER,
    ColdStartCategory.PLACE: SettingEntryType.WORLDVIEW,
    ColdStartCategory.FACTION: SettingEntryType.WORLDVIEW,
    ColdStartCategory.SKILL: SettingEntryType.RULE,
}


class NameCandidate(ContractModel):
    """One proper-name suggestion derived from saved chapter prose."""

    key: str = Field(min_length=1, max_length=300)
    name: str = Field(min_length=1, max_length=200)
    category: ColdStartCategory
    type: SettingEntryType
    count: int = Field(ge=1)
    samples: list[str] = Field(default_factory=list)


class ColdStartScanResult(ContractModel):
    """Read-only scan result; nothing here has been written to the bible."""

    candidates: list[NameCandidate] = Field(default_factory=list)
    chapters_scanned: int = Field(ge=0)
    words_scanned: int = Field(ge=0)
    ignored_count: int = Field(ge=0)


class ColdStartPick(ContractModel):
    """A single candidate the author chose to adopt, with its confirmed type."""

    key: str = Field(min_length=1, max_length=300)
    name: str = Field(min_length=1, max_length=200)
    type: SettingEntryType


class ColdStartApplyRequest(ContractModel):
    """Explicit adopt / ignore decisions; both lists are optional."""

    adopt: list[ColdStartPick] = Field(default_factory=list)
    ignore: list[str] = Field(default_factory=list)


class ColdStartApplyResult(ContractModel):
    """Authoritative bible after adoption, plus what took effect."""

    bible: BibleDocumentResponse
    adopted: list[str] = Field(default_factory=list)
    ignored: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------

__all__ = [
    "SettingEntryType",
    "SettingEntry",
    "BibleDocument",
    "BibleDocumentResponse",
    "HealthIssue",
    "HealthReport",
    "DerivativeInfo",
    "SettingEntryCreateRequest",
    "SettingEntryUpdateRequest",
    "SettingEntryDeleteRequest",
    "MemoDocument",
    "MemoUpdateRequest",
    "MemoItem",
    "MemoListDocument",
    "MemoCreateRequest",
    "MemoItemUpdateRequest",
    "MemoDeleteRequest",
    "EmergenceLedgerKind",
    "EmergenceLedgerStatus",
    "EmergenceDeltaOp",
    "EmergenceLedgerEntry",
    "EmergenceCharacterState",
    "EmergenceAction",
    "EmergenceLedgerDelta",
    "EmergenceCollision",
    "EmergencePreview",
    "EmergenceRun",
    "EmergenceAdoptionRecord",
    "EmergenceState",
    "EmergenceLibraryCharacter",
    "EmergenceView",
    "EmergenceStateUpdateRequest",
    "EmergenceSyncRequest",
    "EmergenceGenerateRequest",
    "EmergenceDiscardRequest",
    "EmergenceAdoptRequest",
    "EmergenceAdoptResult",
    "OutlineChapter",
    "OutlineVolume",
    "OutlineDocument",
    "OutlineUpdateRequest",
    "ChapterCardStatus",
    "ChapterCard",
    "ChapterCardUpsertRequest",
    "MaterialRecord",
    "MaterialView",
    "MaterialWriteResult",
    "MaterialDeleteResult",
    "MaterialCreateRequest",
    "MaterialUpdateRequest",
    "SearchResult",
    "SearchIndexStatus",
    "NameMatchRequest",
    "NameMatch",
    "SummaryKind",
    "SummaryOrigin",
    "SummaryItem",
    "SummaryCandidate",
    "SummaryDocument",
    "SummaryView",
    "SummaryWriteResult",
    "SummaryGenerateRequest",
    "SummaryManualUpdateRequest",
    "SummaryCandidateAdoptionRequest",
    "re_full_hash",
    "ForeshadowImportance",
    "ForeshadowStatus",
    "ForeshadowEntry",
    "ForeshadowCreateRequest",
    "ForeshadowUpdateRequest",
    "ForeshadowResolutionRequest",
    "ForeshadowView",
    "ConsistencyIssue",
    "ConsistencyInputKey",
    "ConsistencyInputStatus",
    "ConsistencyReadiness",
    "ConsistencyReport",
    "ConsistencyCheckRequest",
    "ConsistencyAiCheckRequest",
    "ConsistencyAiCheckResult",
    "DiffOperationKind",
    "InlineDiff",
    "SentenceDiff",
    "ParagraphDiff",
    "ComparisonSide",
    "ComparisonStats",
    "VersionComparison",
    "ColdStartCategory",
    "COLD_START_CATEGORY_TYPE",
    "NameCandidate",
    "ColdStartScanResult",
    "ColdStartPick",
    "ColdStartApplyRequest",
    "ColdStartApplyResult",
]
