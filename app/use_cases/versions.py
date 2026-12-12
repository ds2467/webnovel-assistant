"""Application workflows for chapter snapshots and explicit rollback."""

from datetime import datetime, timezone
import json
import threading

from app.domain.diff import build_diff
from app.domain.provenance import validate_spans
from app.domain.text import body_hash, count_words, hash_bytes
from app.models import (
    ChapterProvenance,
    ComparisonSide,
    ConflictError,
    NotFoundError,
    ProjectContext,
    SaveResult,
    Snapshot,
    VersionComparison,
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
        self._idempotency: dict[tuple[str, str, str], tuple[str, object]] = {}
        self._lock = threading.RLock()

    def create_snapshot(
        self,
        context: ProjectContext,
        chapter_id: str,
        reason: str,
        idempotency_key: str = "",
    ) -> Snapshot:
        """Capture the current saved chapter without including unsaved edits."""

        fingerprint = _fingerprint("snapshot", {"chapterId": chapter_id, "reason": reason})
        with self._lock:
            cached = self._cached(context, "snapshot", idempotency_key, fingerprint)
            if cached:
                return cached
            chapter = self._chapters.get(context.root, chapter_id)
            provenance = self._provenance.get(context.root, chapter_id)
            snapshot = self._snapshots.create(context.root, chapter, provenance, reason)
            self._remember(context, "snapshot", idempotency_key, fingerprint, snapshot)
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

        fingerprint = _fingerprint(
            "rollback",
            {
                "snapshotId": snapshot_id,
                "expectedFileHash": expected_file_hash,
                "confirmation": confirmation,
            },
        )
        with self._lock:
            cached = self._cached(context, "rollback", idempotency_key, fingerprint)
            if cached:
                return cached
            if confirmation != ROLLBACK_CONFIRMATION:
                raise ConflictError("Rollback requires explicit confirmation")
            loaded = self._snapshots.load(context.root, snapshot_id)
            current = self._chapters.get(context.root, loaded.snapshot.chapter_id)
            if current.file_hash != expected_file_hash:
                raise ConflictError("Rollback base file hash is stale; both versions were retained")
            if self._chapter_service.recovery_candidate(context, current.metadata.id):
                raise ConflictError("Rollback is blocked until the recovery candidate is resolved")
            result = self._restore(context, current, loaded)
            self._chapter_service.invalidate_buffer(context, current.metadata.id)
            RecoveryStore(context.root).compact(current.metadata.id, current.metadata.last_applied_seq)
            self._remember(context, "rollback", idempotency_key, fingerprint, result)
            return result

    def compare(
        self,
        context: ProjectContext,
        chapter_id: str,
        left_snapshot_id: str,
        right_snapshot_id: str | None = None,
    ) -> VersionComparison:
        """Compare two saved versions without reading or merging unsaved buffers."""

        left = self._snapshots.load(context.root, left_snapshot_id)
        self._require_snapshot_chapter(left, chapter_id)
        left_side = _snapshot_side(left)
        if right_snapshot_id:
            right = self._snapshots.load(context.root, right_snapshot_id)
            self._require_snapshot_chapter(right, chapter_id)
            right_side = _snapshot_side(right)
            right_body = right.body
        else:
            current = self._chapters.get(context.root, chapter_id)
            right_side = _current_side(current)
            right_body = current.body
        operations, stats = build_diff(left.body, right_body)
        return VersionComparison(
            chapter_id=chapter_id, left=left_side, right=right_side,
            operations=operations, stats=stats,
        )

    def _require_snapshot_chapter(self, loaded, chapter_id: str) -> None:
        """Reject cross-chapter snapshot IDs even when the snapshot itself is valid."""

        if loaded.snapshot.chapter_id != chapter_id:
            raise NotFoundError("Snapshot not found for this chapter")

    def _cached(
        self, context: ProjectContext, operation: str, key: str, fingerprint: str
    ):
        if not key:
            return None
        cached = self._idempotency.get((str(context.project_id), operation, key))
        if not cached:
            return None
        if cached[0] != fingerprint:
            raise ConflictError("Idempotency key was already used for another request")
        return cached[1]

    def _remember(
        self,
        context: ProjectContext,
        operation: str,
        key: str,
        fingerprint: str,
        result: object,
    ) -> None:
        if key:
            cache_key = (str(context.project_id), operation, key)
            self._idempotency[cache_key] = (fingerprint, result)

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


def _snapshot_side(loaded) -> ComparisonSide:
    """Describe an immutable snapshot using the shared hash and word-count rules."""

    return ComparisonSide(
        source="snapshot",
        snapshot_id=loaded.snapshot.snapshot_id,
        label=f"快照：{loaded.snapshot.reason}",
        content_hash=body_hash(loaded.body),
        file_hash=loaded.snapshot.file_hash,
        word_count=count_words(loaded.body),
    )


def _current_side(current) -> ComparisonSide:
    """Describe only the current saved disk record, never an edit buffer."""

    return ComparisonSide(
        source="current",
        label="当前已保存版本",
        content_hash=body_hash(current.body),
        file_hash=current.file_hash,
        word_count=count_words(current.body),
    )


def _fingerprint(operation: str, payload: dict) -> str:
    """Bind a process-local idempotency result to its complete request."""

    serialized = json.dumps(
        {"operation": operation, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hash_bytes(serialized.encode("utf-8"))
