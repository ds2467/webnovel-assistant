"""Strict API and domain contracts shared by S0 services."""

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


CURRENT_SCHEMA_VERSION = 2

# Recovery-data failure codes. All are surfaced with HTTP 409 but carry a
# distinct machine code so a client can route them to the quarantine/dispose
# workflow rather than treating them as an ordinary stale-file conflict.
RECOVERY_LOG_INVALID = "RECOVERY_LOG_INVALID"
RECOVERY_CHAIN_BROKEN = "RECOVERY_CHAIN_BROKEN"
RECOVERY_CHECKSUM_MISMATCH = "RECOVERY_CHECKSUM_MISMATCH"
RECOVERY_CHECKPOINT_INVALID = "RECOVERY_CHECKPOINT_INVALID"
RECOVERY_BASE_HASH_MISMATCH = "RECOVERY_BASE_HASH_MISMATCH"
RECOVERY_CONTENT_HASH_MISMATCH = "RECOVERY_CONTENT_HASH_MISMATCH"
RECOVERY_RESULT_HASH_MISMATCH = "RECOVERY_RESULT_HASH_MISMATCH"
RECOVERY_SEQUENCE_MISMATCH = "RECOVERY_SEQUENCE_MISMATCH"
RECOVERY_NO_CANDIDATE = "RECOVERY_NO_CANDIDATE"


class WorkbenchError(Exception):
    """Safe application error exposed without internal stack details."""

    def __init__(self, code: str, message: str, status_code: int):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class AuthenticationError(WorkbenchError):
    def __init__(self, message: str = "Authentication required"):
        super().__init__("SESSION_UNAUTHENTICATED", message, 401)


class AuthorizationError(WorkbenchError):
    def __init__(self, message: str = "Write operation is not authorized"):
        super().__init__("WRITE_NOT_AUTHORIZED", message, 403)


class NotFoundError(WorkbenchError):
    def __init__(self, message: str = "Resource not found"):
        super().__init__("RESOURCE_NOT_FOUND", message, 404)


class ConflictError(WorkbenchError):
    def __init__(self, message: str = "Resource has changed"):
        super().__init__("STALE_FILE", message, 409)


class RecoveryDataError(ConflictError):
    """Recovery artifacts are damaged or cannot be safely replayed.

    It stays a ConflictError subclass so existing ``except ConflictError``
    guards keep working, while exposing a distinct machine-readable code that
    lets clients offer an explicit quarantine/dispose action instead of
    mislabelling every 409 as an ordinary version conflict.
    """

    def __init__(self, code: str, message: str):
        WorkbenchError.__init__(self, code, message, 409)


class BusinessRuleError(WorkbenchError):
    def __init__(self, message: str):
        super().__init__("BUSINESS_RULE_FAILED", message, 422)


class ContractModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        alias_generator=to_camel,
    )


class Platform(str, Enum):
    TOMATO = "番茄"
    NONE = "无"


class GrantKind(str, Enum):
    PROJECT = "project"
    BACKUP = "backup"
    EXPORT = "export"
    RESTORE = "restore"


class WriteGrant(ContractModel):
    """Server-issued grant bound to one operation and canonical root."""

    token: str
    kind: GrantKind
    root: Path
    created_at: datetime
    expires_at: datetime | None = None
    one_time: bool = False
    revoked: bool = False
    used: bool = False

    def assert_valid(self) -> None:
        """Reject revoked, expired, or already consumed grants."""

        if self.revoked or (self.one_time and self.used):
            raise AuthorizationError("Write grant is revoked or already consumed")
        if self.expires_at and datetime.now(timezone.utc) >= self.expires_at:
            raise AuthorizationError("Write grant has expired")

    def consume(self) -> None:
        """Consume a one-time grant only after its operation succeeds."""

        self.assert_valid()
        if self.one_time:
            self.used = True


BackupFaultDomain = Literal["same-volume", "same-disk", "independent-disk", "unverified"]


class BackupSettings(ContractModel):
    targets: list[str] = Field(default_factory=list)
    interval: int = 15
    last_run_at: datetime | None = None
    last_backup_id: str | None = None
    last_kind: Literal["full", "incremental"] | None = None
    last_target: str | None = None
    last_fault_domain: BackupFaultDomain | None = None
    last_independent_fault_domain: bool = False
    last_rpo_verified: bool = False


