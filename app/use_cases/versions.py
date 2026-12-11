"""Application workflows for chapter snapshots and explicit rollback."""

from datetime import datetime, timezone
import threading

from app.domain.provenance import validate_spans
from app.domain.text import body_hash, count_words
from app.models import (
    ChapterProvenance,
    ConflictError,
    ProjectContext,
    SaveResult,
    Snapshot,
)
from app.storage.journal import JournalStore
from app.storage.recovery import RecoveryStore
from app.storage.repositories import ChapterRepository, ProvenanceRepository
from app.storage.snapshots import SnapshotStore
from app.use_cases.chapters import ChapterService


ROLLBACK_CONFIRMATION = "确认回滚"


class VersionService:
    """Create snapshots and roll back one chapter through a new transaction."""

    def __init__(self, chapter_service: ChapterService):
        self._chapter_service = chapter_service
        self._chapters = ChapterRepository()
        self._provenance = ProvenanceRepository()
        self._snapshots = SnapshotStore()
        self._idempotency: dict[str, object] = {}
        self._lock = threading.RLock()

    def create_snapshot(
        self,
        context: ProjectContext,
        chapter_id: str,
        reason: str,
        idempotency_key: str = "",
    ) -> Snapshot:
        """Capture the current saved chapter without including unsaved edits."""

        if idempotency_key in self._idempotency:
            return self._idempotency[idempotency_key]
        chapter = self._chapters.get(context.root, chapter_id)
        provenance = self._provenance.get(context.root, chapter_id)
        snapshot = self._snapshots.create(context.root, chapter, provenance, reason)
        if idempotency_key:
            self._idempotency[idempotency_key] = snapshot
        return snapshot

    def list_snapshots(self, context: ProjectContext, chapter_id: str) -> list[Snapshot]:
        """List one chapter's snapshots newest first without loading snapshot bodies."""

        snapshots = (
            item for item in self._snapshots.list(context.root)
            if item.chapter_id == chapter_id
        )
        return sorted(snapshots, key=lambda item: item.timestamp, reverse=True)

    def rollback(
        self,
        context: ProjectContext,
        snapshot_id: str,
        expected_file_hash: str,
        confirmation: str,
        idempotency_key: str = "",
    ) -> SaveResult:
        """Restore one snapshot only after hash and user-confirmation checks."""

        if idempotency_key in self._idempotency:
            return self._idempotency[idempotency_key]
        if confirmation != ROLLBACK_CONFIRMATION:
            raise ConflictError("Rollback requires explicit confirmation")
        with self._lock:
            loaded = self._snapshots.load(context.root, snapshot_id)
            current = self._chapters.get(context.root, loaded.snapshot.chapter_id)
            if current.file_hash != expected_file_hash:
                raise ConflictError("Rollback base file hash is stale; both versions were retained")
            if self._chapter_service.recovery_candidate(context, current.metadata.id):
                raise ConflictError("Rollback is blocked until the recovery candidate is resolved")
            result = self._restore(context, current, loaded)
            self._chapter_service.invalidate_buffer(context, current.metadata.id)
            RecoveryStore(context.root).compact(current.metadata.id, current.metadata.last_applied_seq)
            if idempotency_key:
                self._idempotency[idempotency_key] = result
            return result

    def _restore(self, context: ProjectContext, current, loaded) -> SaveResult:
        validate_spans(loaded.body, loaded.provenance.spans)
        metadata = loaded.metadata.model_copy(
            update={
                "word_count": count_words(loaded.body),
                "content_hash": body_hash(loaded.body),
                "last_applied_seq": current.metadata.last_applied_seq,
                "updated_at": datetime.now(timezone.utc),
            }
        )
        updated = current.model_copy(update={"metadata": metadata, "body": loaded.body})
        provenance = ChapterProvenance(
            chapter_id=current.metadata.id,
            spans=loaded.provenance.spans,
            last_applied_seq=current.metadata.last_applied_seq,
            updated_at=datetime.now(timezone.utc),
        )
        operations = [
            self._chapters.operation_for(context.root, updated),
            self._provenance.operation_for(context.root, provenance),
        ]
        transaction = JournalStore(context.root, f"rollback-{current.metadata.id}").execute(operations)
        return SaveResult(
            file_hash=transaction.after_hashes[current.relative_path] or "",
            content_hash=body_hash(loaded.body),
            last_applied_seq=current.metadata.last_applied_seq,
        )
