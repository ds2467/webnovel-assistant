"""Strict API and domain contracts shared by S0 services."""

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


CURRENT_SCHEMA_VERSION = 2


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


class BackupSettings(ContractModel):
    targets: list[str] = Field(default_factory=list)
    interval: int = 15
    last_run_at: datetime | None = None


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
    grant: WriteGrant = Field(exclude=True)


class SessionInfo(ContractModel):
    project_id: UUID
    page_token: str
    csrf_token: str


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


class ChapterCreateRequest(ContractModel):
    title: str = Field(min_length=1, max_length=300)
    volume: str = Field(default="卷一", min_length=1, max_length=100)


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


class GrantIssueRequest(ContractModel):
    kind: Literal["export", "backup", "restore"]
    root: str = Field(min_length=1)


class GrantToken(ContractModel):
    token: str


class ExportRequest(ContractModel):
    chapter_ids: list[str] = Field(min_length=1)
    destination: str = Field(min_length=1)
    one_time_grant: str = Field(min_length=1)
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
    fault_domain: Literal["same-volume", "unverified"]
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