class BackupStatus(ContractModel):
    """Last successful backup summary shown in the workbench."""

    last_success_at: datetime | None = None
    last_backup_id: str | None = None
    last_kind: Literal["full", "incremental"] | None = None
    last_target: str | None = None
    targets: list[str] = Field(default_factory=list)
    fault_domain: BackupFaultDomain | None = None
    independent_fault_domain: bool = False
    rpo_verified: bool = False


class ProjectConfig(ContractModel):
    project_id: UUID
    name: str = Field(min_length=1, max_length=200)
    series_id: str | None = None
    paths: dict[str, str] = Field(default_factory=dict)
    model_profiles: dict[str, dict] = Field(default_factory=dict)
    backup: BackupSettings = Field(default_factory=BackupSettings)
    platform: Platform = Platform.TOMATO
    created_at: datetime
    schema_version: int = CURRENT_SCHEMA_VERSION


class ProjectContext(ContractModel):
    project_id: UUID
    root: Path
    page_session_id: UUID
    schema_version: int
    platform: Platform
    read_only: bool = False
    read_only_reasons: list[str] = Field(default_factory=list)
    grant: WriteGrant = Field(exclude=True)


class SessionInfo(ContractModel):
    project_id: UUID
    page_token: str
    csrf_token: str
    read_only: bool = False
    read_only_reasons: list[str] = Field(default_factory=list)
    recovery_candidates: int = Field(default=0, ge=0)


class ProjectSummary(ContractModel):
    project_id: UUID
    name: str
    root: str
    platform: Platform
    schema_version: int


class ProjectCreateRequest(ContractModel):
    root: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=200)
    platform: Platform = Platform.TOMATO


class TextOperation(ContractModel):
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    text: str = ""

    @model_validator(mode="after")
    def validate_range(self):
        if self.start > self.end:
            raise ValueError("Text operation start must not exceed end")
        return self


class ProvenanceOperation(ContractModel):
    origin: Literal["human", "unknown"]
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    new_end: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_range(self):
        if self.start > self.end or self.new_end < self.start:
            raise ValueError("Invalid provenance operation range")
        return self


class EditBatch(ContractModel):
    base_file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    editor_revision: int = Field(ge=0)
    text_ops: list[TextOperation] = Field(min_length=1)
    provenance_ops: list[ProvenanceOperation] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_operation_counts(self):
        if len(self.text_ops) != len(self.provenance_ops):
            raise ValueError("Text and provenance operation counts must match")
        return self


class RecoveryReceipt(ContractModel):
    seq: int
    request_hash: str
    result_seq: int
    checksum: str
    editor_revision: int


class SaveResult(ContractModel):
    file_hash: str
    content_hash: str
    last_applied_seq: int


class FileState(str, Enum):
    ABSENT = "absent"
    PRESENT = "present"


class JournalStatus(str, Enum):
    PREPARED = "prepared"
    APPLYING = "applying"
    COMMITTED = "committed"
    ROLLED_BACK = "rolledBack"


class JournalOperation(ContractModel):
    op: Literal["create", "update", "delete"]
    path: str
    before_state: FileState
    after_state: FileState
    before_hash: str | None = None
    before_snapshot_id: str | None = None
    after_content: str | None = None
    after_hash: str | None = None

    @model_validator(mode="after")
    def validate_states(self):
        if self.before_state == FileState.PRESENT and not self.before_hash:
            raise ValueError("Present before-state requires beforeHash")
        if self.after_state == FileState.PRESENT:
            if self.after_content is None or not self.after_hash:
                raise ValueError("Present after-state requires afterContent and afterHash")
        if self.before_state == FileState.ABSENT and self.before_hash:
            raise ValueError("Absent before-state cannot have beforeHash")
        if self.after_state == FileState.ABSENT and (self.after_content or self.after_hash):
            raise ValueError("Absent after-state cannot have content or afterHash")
        return self


class JournalRecord(ContractModel):
    tx_id: str
    started_at: datetime
    status: JournalStatus
    ops: list[JournalOperation] = Field(min_length=1)


class TransactionResult(ContractModel):
    tx_id: str
    status: JournalStatus
    after_hashes: dict[str, str | None]


