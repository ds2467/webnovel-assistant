"""Append-only edit recovery log, durable idempotency, and safe replay."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

from app.domain.provenance import apply_edit
from app.domain.text import body_hash, hash_bytes
from app.models import (
    ConflictError,
    ContractModel,
    EditBatch,
    JournalOperation,
    ProvenanceSpan,
    RecoveryCandidate,
    RecoveryReceipt,
)
from app.storage.file_operations import delete_operation
from app.storage.locks import LockManager


ZERO_HASH = "0" * 64


class StoredIdempotency(ContractModel):
    request_hash: str
    receipt: RecoveryReceipt


class RecoveryCheckpoint(ContractModel):
    last_applied_seq: int = 0
    last_checksum: str = ZERO_HASH
    idempotency: dict[str, StoredIdempotency] = {}


class RecoveryEntry(ContractModel):
    seq: int
    previous_hash: str
    idempotency_key: str
    request_hash: str
    result_seq: int
    editor_revision: int
    base_file_hash: str
    base_content_hash: str
    after_content_hash: str
    batch: EditBatch
    created_at: datetime
    checksum: str


class RecoveryStore:
    """Persist every acknowledged edit before updating its in-memory receipt."""

    def __init__(self, root: Path):
        self.root = root.resolve(strict=False)
        self._recovery_root = self.root / ".recovery"
        self._recovery_root.mkdir(parents=True, exist_ok=True)
        self._locks = LockManager(self.root)

    def append(
        self,
        chapter_id: str,
        batch: EditBatch,
        idempotency_key: str,
        base_content_hash: str,
        after_content_hash: str,
    ) -> RecoveryReceipt:
        """Append and fsync one edit, or return its original idempotent result."""

        log_path = self._log_path(chapter_id)
        with self._locks.transaction([log_path]):
            request_hash = request_fingerprint(chapter_id, batch)
            existing = self._find_idempotent(chapter_id, idempotency_key)
            if existing:
                self._assert_same_request(existing, request_hash)
                return existing.receipt
            entries = self.read_entries(chapter_id)
            checkpoint = self._read_checkpoint(chapter_id)
            seq = entries[-1].seq + 1 if entries else checkpoint.last_applied_seq + 1
            previous_hash = entries[-1].checksum if entries else checkpoint.last_checksum
            receipt = RecoveryReceipt(
                seq=seq,
                request_hash=request_hash,
                result_seq=seq,
                checksum="",
                editor_revision=batch.editor_revision + 1,
            )
            entry = RecoveryEntry(
                seq=seq,
                previous_hash=previous_hash,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                result_seq=seq,
                editor_revision=receipt.editor_revision,
                base_file_hash=batch.base_file_hash,
                base_content_hash=base_content_hash,
                after_content_hash=after_content_hash,
                batch=batch,
                created_at=datetime.now(timezone.utc),
                checksum="",
            )
            checksum = _entry_checksum(entry)
            entry = entry.model_copy(update={"checksum": checksum})
            receipt = receipt.model_copy(update={"checksum": checksum})
            _append_durable(log_path, entry)
            return receipt

    def find_receipt(
        self,
        chapter_id: str,
        batch: EditBatch,
        idempotency_key: str,
    ) -> RecoveryReceipt | None:
        """Return an existing result before validating a retried editor revision."""

        existing = self._find_idempotent(chapter_id, idempotency_key)
        if not existing:
            return None
        self._assert_same_request(existing, request_fingerprint(chapter_id, batch))
        return existing.receipt

    def has_entries(self, chapter_id: str) -> bool:
        """Skip expensive replay work for chapters without a non-empty log."""

        path = self._log_path(chapter_id)
        return path.is_file() and path.stat().st_size > 0

    def delete_operations(self, chapter_id: str) -> list[JournalOperation]:
        """Build delete operations for the recovery artifacts that still exist."""

        operations = []
        for path in (self._log_path(chapter_id), self._checkpoint_path(chapter_id)):
            if path.is_file():
                relative = path.relative_to(self.root).as_posix()
                operations.append(delete_operation(self.root, relative))
        return operations

    def read_entries(self, chapter_id: str) -> list[RecoveryEntry]:
        """Read and validate the persisted hash chain and sequence numbers."""

        path = self._log_path(chapter_id)
        if not path.exists():
            return []
        checkpoint = self._read_checkpoint(chapter_id)
        entries = []
        try:
            lines = [line for line in path.read_text("utf-8").splitlines() if line.strip()]
            for line in lines:
                entries.append(RecoveryEntry.model_validate_json(line))
        except (ValueError, OSError) as exc:
            raise ConflictError("Recovery log is invalid") from exc
        previous = ZERO_HASH
        expected_seq = 1
        if entries and entries[0].seq == checkpoint.last_applied_seq + 1 and entries[0].seq != 1:
            previous = checkpoint.last_checksum
            expected_seq = checkpoint.last_applied_seq + 1
        for entry in entries:
            if entry.seq != expected_seq or entry.previous_hash != previous:
                raise ConflictError("Recovery log chain is broken")
            if _entry_checksum(entry) != entry.checksum:
                raise ConflictError("Recovery log checksum mismatch")
            previous = entry.checksum
            expected_seq += 1
        return entries

    def build_candidate(
        self,
        chapter_id: str,
        current_body: str,
        current_spans: list[ProvenanceSpan],
        current_file_hash: str,
        last_applied_seq: int,
    ) -> RecoveryCandidate | None:
        """Replay only the unsaved suffix into a candidate, never onto disk."""

        entries = [entry for entry in self.read_entries(chapter_id) if entry.seq > last_applied_seq]
        if not entries:
            return None
        body = current_body
        spans = current_spans
        result_seq = last_applied_seq
        for entry in entries:
            if entry.base_file_hash != current_file_hash:
                raise ConflictError("Recovery base file hash does not match the disk version")
            if entry.base_content_hash != body_hash(body):
                raise ConflictError("Recovery base content hash does not match the replay state")
            result = apply_edit(body, spans, entry.batch.text_ops, entry.batch.provenance_ops)
            if body_hash(result.body) != entry.after_content_hash:
                raise ConflictError("Recovery result hash mismatch")
            body, spans, result_seq = result.body, result.spans, entry.seq
        return RecoveryCandidate(
            chapter_id=chapter_id,
            body=body,
            spans=spans,
            last_applied_seq=result_seq,
            base_file_hash=current_file_hash,
        )

    def compact(self, chapter_id: str, last_applied_seq: int) -> None:
        """Drop covered text operations while retaining idempotency metadata."""

        with self._locks.transaction([self._log_path(chapter_id)]):
            entries = self.read_entries(chapter_id)
            checkpoint = self._read_checkpoint(chapter_id)
            if last_applied_seq == checkpoint.last_applied_seq:
                return
            covered = [entry for entry in entries if entry.seq <= last_applied_seq]
            if last_applied_seq > (entries[-1].seq if entries else checkpoint.last_applied_seq):
                raise ConflictError("Cannot compact beyond the latest recovery entry")
            idempotency = dict(checkpoint.idempotency)
            for entry in covered:
                idempotency[entry.idempotency_key] = StoredIdempotency(
                    request_hash=entry.request_hash,
                    receipt=RecoveryReceipt(
                        seq=entry.seq,
                        request_hash=entry.request_hash,
                        result_seq=entry.result_seq,
                        checksum=entry.checksum,
                        editor_revision=entry.editor_revision,
                    ),
                )
            checksum = next(
                (entry.checksum for entry in covered if entry.seq == last_applied_seq),
                checkpoint.last_checksum,
            )
            updated = RecoveryCheckpoint(
                last_applied_seq=last_applied_seq,
                last_checksum=checksum,
                idempotency=idempotency,
            )
            _write_json_atomic(self._checkpoint_path(chapter_id), updated)
            suffix = [entry for entry in entries if entry.seq > last_applied_seq]
            _rewrite_log(self._log_path(chapter_id), suffix)

    def _find_idempotent(self, chapter_id: str, key: str) -> StoredIdempotency | None:
        checkpoint = self._read_checkpoint(chapter_id)
        if key in checkpoint.idempotency:
            return checkpoint.idempotency[key]
        for entry in self.read_entries(chapter_id):
            if entry.idempotency_key == key:
                return StoredIdempotency(
                    request_hash=entry.request_hash,
                    receipt=RecoveryReceipt(
                        seq=entry.seq,
                        request_hash=entry.request_hash,
                        result_seq=entry.result_seq,
                        checksum=entry.checksum,
                        editor_revision=entry.editor_revision,
                    ),
                )
        return None

    def _assert_same_request(self, stored: StoredIdempotency, request_hash: str) -> None:
        if stored.request_hash != request_hash:
            raise ConflictError("Idempotency key was already used for another request")

    def _read_checkpoint(self, chapter_id: str) -> RecoveryCheckpoint:
        path = self._checkpoint_path(chapter_id)
        if not path.exists():
            return RecoveryCheckpoint()
        try:
            return RecoveryCheckpoint.model_validate_json(path.read_text("utf-8"))
        except ValueError as exc:
            raise ConflictError("Recovery checkpoint is invalid") from exc

    def _log_path(self, chapter_id: str) -> Path:
        return self._recovery_root / f"{chapter_id}.log"

    def _checkpoint_path(self, chapter_id: str) -> Path:
        return self._recovery_root / f"{chapter_id}.checkpoint.json"


def request_fingerprint(chapter_id: str, batch: EditBatch) -> str:
    payload = json.dumps(
        {"chapterId": chapter_id, "batch": batch.model_dump(mode="json", by_alias=True)},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hash_bytes(payload)


def _entry_checksum(entry: RecoveryEntry) -> str:
    payload = json.dumps(
        entry.model_dump(mode="json", by_alias=True, exclude={"checksum"}),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hash_bytes(payload)


def _append_durable(path: Path, entry: RecoveryEntry) -> None:
    line = json.dumps(
        entry.model_dump(mode="json", by_alias=True),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(line + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def _rewrite_log(path: Path, entries: list[RecoveryEntry]) -> None:
    payload = "".join(
        json.dumps(entry.model_dump(mode="json", by_alias=True), ensure_ascii=False) + "\n"
        for entry in entries
    ).encode("utf-8")
    _write_bytes_atomic(path, payload)


def _write_json_atomic(path: Path, model: ContractModel) -> None:
    payload = json.dumps(model.model_dump(mode="json", by_alias=True), ensure_ascii=False).encode("utf-8")
    _write_bytes_atomic(path, payload)


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
