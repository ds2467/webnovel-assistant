"""Application workflows for chapter snapshots and explicit rollback."""

from datetime import datetime, timezone
import json
import threading

from app.domain.diff import build_diff
from app.domain.provenance import validate_spans
from app.domain.text import body_hash, count_words, hash_bytes
from app.models import (
    BusinessRuleError,
    ChapterProvenance,
    ComparisonSide,
    ConflictError,
    JournalOperation,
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
from app.use_cases.bounded_cache import BoundedIdempotencyCache
from app.use_cases.chapters import ChapterService


ROLLBACK_CONFIRMATION = "确认回滚"


class VersionService:
    """Create snapshots and roll back one chapter through a new transaction."""

    def __init__(self, chapter_service: ChapterService):
        self._chapter_service = chapter_service
        self._chapters = ChapterRepository()
        self._provenance = ProvenanceRepository()
        self._snapshots = SnapshotStore()
        self._idempotency = BoundedIdempotencyCache()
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

    def rename_snapshot(
        self,
        context: ProjectContext,
        chapter_id: str,
        snapshot_id: str,
        name: str,
        idempotency_key: str = "",
    ) -> Snapshot:
        """Name one snapshot without changing its content or timestamp."""

        clean = name.strip()
        if not clean:
            raise BusinessRuleError("快照名称不能为空")
        fingerprint = _fingerprint(
            "snapshot-rename",
            {"chapterId": chapter_id, "snapshotId": snapshot_id, "name": clean},
        )
        with self._lock:
            cached = self._cached(context, "snapshot-rename", idempotency_key, fingerprint)
            if cached:
                return cached
            loaded = self._snapshots.load(context.root, snapshot_id)
            self._require_snapshot_chapter(loaded, chapter_id)
            snapshot = self._snapshots.rename(context.root, snapshot_id, clean)
            self._remember(context, "snapshot-rename", idempotency_key, fingerprint, snapshot)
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
        extra_operations: list[JournalOperation] | None = None,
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
            result = self._restore(context, current, loaded, extra_operations)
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
        return self._idempotency.get(
            (str(context.project_id), operation, key), fingerprint
        )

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
            self._idempotency.remember(cache_key, fingerprint, result)

    def _restore(
        self,
        context: ProjectContext,
        current,
        loaded,
        extra_operations: list[JournalOperation] | None = None,
    ) -> SaveResult:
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
            self._chapters.operation_for(
                context.root, updated, expected_before_hash=current.file_hash
            ),
            self._provenance.operation_for(context.root, provenance),
            *(extra_operations or []),
        ]
        transaction = JournalStore(context.root, f"rollback-{current.metadata.id}").execute(operations)
        return SaveResult(
            file_hash=transaction.after_hashes[current.relative_path] or "",
            content_hash=body_hash(loaded.body),
            last_applied_seq=current.metadata.last_applied_seq,
        )


def _snapshot_side(loaded) -> ComparisonSide:
    """Describe an immutable snapshot using the shared hash and word-count rules."""

    display_name = loaded.snapshot.name or loaded.snapshot.reason
    return ComparisonSide(
        source="snapshot",
        snapshot_id=loaded.snapshot.snapshot_id,
        label=f"快照：{display_name}",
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