class ProvenanceSpan(ContractModel):
    span_id: str
    start_offset: int = Field(ge=0)
    end_offset: int = Field(ge=0)
    text_hash: str
    origin: Literal["human", "ai", "ai-edited", "unknown"]
    candidate_id: str | None = None
    adopted_text: str | None = None
    adopted_text_hash: str | None = None
    edit_ratio: float = Field(default=0, ge=0)
    word_count: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_nonempty_range(self):
        if self.start_offset >= self.end_offset:
            raise ValueError("A provenance span must be non-empty")
        return self


class ChapterProvenance(ContractModel):
    chapter_id: str
    spans: list[ProvenanceSpan] = Field(default_factory=list)
    last_applied_seq: int = Field(default=0, ge=0)
    updated_at: datetime


class ChapterMetadata(ContractModel):
    id: str = Field(pattern=r"^c-[0-9]+$")
    title: str = Field(min_length=1, max_length=300)
    volume: str = Field(min_length=1, max_length=100)
    order: int = Field(ge=1)
    word_count: int = Field(default=0, ge=0)
    status: Literal["草稿", "定稿"] = "草稿"
    characters: list[str] = Field(default_factory=list)
    pov: str = ""
    location: list[str] = Field(default_factory=list)
    date_in_story: str = ""
    foreshadow_ids: list[str] = Field(default_factory=list)
    ai_assisted_count: int = Field(default=0, ge=0)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    last_applied_seq: int = Field(default=0, ge=0)
    updated_at: datetime


class ChapterRecord(ContractModel):
    metadata: ChapterMetadata
    body: str
    relative_path: str
    file_hash: str


class RecoveryCandidate(ContractModel):
    chapter_id: str
    body: str
    spans: list[ProvenanceSpan]
    last_applied_seq: int
    base_file_hash: str


class RecoveryHealthReport(ContractModel):
    """Per-chapter recovery state used to render diagnostics and disposal UI."""

    chapter_id: str
    state: Literal["clean", "recoverable", "invalid"]
    code: str = ""
    message: str = ""


class RecoveryDisposeRequest(ContractModel):
    """Explicit second-confirmation request to quarantine damaged recovery data."""

    confirmation: str = Field(min_length=1)
    chapter_id: str | None = None


class RecoveryDisposeResult(ContractModel):
    """Outcome of quarantining recovery data; disk chapters are never changed."""

    confirmation: str
    chapter_id: str | None = None
    quarantined_files: list[str] = Field(default_factory=list)
    remaining_invalid: int = 0
    read_only: bool = False
    read_only_reasons: list[str] = Field(default_factory=list)


class ConflictCopy(ContractModel):
    """A preserved both-versions conflict artifact awaiting author disposal."""

    name: str
    size: int = Field(ge=0)
    modified_at: str


class ConflictDisposeRequest(ContractModel):
    """Confirmation plus an optional subset of conflict-copy names to remove."""

    confirmation: str = Field(min_length=1)
    names: list[str] | None = None


class ConflictDisposeResult(ContractModel):
    confirmation: str
    removed: list[str] = Field(default_factory=list)
    remaining: int = 0


class ConflictResolutionRequest(ContractModel):
    """Explicit way out of a chapter frozen by an external change.

    ``keep_disk`` drops the in-memory edits (quarantined, never deleted) and
    keeps the Markdown file as-is. ``keep_memory`` overwrites the Markdown file
    with the in-memory draft after a second confirmation phrase, and preserves
    the previous disk version as a new conflict copy first.
    """

    resolution: Literal["keep_disk", "keep_memory"]
    expected_file_hash: str = ""
    confirmation: str = ""


class QuarantineDisposeRequest(ContractModel):
    confirmation: str = Field(min_length=1)
    folders: list[str] | None = None


class ChapterCreateRequest(ContractModel):
    title: str = Field(min_length=1, max_length=300)
    volume: str = Field(default="卷一", min_length=1, max_length=100)


class ChapterUpdateRequest(ContractModel):
    title: str = Field(min_length=1, max_length=300)


class ChapterDeleteRequest(ContractModel):
    confirmation: str


class ConfirmationRequest(ContractModel):
    confirmation: str


