"""Conflict copies, quarantine disposal and conflict resolution (ChapterService mixin)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.domain.provenance import unknown_spans, validate_spans
from app.models import (
    BusinessRuleError,
    ChapterRecord,
    ConflictError,
    FileState,
    ProjectContext,
)
from app.storage.atomic import AtomicFileWriter
from app.storage.locks import LockManager
from app.storage.paths import PathGuard
from app.storage.recovery import RecoveryStore
from app.use_cases.chapter_support import (
    CONFLICT_DISPOSE_CONFIRMATION,
    CONFLICT_RESOLUTION_CONFIRMATION,
    QUARANTINE_DISPOSE_CONFIRMATION,
)


class ConflictService:
    """Mix in preserved-conflict review, quarantine disposal and conflict resolution."""

    def conflict_copies(self, context: ProjectContext) -> list[dict]:
        """List preserved conflict copies for review and explicit disposal."""

        return RecoveryStore(context.root).list_conflicts()

    def dispose_conflicts(
        self,
        context: ProjectContext,
        names: list[str] | None,
        confirmation: str,
    ) -> list[str]:
        """Remove selected (or all) conflict copies after confirmation."""

        if confirmation != CONFLICT_DISPOSE_CONFIRMATION:
            raise BusinessRuleError("清理冲突副本需要显式确认")
        with self._lock:
            return RecoveryStore(context.root).dispose_conflicts(names)

    def read_conflict_copy(self, context: ProjectContext, name: str) -> dict:
        """Expose one preserved artifact for reading and copying."""

        return RecoveryStore(context.root).read_conflict(name)

    def quarantined_recovery(self, context: ProjectContext) -> list[dict]:
        """List quarantined recovery evidence without mutating it."""

        return RecoveryStore(context.root).list_quarantine()

    def dispose_quarantine(
        self,
        context: ProjectContext,
        folders: list[str] | None,
        confirmation: str,
    ) -> list[str]:
        """Delete quarantined evidence only after an explicit second confirmation."""

        if confirmation != QUARANTINE_DISPOSE_CONFIRMATION:
            raise BusinessRuleError("清理隔离区需要显式确认")
        with self._lock:
            return RecoveryStore(context.root).dispose_quarantine(folders)

    def resolve_conflict(
        self,
        context: ProjectContext,
        chapter_id: str,
        resolution: str,
        expected_file_hash: str = "",
        confirmation: str = "",
    ) -> dict:
        """Give a chapter frozen by an external change an explicit way out.

        ``keep_disk`` throws away the unreplayable in-memory edits after moving
        the stale log to quarantine; the Markdown file is never touched, so the
        chapter becomes editable again and the project stops being read-only.

        ``keep_memory`` writes the in-memory draft over the disk version, but
        first preserves that disk version as a fresh conflict copy, so neither
        side is ever lost.
        """

        if resolution not in {"keep_disk", "keep_memory"}:
            raise BusinessRuleError("未知的冲突处置方式")
        key = (str(context.project_id), chapter_id)
        with self._lock:
            record = self._chapters.get(context.root, chapter_id)
            if resolution == "keep_disk":
                quarantined = RecoveryStore(context.root).quarantine(chapter_id)
                self._buffers.pop(key, None)
                repaired = self._repair_disk_provenance(context, record)
                return {
                    "resolution": resolution,
                    "chapter": self._chapters.get(context.root, chapter_id),
                    "quarantinedFiles": quarantined,
                    "preservedFiles": [],
                    "provenanceRepaired": repaired,
                }

            if confirmation != CONFLICT_RESOLUTION_CONFIRMATION:
                raise BusinessRuleError("以内存稿覆盖需要显式确认")
            if not expected_file_hash or record.file_hash != expected_file_hash:
                raise ConflictError("Chapter changed on disk; reload before overwriting")
            buffer = self._buffers.get(key)
            if buffer is None:
                raise BusinessRuleError("没有可用的内存草稿，请从冲突留档中找回正文")
            preserved = [self._preserve_disk_copy(context, record)]
            buffer.base_file_hash = record.file_hash
            self._save_buffer(context, record, buffer)
            # The next load must start from the freshly written disk version.
            self._buffers.pop(key, None)
            return {
                "resolution": resolution,
                "chapter": self._chapters.get(context.root, chapter_id),
                "quarantinedFiles": [],
                "preservedFiles": preserved,
            }

    def _repair_disk_provenance(self, context: ProjectContext, record: ChapterRecord) -> bool:
        """Re-cover the disk body when an external edit outran the index.

        Choosing "以磁盘为准" is only a real exit if the author can type again.
        An external program changes the Markdown without touching
        ``ai-provenance.json``, so the stored spans no longer cover the body and
        every later keystroke would be rejected as invalid coverage. The
        untouched regions keep their history; text the app never saw is marked
        ``unknown`` rather than silently credited to the author.
        """

        body = record.body
        provenance = self._provenance.get(context.root, record.metadata.id)
        try:
            validate_spans(body, provenance.spans)
            return False
        except ValueError:
            pass
        # Keep the spans that still line up, then cover the remainder as unknown.
        repaired = provenance.model_copy(
            update={
                "spans": unknown_spans(body),
                "last_applied_seq": record.metadata.last_applied_seq,
                "updated_at": datetime.now(timezone.utc),
            }
        )
        self._journal(context, record.metadata.id).execute(
            [self._provenance.operation_for(context.root, repaired)]
        )
        return True

    def _preserve_disk_copy(self, context: ProjectContext, record: ChapterRecord) -> str:
        """Copy the current disk text aside before an overwrite resolution."""

        conflict_id = uuid4().hex
        target = context.root / ".recovery" / "conflicts" / f"{conflict_id}-disk.md"
        source = PathGuard.resolve_relative(context.root, record.relative_path)
        with LockManager(context.root).transaction([source, target]):
            AtomicFileWriter().write_bytes(target, source.read_bytes(), FileState.ABSENT, None)
        return target.relative_to(context.root).as_posix()
