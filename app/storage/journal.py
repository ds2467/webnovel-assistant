"""Durable multi-file journal with safe before/after/conflict recovery."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4

from app.domain.text import file_hash, hash_bytes
from app.models import (
    ConflictError,
    FileState,
    JournalOperation,
    JournalRecord,
    JournalStatus,
    TransactionResult,
)
from app.storage.atomic import AtomicFileWriter, FaultPoint
from app.storage.locks import LockManager
from app.storage.paths import PathGuard


JOURNAL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")


class JournalStore:
    """Execute all business file changes through one durable transaction."""

    def __init__(
        self,
        root: Path,
        journal_name: str = "transaction",
        fault_point: FaultPoint | None = None,
    ):
        if not JOURNAL_NAME_PATTERN.fullmatch(journal_name):
            raise ValueError("Invalid journal name")
        self.root = root.resolve(strict=False)
        self._recovery_root = self.root / ".recovery"
        self._recovery_root.mkdir(parents=True, exist_ok=True)
        self._journal_path = self._recovery_root / f"{journal_name}.journal.json"
        self._snapshot_root = self._recovery_root / "journal-snapshots"
        self._conflict_root = self._recovery_root / "conflicts"
        self._writer = AtomicFileWriter(fault_point)
        self._fault_point = fault_point or (lambda point: None)
        self._locks = LockManager(self.root)

    def execute(
        self,
        operations: list[JournalOperation],
        tx_id: str | None = None,
    ) -> TransactionResult:
        """Prepare, apply, verify, commit, and clean one transaction."""

        effective_operations = [
            operation
            for operation in operations
            if not (
                operation.before_state == FileState.PRESENT
                and operation.after_state == FileState.PRESENT
                and operation.before_hash is not None
                and operation.before_hash == operation.after_hash
            )
        ]
        all_after_hashes = {
            operation.path: operation.after_hash for operation in operations
        }
        if not effective_operations:
            return TransactionResult(
                tx_id=tx_id or str(uuid4()),
                status=JournalStatus.COMMITTED,
                after_hashes=all_after_hashes,
            )
        paths = [
            PathGuard.resolve_relative(self.root, op.path)
            for op in effective_operations
        ]
        with self._locks.transaction(paths):
            record = self._prepare(effective_operations, tx_id)
            self._write_record(record)
            self._fault_point("prepared")
            record.status = JournalStatus.APPLYING
            self._write_record(record)
            self._fault_point("applying")
            try:
                self._apply_operations(record)
            except Exception as exc:
                try:
                    self._rollback(record)
                    self._cleanup(record, self._journal_path)
                except ConflictError as recovery_error:
                    raise recovery_error from exc
                raise
            record.status = JournalStatus.COMMITTED
            self._write_record(record)
            self._fault_point("committed")
            self._verify_committed(record)
            result = self._result(record)
            if len(record.ops) != len(operations):
                result = TransactionResult(
                    tx_id=result.tx_id,
                    status=result.status,
                    after_hashes={**all_after_hashes, **result.after_hashes},
                )
            self._cleanup(record, self._journal_path)
            return result

    def recover_all(self) -> list[TransactionResult]:
        """Recover every interrupted journal before enabling project writes."""

        results = []
        for journal_path in sorted(self._recovery_root.glob("*.journal.json")):
            record = JournalRecord.model_validate_json(journal_path.read_text("utf-8"))
            paths = [PathGuard.resolve_relative(self.root, op.path) for op in record.ops]
            with self._locks.transaction(paths):
                results.append(self._recover_record(record, journal_path))
        return results

    def _prepare(self, operations: list[JournalOperation], tx_id: str | None) -> JournalRecord:
        if not operations:
            raise ValueError("A transaction requires at least one operation")
        tx_id = tx_id or str(uuid4())
        prepared = []
        for index, operation in enumerate(operations):
            path = PathGuard.resolve_relative(self.root, operation.path)
            if _classify(path, operation) != "before":
                raise ConflictError("Current file does not match the transaction before-state")
            snapshot_id = None
            if operation.before_state == FileState.PRESENT:
                snapshot_id = f"{tx_id}-{index}"
                _write_system_bytes(self._snapshot_path(snapshot_id), path.read_bytes())
            prepared.append(operation.model_copy(update={"before_snapshot_id": snapshot_id}))
        return JournalRecord(
            tx_id=tx_id,
            started_at=datetime.now(timezone.utc),
            status=JournalStatus.PREPARED,
            ops=prepared,
        )

    def _apply_operations(self, record: JournalRecord) -> None:
        for operation in record.ops:
            path = PathGuard.resolve_relative(self.root, operation.path)
            if operation.after_state == FileState.PRESENT:
                self._writer.write_text(
                    path,
                    operation.after_content or "",
                    operation.before_state,
                    operation.before_hash,
                )
            else:
                self._writer.delete(path, operation.before_hash or "")
            self._fault_point("operation_written")

    def _recover_record(self, record: JournalRecord, journal_path: Path) -> TransactionResult:
        if record.status == JournalStatus.COMMITTED:
            self._verify_committed(record)
        elif record.status in (JournalStatus.PREPARED, JournalStatus.APPLYING):
            self._rollback(record)
        result = self._result(record)
        self._cleanup(record, journal_path)
        return result

    def _rollback(self, record: JournalRecord) -> None:
        states = self._preflight(record)
        for index in range(len(record.ops) - 1, -1, -1):
            operation = record.ops[index]
            if states[index] != "after":
                continue
            self._restore_before(record.tx_id, index, operation)
            self._fault_point("rollback_operation")
        record.status = JournalStatus.ROLLED_BACK
        self._write_record(record)

    def _restore_before(self, tx_id: str, index: int, operation: JournalOperation) -> None:
        path = PathGuard.resolve_relative(self.root, operation.path)
        if operation.before_state == FileState.ABSENT:
            self._writer.delete(path, operation.after_hash or "")
            return
        snapshot_id = operation.before_snapshot_id or f"{tx_id}-{index}"
        try:
            data = self._snapshot_path(snapshot_id).read_bytes()
        except FileNotFoundError as exc:
            raise ConflictError("A required before-snapshot is missing") from exc
        self._writer.write_bytes(path, data, operation.after_state, operation.after_hash)

    def _preflight(self, record: JournalRecord) -> list[str]:
        states = []
        conflicts = []
        for index, operation in enumerate(record.ops):
            path = PathGuard.resolve_relative(self.root, operation.path)
            state = _classify(path, operation)
            states.append(state)
            if state == "conflict":
                conflicts.append(index)
                self._preserve_conflict(record.tx_id, index, path)
        if conflicts:
            raise ConflictError("Journal recovery stopped because a third-party change was found")
        return states

    def _verify_committed(self, record: JournalRecord) -> None:
        states = self._preflight(record)
        if any(state != "after" for state in states):
            raise ConflictError("Committed journal does not match every after-state")

    def _preserve_conflict(self, tx_id: str, index: int, path: Path) -> None:
        self._conflict_root.mkdir(parents=True, exist_ok=True)
        if path.is_file():
            _write_system_bytes(self._conflict_root / f"{tx_id}-{index}.bin", path.read_bytes())

    def _write_record(self, record: JournalRecord) -> None:
        payload = json.dumps(
            record.model_dump(mode="json", by_alias=True),
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8") + b"\n"
        _write_system_bytes(self._journal_path, payload)

    def _cleanup(self, record: JournalRecord, journal_path: Path) -> None:
        journal_path.unlink(missing_ok=True)
        for snapshot in self._snapshot_root.glob(f"{record.tx_id}-*.snapshot"):
            snapshot.unlink(missing_ok=True)

    def _snapshot_path(self, snapshot_id: str) -> Path:
        return self._snapshot_root / f"{snapshot_id}.snapshot"

    def _result(self, record: JournalRecord) -> TransactionResult:
        return TransactionResult(
            tx_id=record.tx_id,
            status=record.status,
            after_hashes={operation.path: operation.after_hash for operation in record.ops},
        )


def _classify(path: Path, operation: JournalOperation) -> str:
    if _matches(path, operation.before_state, operation.before_hash):
        return "before"
    if _matches(path, operation.after_state, operation.after_hash):
        return "after"
    return "conflict"


def _matches(path: Path, state: FileState, expected_hash: str | None) -> bool:
    if state == FileState.ABSENT:
        return not path.exists()
    return path.is_file() and file_hash(path) == expected_hash


def _write_system_bytes(path: Path, data: bytes) -> None:
    """Durably write internal journal state without recursive business snapshots."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