class Snapshot(ContractModel):
    snapshot_id: str
    timestamp: datetime
    scope: Literal["chapter"] = "chapter"
    chapter_id: str
    reason: str
    file_hash: str
    segment_hashes: list[str]
    path: str
    tx_id: str | None = None


class SnapshotRequest(ContractModel):
    reason: str = Field(default="manual", min_length=1, max_length=200)


class RollbackRequest(ContractModel):
    snapshot_id: str
    confirmation: str


CandidateSource = Literal["manual", "ai"]
CandidateStatus = Literal["pending", "adopted", "dismissed", "rolled_back"]
CandidateMode = Literal["replace", "append"]


class CandidateAdoption(ContractModel):
    """Record of one adoption so the pre-adoption state can be restored."""

    mode: CandidateMode
    adopted_at: datetime
    snapshot_id: str = Field(pattern=r"^snapshot-[0-9a-f]{32}$")
    before_file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    after_file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    before_body_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    after_body_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class TextCandidate(ContractModel):
    """A proposed chapter text that never touches the manuscript until adopted.

    Candidates live outside the chapter file so a suggestion can be kept,
    compared, dismissed, or adopted without risking the authoritative body.
    """

    candidate_id: str = Field(pattern=r"^cand-[0-9a-f]{32}$")
    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    title: str = Field(default="", max_length=200)
    source: CandidateSource = "manual"
    text: str = Field(min_length=1, max_length=200_000)
    base_file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: CandidateStatus = "pending"
    created_at: datetime
    updated_at: datetime
    adoption: CandidateAdoption | None = None
    rolled_back_at: datetime | None = None


class CandidateDocument(ContractModel):
    """The sole candidate authority; chapter files never embed candidates."""

    candidates: dict[str, TextCandidate] = Field(default_factory=dict)


class CandidateView(ContractModel):
    candidate: TextCandidate
    stale: bool = False


class CandidateCreateRequest(ContractModel):
    text: str = Field(min_length=1, max_length=200_000)
    title: str = Field(default="", max_length=200)
    source: CandidateSource = "manual"

    @model_validator(mode="after")
    def validate_nonblank_text(self):
        if not self.text.strip():
            raise ValueError("Candidate text must not be blank")
        return self


class CandidateAdoptRequest(ContractModel):
    mode: CandidateMode = "replace"
    confirmation: str = Field(min_length=1)


class CandidateRollbackRequest(ContractModel):
    confirmation: str = Field(min_length=1)


class CandidateAdoptResult(ContractModel):
    candidate: TextCandidate
    snapshot_id: str
    file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class CandidateRollbackResult(ContractModel):
    candidate: TextCandidate
    file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class GrantIssueRequest(ContractModel):
    kind: Literal["export", "backup", "restore"]
    root: str = Field(min_length=1)


class GrantToken(ContractModel):
    token: str = Field(min_length=1)


ExportFormat = Literal["markdown", "txt"]


class ExportRequest(ContractModel):
    chapter_ids: list[str] = Field(min_length=1)
    destination: str = Field(min_length=1)
    one_time_grant: str = Field(min_length=1)
    format: ExportFormat = "markdown"
    overwrite_confirmation: str | None = None


class ExportResult(ContractModel):
    path: str
    file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    word_count: int = Field(ge=0)
    chapter_ids: list[str]


class BackupRequest(ContractModel):
    target: str = Field(min_length=1)
    one_time_grant: str = Field(min_length=1)
    kind: Literal["full", "incremental"]
    base_backup_id: str | None = Field(
        default=None, pattern=r"^backup-[0-9a-f]{32}$"
    )

    @model_validator(mode="after")
    def validate_parent(self):
        if self.kind == "full" and self.base_backup_id is not None:
            raise ValueError("A full backup cannot have a parent")
        if self.kind == "incremental" and self.base_backup_id is None:
            raise ValueError("An incremental backup requires a parent")
        return self


class BackupResult(ContractModel):
    backup_id: str
    base_backup_id: str | None
    project_id: UUID
    kind: Literal["full", "incremental"]
    timestamp: datetime
    target: str
    manifest_path: str
    file_count: int = Field(ge=0)
    total_bytes: int = Field(ge=0)
    checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    fault_domain: BackupFaultDomain
    independent_fault_domain: bool
    rpo_verified: bool


