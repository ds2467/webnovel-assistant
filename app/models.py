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


class AIBudgetExceededError(WorkbenchError):
    """Today's or this month's configured AI budget has been used up."""

    def __init__(self, message: str):
        super().__init__("AI_BUDGET_EXCEEDED", message, 422)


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
    auto_enabled: bool = False
    auto_dir: str | None = None
    auto_keep: int = Field(default=5, ge=1, le=30)
    last_auto_date: str | None = None
    last_auto_error: str = ""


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
    auto_enabled: bool = False
    auto_dir: str | None = None
    auto_keep: int = Field(default=5, ge=1, le=30)
    last_auto_date: str | None = None
    last_auto_error: str = ""


class BackupSettingsUpdateRequest(ContractModel):
    """Enable/disable the daily first-open automatic backup."""

    auto_enabled: bool
    auto_dir: str | None = None
    auto_keep: int = Field(default=5, ge=1, le=30)
    one_time_grant: str | None = None


class ProjectConfig(ContractModel):
    project_id: UUID
    name: str = Field(min_length=1, max_length=200)
    series_id: str | None = None
    paths: dict[str, str] = Field(default_factory=dict)
    model_profiles: dict[str, dict] = Field(default_factory=dict)
    backup: BackupSettings = Field(default_factory=BackupSettings)
    platform: Platform = Platform.TOMATO
    description: str = Field(default="", max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=12)
    target_words: int | None = Field(default=None, ge=0, le=10_000_000)
    daily_goal_words: int | None = Field(default=None, ge=0, le=100_000)
    volume_order: list[str] = Field(default_factory=list, max_length=200)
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
    created_at: datetime | None = None
    pinned: bool = False
    archived: bool = False


class ProjectCreateRequest(ContractModel):
    root: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=200)
    platform: Platform = Platform.TOMATO


class ProjectRenameRequest(ContractModel):
    name: str = Field(min_length=1, max_length=200)


