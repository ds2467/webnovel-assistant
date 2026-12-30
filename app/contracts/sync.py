"""B3: per-chapter incremental sync contracts (local state, remote envelopes, conflicts).

The cloud sync folder is a user-authorized directory synced by a cloud-drive
client. Full backup packages stay as they are; this module adds a per-chapter
exchange so two devices only move chapters that actually changed, merge clean
three-way changes, and preserve both sides in conflict copies when they clash.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.contracts.base import ContractModel
from app.contracts.chapter import ChapterRecord


#: Explicit confirmation phrase required before resolving a sync conflict.
SYNC_CONFLICT_CONFIRMATION = "确认解决同步冲突"

SyncChapterAction = Literal[
    "pushed", "pulled", "merged", "in_sync", "conflict", "skipped"
]
SyncConflictResolution = Literal["keep_local", "keep_remote"]
SyncConflictStatus = Literal["open", "resolved_local", "resolved_remote"]


class SyncChapterState(ContractModel):
    """Last agreed version of one chapter between this device and the sync folder."""

    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    base_hash: str = Field(default="", max_length=64)
    synced_at: datetime | None = None
    remote_revision: int = Field(default=0, ge=0)


class SyncConflict(ContractModel):
    """Both versions preserved when a chapter changed on both sides."""

    conflict_id: str = Field(pattern=r"^sync-[0-9a-f]{32}$")
    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    chapter_title: str = Field(default="", max_length=300)
    base_hash: str = Field(default="", max_length=64)
    local_hash: str = Field(default="", max_length=64)
    remote_hash: str = Field(default="", max_length=64)
    local_copy: str = Field(default="", max_length=300)
    remote_copy: str = Field(default="", max_length=300)
    remote_device_name: str = Field(default="", max_length=120)
    remote_revision: int = Field(default=0, ge=0)
    detected_at: datetime
    status: SyncConflictStatus = "open"
    resolved_at: datetime | None = None
    resolution_note: str = Field(default="", max_length=300)


class SyncRunSummary(ContractModel):
    pushed: int = 0
    pulled: int = 0
    merged: int = 0
    in_sync: int = 0
    conflicts: int = 0
    skipped: int = 0


class SyncDocument(ContractModel):
    """Device-local sync state (``.sync/state.json``), never backed up or synced."""

    format_version: int = 1
    device_id: str = Field(default="", max_length=80)
    device_name: str = Field(default="", max_length=120)
    chapters: dict[str, SyncChapterState] = Field(default_factory=dict)
    conflicts: list[SyncConflict] = Field(default_factory=list)
    last_sync_at: datetime | None = None
    last_result: SyncRunSummary | None = None
    updated_at: datetime | None = None


class SyncChapterEnvelope(ContractModel):
    """One chapter's remote sync file under ``<sync>/<project>/chapters``."""

    format: int = 1
    project_id: UUID
    chapter_id: str = Field(pattern=r"^c-[0-9]+$")
    title: str = Field(default="", max_length=300)
    volume: str = Field(default="", max_length=100)
    order: int = Field(default=1, ge=1)
    revision: int = Field(default=1, ge=1)
    file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    markdown: str = Field(min_length=1)
    written_at: datetime
    writer_device_id: str = Field(default="", max_length=80)
    writer_device_name: str = Field(default="", max_length=120)


class SyncChapterResult(ContractModel):
    chapter_id: str
    title: str = ""
    action: SyncChapterAction
    detail: str = ""
    conflict_id: str = ""
    revision: int = 0


class SyncRunRequest(ContractModel):
    dry_run: bool = False
    device_name: str = Field(default="", max_length=120)


class SyncRunResult(ContractModel):
    project_id: UUID
    synced_at: datetime
    dry_run: bool = False
    device_id: str = ""
    device_name: str = ""
    summary: SyncRunSummary = Field(default_factory=SyncRunSummary)
    chapters: list[SyncChapterResult] = Field(default_factory=list)
    open_conflicts: list[SyncConflict] = Field(default_factory=list)
    note: str = ""


class SyncStatus(ContractModel):
    configured: bool = False
    directory: str | None = None
    device_id: str = ""
    device_name: str = ""
    last_sync_at: datetime | None = None
    last_result: SyncRunSummary | None = None
    local_chapters: int = 0
    remote_chapters: int = 0
    open_conflicts: list[SyncConflict] = Field(default_factory=list)


class SyncConflictResolveRequest(ContractModel):
    resolution: SyncConflictResolution
    confirmation: str = Field(min_length=1)


class SyncConflictResolveResult(ContractModel):
    conflict: SyncConflict
    chapter: ChapterRecord | None = None
    remote_revision: int = 0
    note: str = ""


__all__ = [
    "SYNC_CONFLICT_CONFIRMATION",
    "SyncChapterAction",
    "SyncConflictResolution",
    "SyncConflictStatus",
    "SyncChapterState",
    "SyncConflict",
    "SyncRunSummary",
    "SyncDocument",
    "SyncChapterEnvelope",
    "SyncChapterResult",
    "SyncRunRequest",
    "SyncRunResult",
    "SyncStatus",
    "SyncConflictResolveRequest",
    "SyncConflictResolveResult",
]