class BackupRestoreRequest(ContractModel):
    backup_target: str = Field(min_length=1)
    backup_id: str = Field(pattern=r"^backup-[0-9a-f]{32}$")
    destination: str = Field(min_length=1)
    one_time_grant: str = Field(min_length=1)


class RestoreResult(ContractModel):
    project_id: UUID
    backup_id: str
    destination: str
    file_count: int = Field(ge=0)
    total_bytes: int = Field(ge=0)
    verified: bool


class BackupLookupRequest(ContractModel):
    target: str = Field(min_length=1)
    one_time_grant: str = Field(min_length=1)


# ---------------------------------------------------------------------------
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


class SearchResult(ContractModel):
    """One read-only hit from the rebuildable cross-authority search cache."""

    kind: Literal["chapter", "material", "setting"]
    resource_id: str
    title: str
    volume: str = ""
    snippet: str
    score: float
    content_hash: str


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


class StyleDocument(ContractModel):
    """Sole authority at 12-索引/风格档案.json; never embeds in chapter files."""

    samples: dict[str, StyleSample] = Field(default_factory=dict)
    banned: dict[str, BannedTerm] = Field(default_factory=dict)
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
# 2.0 A13/A14/A15: model gateway configuration, context assembly and budget.
# The API key is NEVER a field in any of these contracts; only non-secret
# settings and masked labels cross the HTTP boundary.
# ---------------------------------------------------------------------------

class ModelConfigSaveRequest(ContractModel):
    provider: str = Field(min_length=1, max_length=40)
    baseUrl: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=120)
    apiKey: str = Field(default="", max_length=512)


class ModelConfigView(ContractModel):
    provider: str
    baseUrl: str
    model: str
    keyConfigured: bool
    keyLabel: str
    stats: dict = Field(default_factory=dict)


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


# A11 draft generation request: a bounded, explicit instruction. The body is
# assembled from the library by the service, not pasted wholesale by the client.
class DraftGenerateRequest(ContractModel):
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


# ---------------------------------------------------------------------------
# 2.0 A11 extension: AI continuation (explicit manuscript tail) and AI review
# (read-only suspicious-point findings with cited entries). Continuation stores
# an AI candidate through the same A9 base; review persists nothing.
# ---------------------------------------------------------------------------

class ContinueGenerateRequest(ContractModel):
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


class ReviewGenerateRequest(ContractModel):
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
CostLedgerOperation = Literal["draft", "continue", "review", "outline", "deflavor"]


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


class CostLedgerDocument(ContractModel):
    """Sole authority at 12-索引/成本台账.json."""

    entries: list[CostLedgerEntry] = Field(default_factory=list)
    totals: CostLedgerTotals = Field(default_factory=CostLedgerTotals)
    dropped_entries: int = Field(default=0, ge=0)
    updated_at: datetime | None = None


class CostLedgerView(ContractModel):
    """API view: all-time totals + newest-first retained entries."""

    totals: CostLedgerTotals
    entries: list[CostLedgerEntry] = Field(default_factory=list)
    dropped_entries: int = Field(default=0, ge=0)
    max_entries: int = Field(ge=0)
    updated_at: datetime | None = None


# ---------------------------------------------------------------------------
# 2.0 right-rail extension: AI detailed outline (advisory only) and AI
# de-flavor (rewrite stored only as an AI candidate; manuscript untouched).
# ---------------------------------------------------------------------------

OUTLINE_SCENE_MAX_BEATS = 8


class OutlineGenerateRequest(ContractModel):
    chapterId: str = Field(pattern=r"^c-[0-9]+$")
    instruction: str = Field(default="", max_length=300)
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


class DeflavorGenerateRequest(ContractModel):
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
# Studio framework: TXT-only book import into a newly opened work.
# ---------------------------------------------------------------------------

TXT_IMPORT_MAX_CHARS = 2_000_000


class TxtImportRequest(ContractModel):
    """Plain-text manuscript read by the client; the server only stores chapters."""

    filename: str = Field(min_length=1, max_length=260)
    content: str = Field(min_length=1, max_length=TXT_IMPORT_MAX_CHARS)


class TxtImportResult(ContractModel):
    volume: str
    chapter_count: int = Field(ge=0)
    total_words: int = Field(ge=0)
    chapters: list[ChapterMetadata] = Field(default_factory=list)
