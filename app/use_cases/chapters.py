"""Chapter editing, transactional saving, conflicts, and recovery adoption."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
from uuid import uuid4

from app.domain.provenance import apply_edit, unknown_spans, validate_spans
from app.domain.text import body_hash, count_words, file_hash, normalize_text, serialize_markdown
from app.models import (
    ChapterMetadata,
    ChapterProvenance,
    ChapterRecord,
    ConflictError,
    EditBatch,
    FileState,
    ProjectContext,
    RecoveryCandidate,
    RecoveryReceipt,
    SaveResult,
)
from app.storage.atomic import AtomicFileWriter
from app.storage.journal import JournalStore
from app.storage.locks import LockManager
from app.storage.paths import PathGuard
from app.storage.recovery import RecoveryStore, request_fingerprint
from app.storage.repositories import ChapterRepository, ProvenanceRepository


RECOVERY_CONFIRMATION = "确认恢复"


@dataclass
class EditorBuffer:
    body: str
    spans: list
    revision: int
    last_applied_seq: int
    base_file_hash: str


class ChapterService:
    """Coordinate chapter and provenance writes without direct route storage access."""

    def __init__(self):
        self._chapters = ChapterRepository()
        self._provenance = ProvenanceRepository()
        self._buffers: dict[tuple[str, str], EditorBuffer] = {}
        self._idempotency: dict[str, tuple[str, object]] = {}
        self._lock = threading.RLock()

    def create_chapter(
        self,
        context: ProjectContext,
        title: str,
        volume: str,
        idempotency_key: str = "",
    ) -> ChapterRecord:
        """Create an empty chapter and its provenance entry in one transaction."""

        fingerprint = _fingerprint("create", context.project_id, title, volume)
        cached = self._cached(idempotency_key, fingerprint)
        if cached:
            return cached
        record = self._chapters.create_record(context.root, title, volume)
        provenance = ChapterProvenance(
            chapter_id=record.metadata.id,
            updated_at=datetime.now(timezone.utc),
        )
        operations = [
            self._chapters.operation_for(context.root, record),
            self._provenance.operation_for(context.root, provenance),
        ]
        self._journal(context, record.metadata.id).execute(operations)
        self._remember(idempotency_key, fingerprint, record)
        return record

    def get_chapter(self, context: ProjectContext, chapter_id: str) -> ChapterRecord:
        """Read the current authoritative chapter from disk."""

        return self._chapters.get(context.root, chapter_id)

    def list_chapters(self, context: ProjectContext) -> list[ChapterRecord]:
        """Read the ordered chapter catalog without changing editor state."""

        return self._chapters.list(context.root)

    def append_edit(
        self,
        context: ProjectContext,
        chapter_id: str,
        batch: EditBatch,
        idempotency_key: str,
    ) -> RecoveryReceipt:
        """Persist an edit batch before acknowledging it as recoverable."""

        recovery = RecoveryStore(context.root)
        cached = recovery.find_receipt(chapter_id, batch, idempotency_key)
        if cached:
            return cached
        with self._lock:
            record = self._chapters.get(context.root, chapter_id)
            buffer = self._buffer_for(context, record)
            if batch.base_file_hash != buffer.base_file_hash:
                raise ConflictError("Edit base file hash is stale")
            if batch.editor_revision != buffer.revision:
                raise ConflictError("Editor revision is stale")
            result = apply_edit(
                buffer.body,
                buffer.spans,
                batch.text_ops,
                batch.provenance_ops,
            )
            receipt = recovery.append(
                chapter_id,
                batch,
                idempotency_key,
                body_hash(buffer.body),
                body_hash(result.body),
            )
            buffer.body = result.body
            buffer.spans = result.spans
            buffer.revision = receipt.editor_revision
            buffer.last_applied_seq = receipt.seq
            return receipt

    def save_chapter(
        self,
        context: ProjectContext,
        chapter_id: str,
        expected_file_hash: str,
        idempotency_key: str = "",
    ) -> SaveResult:
        """Save the current buffer and provenance under one journal transaction."""

        fingerprint = _fingerprint("save", context.project_id, chapter_id, expected_file_hash)
        cached = self._cached(idempotency_key, fingerprint)
        if cached:
            return cached
        with self._lock:
            record = self._chapters.get(context.root, chapter_id)
            buffer = self._buffer_for(context, record)
            self._assert_current_disk(context, record, buffer, expected_file_hash)
            result = self._save_buffer(context, record, buffer)
            self._remember(idempotency_key, fingerprint, result)
            return result

    def recovery_candidate(
        self,
        context: ProjectContext,
        chapter_id: str,
    ) -> RecoveryCandidate | None:
        """Build an unsaved recovery candidate without modifying the chapter."""

        record = self._chapters.get(context.root, chapter_id)
        provenance = self._provenance.get(context.root, chapter_id)
        if record.metadata.last_applied_seq != provenance.last_applied_seq:
            raise ConflictError("Chapter and provenance recovery sequences differ")
        return RecoveryStore(context.root).build_candidate(
            chapter_id,
            record.body,
            provenance.spans,
            record.file_hash,
            record.metadata.last_applied_seq,
        )

    def adopt_recovery(
        self,
        context: ProjectContext,
        chapter_id: str,
        expected_file_hash: str,
        confirmation: str,
        idempotency_key: str = "",
    ) -> SaveResult:
        """Adopt a reviewed candidate and save it through a new transaction."""

        if confirmation != RECOVERY_CONFIRMATION:
            raise ConflictError("Recovery adoption requires explicit confirmation")
        candidate = self.recovery_candidate(context, chapter_id)
        if not candidate:
            raise ConflictError("No recovery candidate is available")
        if candidate.base_file_hash != expected_file_hash:
            raise ConflictError("Recovery base file hash is stale")
        record = self._chapters.get(context.root, chapter_id)
        key = (str(context.project_id), chapter_id)
        self._buffers[key] = EditorBuffer(
            body=candidate.body,
            spans=candidate.spans,
            revision=self._buffers.get(key, EditorBuffer("", [], 0, 0, "")).revision,
            last_applied_seq=candidate.last_applied_seq,
            base_file_hash=expected_file_hash,
        )
        return self.save_chapter(context, chapter_id, expected_file_hash, idempotency_key)

    def recover_project(self, context: ProjectContext) -> None:
        """Recover interrupted journals before any recovery candidate is offered."""

        JournalStore(context.root).recover_all()

    def invalidate_buffer(self, context: ProjectContext, chapter_id: str) -> None:
        """Discard a stale in-memory buffer after an explicit rollback."""

        self._buffers.pop((str(context.project_id), chapter_id), None)

    def _buffer_for(self, context: ProjectContext, record: ChapterRecord) -> EditorBuffer:
        key = (str(context.project_id), record.metadata.id)
        if key not in self._buffers:
            provenance = self._provenance.get(context.root, record.metadata.id)
            self._buffers[key] = EditorBuffer(
                body=record.body,
                spans=provenance.spans,
                revision=record.metadata.last_applied_seq,
                last_applied_seq=record.metadata.last_applied_seq,
                base_file_hash=record.file_hash,
            )
        return self._buffers[key]

    def _save_buffer(
        self,
        context: ProjectContext,
        record: ChapterRecord,
        buffer: EditorBuffer,
    ) -> SaveResult:
        validate_spans(buffer.body, buffer.spans)
        metadata = record.metadata.model_copy(
            update={
                "word_count": count_words(buffer.body),
                "content_hash": body_hash(buffer.body),
                "last_applied_seq": buffer.last_applied_seq,
                "updated_at": datetime.now(timezone.utc),
            }
        )
        updated = record.model_copy(update={"metadata": metadata, "body": buffer.body})
        provenance = ChapterProvenance(
            chapter_id=record.metadata.id,
            spans=buffer.spans,
            last_applied_seq=buffer.last_applied_seq,
            updated_at=datetime.now(timezone.utc),
        )
        operations = [
            self._chapters.operation_for(context.root, updated),
            self._provenance.operation_for(context.root, provenance),
        ]
        transaction = self._journal(context, record.metadata.id).execute(operations)
        new_file_hash = transaction.after_hashes[record.relative_path] or ""
        buffer.base_file_hash = new_file_hash
        RecoveryStore(context.root).compact(record.metadata.id, buffer.last_applied_seq)
        return SaveResult(
            file_hash=new_file_hash,
            content_hash=body_hash(buffer.body),
            last_applied_seq=buffer.last_applied_seq,
        )

    def _assert_current_disk(
        self,
        context: ProjectContext,
        record: ChapterRecord,
        buffer: EditorBuffer,
        expected_file_hash: str,
    ) -> None:
        if record.file_hash == expected_file_hash and buffer.base_file_hash == expected_file_hash:
            return
        conflict_id = uuid4().hex
        conflict_root = context.root / ".recovery" / "conflicts"
        disk_copy = conflict_root / f"{conflict_id}-disk.md"
        memory_copy = conflict_root / f"{conflict_id}-memory.md"
        source = PathGuard.resolve_relative(context.root, record.relative_path)
        with LockManager(context.root).transaction([source, disk_copy, memory_copy]):
            writer = AtomicFileWriter()
            writer.write_bytes(disk_copy, source.read_bytes(), FileState.ABSENT, None)
            memory_markdown = serialize_markdown(
                record.metadata.model_dump(mode="json", by_alias=True),
                buffer.body,
            )
            writer.write_text(memory_copy, memory_markdown, FileState.ABSENT, None)
        raise ConflictError("External change detected; both versions were preserved")

    def _journal(self, context: ProjectContext, chapter_id: str) -> JournalStore:
        return JournalStore(context.root, f"chapter-{chapter_id}")

    def _cached(self, key: str, fingerprint: str):
        if not key or key not in self._idempotency:
            return None
        stored_fingerprint, result = self._idempotency[key]
        if stored_fingerprint != fingerprint:
            raise ConflictError("Idempotency key was already used for another request")
        return result

    def _remember(self, key: str, fingerprint: str, result) -> None:
        if key:
            self._idempotency[key] = (fingerprint, result)


def _fingerprint(kind: str, *parts) -> str:
    payload = json.dumps([kind, *map(str, parts)], ensure_ascii=False).encode("utf-8")
    from app.domain.text import hash_bytes

    return hash_bytes(payload)