class ProjectMetadataUpdate(ContractModel):
    """Partial metadata update; only fields present in the payload are changed."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    tags: list[str] | None = Field(default=None, max_length=12)
    target_words: int | None = Field(default=None, ge=0, le=10_000_000)
    daily_goal_words: int | None = Field(default=None, ge=0, le=100_000)


class ProjectDeleteRequest(ContractModel):
    confirmation: str
    delete_files: bool = False
    confirm_name: str = ""


class ProjectOverview(ContractModel):
    project_id: UUID
    name: str
    root: str
    platform: Platform
    schema_version: int
    created_at: datetime | None = None
    chapter_count: int = Field(default=0, ge=0)
    total_words: int = Field(default=0, ge=0)
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    target_words: int | None = None
    daily_goal_words: int | None = None


class VolumeInfo(ContractModel):
    name: str
    order: int = Field(ge=0)
    chapter_count: int = Field(default=0, ge=0)
    word_count: int = Field(default=0, ge=0)


class VolumeCreateRequest(ContractModel):
    name: str = Field(min_length=1, max_length=100)


class VolumeRenameRequest(ContractModel):
    name: str = Field(min_length=1, max_length=100)


class VolumeReorderRequest(ContractModel):
    names: list[str] = Field(min_length=1, max_length=200)


class ChapterMoveRequest(ContractModel):
    volume: str = Field(min_length=1, max_length=100)
    position: int = Field(default=0, ge=0)


class PathRepairResult(ContractModel):
    """Result of moving chapter files back to their canonical volume/order paths."""

    repaired: int = Field(ge=0)
    chapter_ids: list[str] = Field(default_factory=list)


class DailyWritingStat(ContractModel):
    date: str
    words: int = Field(default=0, ge=0)
    net_words: int = Field(default=0)
    writes: int = Field(default=0, ge=0)


class WritingStats(ContractModel):
    total_words: int = Field(ge=0)
    chapter_count: int = Field(ge=0)
    finished_count: int = Field(ge=0)
    draft_count: int = Field(ge=0)
    target_words: int | None = None
    daily_goal_words: int | None = None
    today_words: int = Field(ge=0)
    week_words: int = Field(ge=0)
    streak_days: int = Field(ge=0)
    progress_percent: float = Field(ge=0)
    days: list[DailyWritingStat] = Field(default_factory=list)


class ShelfEntry(ContractModel):
    """App-level shelf state for one registered project (pin / archive)."""

    pinned: bool = False
    archived: bool = False
    pinned_at: datetime | None = None


class ShelfDocument(ContractModel):
    schema_version: int = 1
    entries: dict[str, ShelfEntry] = Field(default_factory=dict)


class ShelfStateUpdate(ContractModel):
    pinned: bool | None = None
    archived: bool | None = None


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
    title: str | None = Field(default=None, min_length=1, max_length=300)
    status: Literal["草稿", "定稿"] | None = None

    @model_validator(mode="after")
    def require_change(self):
        if self.title is None and self.status is None:
            raise ValueError("title or status is required")
        return self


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
    name: str = Field(default="", max_length=100)
    file_hash: str
    segment_hashes: list[str]
    path: str
    tx_id: str | None = None


class SnapshotRequest(ContractModel):
    reason: str = Field(default="manual", min_length=1, max_length=200)


class SnapshotRenameRequest(ContractModel):
    name: str = Field(min_length=1, max_length=100)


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
    # True when the source model stopped at its output-token limit: the text may
    # be cut mid-sentence, so adoption must not silently replace the manuscript.
    truncated: bool = False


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


ExportFormat = Literal["markdown", "txt", "docx", "epub"]


class ExportRequest(ContractModel):
    chapter_ids: list[str] = Field(min_length=1)
    destination: str = Field(min_length=1)
    one_time_grant: str = Field(min_length=1)
    format: ExportFormat = "markdown"
    overwrite_confirmation: str | None = None
    include_outline: bool = False
    include_settings: bool = False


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


class AutoBackupResult(ContractModel):
    ran: bool
    backup: BackupResult | None = None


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


class MemoDocument(ContractModel):
    """Author memo stored at 01-设定/备忘录.md and injected into AI context."""

    content: str = ""
    source_hash: str = ""


class MemoUpdateRequest(ContractModel):
    content: str = Field(default="", max_length=50000)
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
# Studio framework: TXT-only book import into a newly opened work.
# ---------------------------------------------------------------------------

TXT_IMPORT_MAX_CHARS = 2_000_000
DOCUMENT_IMPORT_BASE64_MAX_CHARS = 8_000_000
ImportFormat = Literal["txt", "markdown", "docx"]


class TxtImportRequest(ContractModel):
    """Plain-text manuscript read by the client; the server only stores chapters."""

    filename: str = Field(min_length=1, max_length=260)
    content: str = Field(min_length=1, max_length=TXT_IMPORT_MAX_CHARS)


class DocumentImportRequest(ContractModel):
    """TXT / Markdown text or DOCX base64 uploaded for parsing and import."""

    filename: str = Field(min_length=1, max_length=260)
    content: str = Field(default="", max_length=TXT_IMPORT_MAX_CHARS)
    content_base64: str = Field(default="", max_length=DOCUMENT_IMPORT_BASE64_MAX_CHARS)

    @model_validator(mode="after")
    def validate_source(self):
        if bool(self.content) == bool(self.content_base64):
            raise ValueError("content 与 contentBase64 必须二选一")
        return self


class DocumentImportChapterPreview(ContractModel):
    title: str
    char_count: int = Field(ge=0)
    preview: str = ""


class DocumentImportPreview(ContractModel):
    filename: str
    format: ImportFormat
    chapter_count: int = Field(ge=0)
    total_chars: int = Field(ge=0)
    chapters: list[DocumentImportChapterPreview] = Field(default_factory=list)
    note: str = ""


class TxtImportResult(ContractModel):
    volume: str
    chapter_count: int = Field(ge=0)
    total_words: int = Field(ge=0)
    chapters: list[ChapterMetadata] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Studio local library: author prompts, knowledge cards and UI preferences.
# Persisted as plain JSON files under %LOCALAPPDATA%\ShimoWritingWorkbench,
# beside the model credential — never inside a project root, backup or export.
# ---------------------------------------------------------------------------

LIBRARY_CONTENT_MAX_CHARS = 50_000
LIBRARY_TITLE_MAX_CHARS = 120


class PromptCard(ContractModel):
    """One prompt template kept in the local studio library."""

    id: str = Field(pattern=r"^prompt-[0-9a-f]{32}$")
    title: str = Field(min_length=1, max_length=LIBRARY_TITLE_MAX_CHARS)
    category: str = Field(default="", max_length=40)
    content: str = Field(min_length=1, max_length=LIBRARY_CONTENT_MAX_CHARS)
    builtin: bool = False
    updated_at: datetime


class PromptCardInput(ContractModel):
    title: str = Field(min_length=1, max_length=LIBRARY_TITLE_MAX_CHARS)
    category: str = Field(default="", max_length=40)
    content: str = Field(min_length=1, max_length=LIBRARY_CONTENT_MAX_CHARS)

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.title.strip() or not self.content.strip():
            raise ValueError("Prompt title and content must not be blank")
        return self


class KnowledgeCard(ContractModel):
    """One author-written knowledge card kept in the local studio library."""

    id: str = Field(pattern=r"^card-[0-9a-f]{32}$")
    title: str = Field(min_length=1, max_length=LIBRARY_TITLE_MAX_CHARS)
    tag: str = Field(default="", max_length=30)
    content: str = Field(min_length=1, max_length=LIBRARY_CONTENT_MAX_CHARS)
    updated_at: datetime


class KnowledgeCardInput(ContractModel):
    title: str = Field(min_length=1, max_length=LIBRARY_TITLE_MAX_CHARS)
    tag: str = Field(default="", max_length=30)
    content: str = Field(min_length=1, max_length=LIBRARY_CONTENT_MAX_CHARS)

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.title.strip() or not self.content.strip():
            raise ValueError("Knowledge card title and content must not be blank")
        return self


class PromptLibraryDocument(ContractModel):
    """Sole authority at %LOCALAPPDATA%/ShimoWritingWorkbench/library/prompts.json."""

    schema_version: int = 1
    items: list[PromptCard] = Field(default_factory=list)


class KnowledgeLibraryDocument(ContractModel):
    """Sole authority at .../library/knowledge-cards.json."""

    schema_version: int = 1
    items: list[KnowledgeCard] = Field(default_factory=list)


# Right-rail tabs whose dragged width is remembered. Keep in sync with
# frontend/src/useAssistantRail.ts TAB_ORDER.
RAIL_PREFERENCE_TABS = ("materials", "continue", "review", "outline", "deflavor", "draft")
RAIL_WIDTH_MIN = 220
RAIL_WIDTH_MAX = 560


class UiPreferences(ContractModel):
    """Small UI choices that must survive an app restart (not project data)."""

    schema_version: int = 1
    nav_collapsed: bool | None = None
    guide_dismissed: bool | None = None
    rail_widths: dict[str, int] = Field(default_factory=dict)


class UiPreferencesUpdate(ContractModel):
    """Partial update: only the fields present in the payload are changed."""

    nav_collapsed: bool | None = None
    guide_dismissed: bool | None = None
    rail_widths: dict[str, int] | None = None


# ---------------------------------------------------------------------------
# P0-1: selection-scoped AI rewrite (advisory only; never persists prose)
# ---------------------------------------------------------------------------

RewriteAction = Literal["expand", "shrink", "polish", "dialogue", "style"]


class RewritePreviewRequest(ContractModel):
    chapterId: str = Field(pattern=r"^c-[0-9]+$")
    selection: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.selection.strip():
            raise ValueError("Selection must not be blank")
        return self


class RewriteGenerateRequest(PromptTemplateFields):
    chapterId: str = Field(pattern=r"^c-[0-9]+$")
    action: RewriteAction
    selection: str = Field(min_length=1, max_length=2000)
    instruction: str = Field(default="", max_length=300)
    styleTarget: str | None = Field(default=None, max_length=80)
    consentSendContext: bool = False

    @model_validator(mode="after")
    def validate_nonblank(self):
        if not self.selection.strip():
            raise ValueError("Selection must not be blank")
        if self.action == "style" and not (self.styleTarget or "").strip():
            raise ValueError("Style conversion requires a style target")
        return self


class RewriteGenerateResult(ContractModel):
    chapterId: str
    action: RewriteAction
    text: str
    filteredHits: list[BannedHitView] = Field(default_factory=list)
    latencyMs: int = Field(ge=0)
    model: str
    totalTokens: int = Field(ge=0)
    estimatedCostCny: float = Field(default=0, ge=0)
    contextPreview: ContextPreview
    originalChars: int = Field(default=0, ge=0)
    rewrittenChars: int = Field(default=0, ge=0)
    note: str = ""


# ---------------------------------------------------------------------------
# P0-2: local compliance check + deterministic one-click formatting
# ---------------------------------------------------------------------------

TEXT_AUDIT_MAX_CHARS = 200_000


class TextAuditRequest(ContractModel):
    text: str = Field(default="", max_length=TEXT_AUDIT_MAX_CHARS)


class ComplianceIssue(ContractModel):
    category: Literal["risk", "typo", "repetition", "punctuation", "paragraph"]
    severity: Literal["high", "medium", "low"]
    message: str
    excerpt: str = ""
    start: int = Field(default=0, ge=0)
    end: int = Field(default=0, ge=0)
    suggestion: str = ""


class ComplianceCheckResult(ContractModel):
    issueCount: int = Field(default=0, ge=0)
    highCount: int = Field(default=0, ge=0)
    mediumCount: int = Field(default=0, ge=0)
    lowCount: int = Field(default=0, ge=0)
    issues: list[ComplianceIssue] = Field(default_factory=list)


class FormatRequest(ContractModel):
    text: str = Field(default="", max_length=TEXT_AUDIT_MAX_CHARS)
    indent: bool = True
    normalizePunctuation: bool = True
    trimTrailing: bool = True
    collapseBlankLines: bool = True


class FormatResult(ContractModel):
    text: str
    totalParagraphs: int = Field(default=0, ge=0)
    changedParagraphs: int = Field(default=0, ge=0)


# ---------------------------------------------------------------------------
# P0-3: book metadata generators (title / synopsis suggestions)
# ---------------------------------------------------------------------------

BookMetaKind = Literal["title", "synopsis"]


class BookMetaGenerateRequest(CreativeBriefFields):
    kind: BookMetaKind
    count: int | None = Field(default=None, ge=1, le=10)
    consentSendContext: bool = False


class BookMetaSuggestion(ContractModel):
    text: str
    note: str = ""


class BookMetaGenerateResult(ContractModel):
    kind: BookMetaKind
    items: list[BookMetaSuggestion] = Field(default_factory=list)
    latencyMs: int = Field(ge=0)
    model: str
    totalTokens: int = Field(ge=0)
    estimatedCostCny: float = Field(default=0, ge=0)
    contextPreview: ContextPreview
    note: str = ""


# ---------------------------------------------------------------------------
# P1-4: AI 拆书 (app-level read-only reference analysis, never on the shelf)
# ---------------------------------------------------------------------------

BOOK_ANALYSIS_DELETE_CONFIRMATION = "确认删除"
BOOK_ANALYSIS_MAX_CHARS = 1_500_000


class BookAnalysisImportRequest(ContractModel):
    filename: str = Field(min_length=1, max_length=260)
    content: str = Field(min_length=1)
    title: str = Field(default="", max_length=200)


class BookAnalysisGenerateRequest(ContractModel):
    consent_send_context: bool = False
    instruction: str = Field(default="", max_length=500)


class BookAnalysisCharacter(ContractModel):
    name: str = ""
    role: str = ""
    arc: str = ""


class BookAnalysisReport(ContractModel):
    summary: str = ""
    structure: str = ""
    pacing: str = ""
    characters: list[BookAnalysisCharacter] = Field(default_factory=list)
    hooks: list[str] = Field(default_factory=list)
    style: str = ""
    techniques: list[str] = Field(default_factory=list)
    advice: list[str] = Field(default_factory=list)


class BookAnalysisRecord(ContractModel):
    id: str = Field(pattern=r"^ba-[0-9a-f]{12}$")
    title: str
    filename: str
    char_count: int = Field(ge=0)
    chapter_count: int = Field(ge=0)
    chapter_titles: list[str] = Field(default_factory=list)
    excerpt: str = ""
    text_hash: str
    report: BookAnalysisReport | None = None
    model: str = ""
    total_tokens: int = Field(default=0, ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    created_at: datetime
    updated_at: datetime


class BookAnalysisLibraryDocument(ContractModel):
    items: list[BookAnalysisRecord] = Field(default_factory=list)


class BookAnalysisGenerateResult(ContractModel):
    analysis: BookAnalysisRecord
    latency_ms: int = Field(ge=0)
    model: str
    total_tokens: int = Field(ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    context_preview: ContextPreview
    note: str = ""


BookAnalysisConvertTarget = Literal["settings", "characters", "outline"]


class BookAnalysisConvertRequest(ContractModel):
    """Convert a saved book-analysis report into project bible/outline data."""

    targets: list[BookAnalysisConvertTarget] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def validate_unique_targets(self):
        if len(set(self.targets)) != len(self.targets):
            raise ValueError("targets 不能重复")
        return self


class BookAnalysisConvertResult(ContractModel):
    settings_created: list[str] = Field(default_factory=list)
    characters_created: list[str] = Field(default_factory=list)
    outline_created: bool = False
    outline_volume_title: str = ""
    outline_chapters_created: int = Field(default=0, ge=0)
    skipped: list[str] = Field(default_factory=list)
    note: str = ""


# ---------------------------------------------------------------------------
# P1-5: creative toolbox (golden opening / golden finger & brainstorm / names)
# ---------------------------------------------------------------------------

CreativeKind = Literal["opening", "golden_finger", "names", "outline"]


class CreativeGenerateRequest(CreativeBriefFields):
    kind: CreativeKind
    count: int | None = Field(default=None, ge=1, le=20)
    consent_send_context: bool = False


class CreativeSuggestion(ContractModel):
    text: str
    note: str = ""


class CreativeGenerateResult(ContractModel):
    kind: CreativeKind
    items: list[CreativeSuggestion] = Field(default_factory=list)
    latency_ms: int = Field(ge=0)
    model: str
    total_tokens: int = Field(ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    context_preview: ContextPreview
    note: str = ""


# ---------------------------------------------------------------------------
# Standalone creative studio: free-form idea scratchpad (outside every project)
# ---------------------------------------------------------------------------

CreativeStudioKind = Literal[
    "opening", "golden_finger", "names", "outline",
    "book_title", "book_synopsis", "detailed_outline",
]


class CreativeBibleEntry(ContractModel):
    id: str = Field(default="", max_length=80)
    type: SettingEntryType = SettingEntryType.WORLDVIEW
    name: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=4000)


class CreativeStudioDraft(ContractModel):
    idea: str = Field(default="", max_length=6000)
    working_title: str = Field(default="", max_length=200)
    synopsis: str = Field(default="", max_length=2000)
    memo: str = Field(default="", max_length=6000)
    outline: OutlineDocument = Field(default_factory=OutlineDocument)
    bible_entries: list[CreativeBibleEntry] = Field(default_factory=list, max_length=200)


class CreativeStudioDocument(CreativeStudioDraft):
    updated_at: datetime | None = None


class CreativeStudioGenerateRequest(CreativeBriefFields):
    kind: CreativeStudioKind
    count: int | None = Field(default=None, ge=1, le=20)
    consent_send_context: bool = False
    draft: CreativeStudioDraft = Field(default_factory=CreativeStudioDraft)


class CreativeStudioPreviewRequest(ContractModel):
    draft: CreativeStudioDraft = Field(default_factory=CreativeStudioDraft)
    knowledge_card_ids: list[str] = Field(default_factory=list, max_length=20)
    include_memo: bool | None = None
    reference_entry_ids: list[str] | None = Field(default=None, max_length=100)


# ---------------------------------------------------------------------------
# P2-9: recoverable trash for deleted chapters and local project folders
# ---------------------------------------------------------------------------

TRASH_DELETE_CONFIRMATION = "确认彻底删除"
TrashKind = Literal["chapter", "project"]


class TrashEntry(ContractModel):
    """One recoverable item under the app-level local trash index."""

    trash_id: str = Field(pattern=r"^trash-[0-9a-f]{32}$")
    kind: TrashKind
    title: str = Field(min_length=1, max_length=300)
    project_id: str
    project_name: str = ""
    root: str = ""
    platform: str = "无"
    chapter_id: str | None = Field(default=None, pattern=r"^c-[0-9]+$")
    detail: str = ""
    deleted_at: datetime


class TrashDocument(ContractModel):
    schema_version: int = 1
    entries: list[TrashEntry] = Field(default_factory=list)


class TrashRestoreResult(ContractModel):
    trash_id: str
    kind: TrashKind
    project_id: str
    project_name: str = ""
    chapter_id: str | None = None
    message: str = ""


class CreativeStudioGenerateResult(ContractModel):
    kind: CreativeStudioKind
    items: list[CreativeSuggestion] = Field(default_factory=list)
    latency_ms: int = Field(ge=0)
    model: str
    total_tokens: int = Field(ge=0)
    estimated_cost_cny: float = Field(default=0, ge=0)
    context_preview: ContextPreview
    note: str = ""
