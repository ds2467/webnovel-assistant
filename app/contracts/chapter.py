"""Chapter, editing, recovery, snapshot, candidate, grant and backup contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from app.contracts.base import BackupFaultDomain, ContractModel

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


ChapterStatus = Literal["草稿", "修改中", "定稿", "已发布"]


class ChapterMetadata(ContractModel):
    id: str = Field(pattern=r"^c-[0-9]+$")
    title: str = Field(min_length=1, max_length=300)
    volume: str = Field(min_length=1, max_length=100)
    order: int = Field(ge=1)
    word_count: int = Field(default=0, ge=0)
    status: ChapterStatus = "草稿"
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
    # Chapter IDs are generated as ``c-<digits>``; constraining the shape keeps
    # path fragments ("../") out of recovery log/quarantine path construction.
    chapter_id: str | None = Field(default=None, max_length=80, pattern=r"^c-[A-Za-z0-9]+$")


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
    status: ChapterStatus | None = None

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

__all__ = [
    "TextOperation",
    "ProvenanceOperation",
    "EditBatch",
    "RecoveryReceipt",
    "SaveResult",
    "FileState",
    "JournalStatus",
    "JournalOperation",
    "JournalRecord",
    "TransactionResult",
    "ProvenanceSpan",
    "ChapterProvenance",
    "ChapterStatus",
    "ChapterMetadata",
    "ChapterRecord",
    "RecoveryCandidate",
    "RecoveryHealthReport",
    "RecoveryDisposeRequest",
    "RecoveryDisposeResult",
    "ConflictCopy",
    "ConflictDisposeRequest",
    "ConflictDisposeResult",
    "ConflictResolutionRequest",
    "QuarantineDisposeRequest",
    "ChapterCreateRequest",
    "ChapterUpdateRequest",
    "ChapterDeleteRequest",
    "ConfirmationRequest",
    "Snapshot",
    "SnapshotRequest",
    "SnapshotRenameRequest",
    "RollbackRequest",
    "CandidateSource",
    "CandidateStatus",
    "CandidateMode",
    "CandidateAdoption",
    "TextCandidate",
    "CandidateDocument",
    "CandidateView",
    "CandidateCreateRequest",
    "CandidateAdoptRequest",
    "CandidateRollbackRequest",
    "CandidateAdoptResult",
    "CandidateRollbackResult",
    "GrantIssueRequest",
    "GrantToken",
    "ExportFormat",
    "ExportRequest",
    "ExportResult",
    "BackupRequest",
    "BackupResult",
    "AutoBackupResult",
    "BackupRestoreRequest",
    "RestoreResult",
    "BackupLookupRequest",
]
