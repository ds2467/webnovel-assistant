"""Project library, shelf, backup settings and writing stats contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from app.contracts.base import BackupFaultDomain, CURRENT_SCHEMA_VERSION, ContractModel, Platform, WriteGrant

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

__all__ = [
    "BackupSettings",
    "BackupStatus",
    "BackupSettingsUpdateRequest",
    "ProjectConfig",
    "ProjectContext",
    "SessionInfo",
    "ProjectSummary",
    "ProjectCreateRequest",
    "ProjectRenameRequest",
    "ProjectMetadataUpdate",
    "ProjectDeleteRequest",
    "ProjectOverview",
    "VolumeInfo",
    "VolumeCreateRequest",
    "VolumeRenameRequest",
    "VolumeReorderRequest",
    "ChapterMoveRequest",
    "PathRepairResult",
    "DailyWritingStat",
    "WritingStats",
    "ShelfEntry",
    "ShelfDocument",
    "ShelfStateUpdate",
]
