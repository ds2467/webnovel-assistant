"""Append-only edit recovery log, durable idempotency, and safe replay."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4

from app.domain.provenance import apply_edit
from app.domain.text import body_hash, hash_bytes, split_frontmatter
from app.models import (
    RECOVERY_BASE_HASH_MISMATCH,
    RECOVERY_CHAIN_BROKEN,
    RECOVERY_CHECKPOINT_INVALID,
    RECOVERY_CHECKSUM_MISMATCH,
    RECOVERY_CONTENT_HASH_MISMATCH,
    RECOVERY_LOG_INVALID,
    RECOVERY_RESULT_HASH_MISMATCH,
    ConflictError,
    ContractModel,
    EditBatch,
    JournalOperation,
    NotFoundError,
    ProvenanceSpan,
    RecoveryCandidate,
    RecoveryDataError,
    RecoveryReceipt,
)
from app.storage.file_operations import delete_operation
from app.storage.locks import LockManager


ZERO_HASH = "0" * 64
_QUARANTINE_STAMP = "%Y%m%dT%H%M%S%fZ"
_CHAPTER_ID_PATTERN = re.compile(r"c-[A-Za-z0-9]+")


def _parse_stamp(stamp: str, folder: Path) -> str:
    """Return the quarantine creation time as ISO text, falling back to mtime."""

    try:
        moment = datetime.strptime(stamp, _QUARANTINE_STAMP).replace(tzinfo=timezone.utc)
    except ValueError:
        moment = datetime.fromtimestamp(folder.stat().st_mtime, timezone.utc)
    return moment.isoformat()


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

    def logged_chapter_ids(self) -> list[str]:
        """List chapter IDs that have a non-empty recovery log on disk.

        Used only to build diagnostics; quarantine folders are ignored because
        they live in a nested directory and never match this glob.
        """

        if not self._recovery_root.is_dir():
            return []
        return sorted(
            path.stem
            for path in self._recovery_root.glob("*.log")
            if path.is_file() and path.stem.startswith("c-") and path.stat().st_size > 0
        )

    def quarantine(self, chapter_id: str) -> list[str]:
        """Atomically move a chapter's recovery log and checkpoint to quarantine.

        The authoritative Markdown chapter is never touched. Evidence is kept
        in ``.recovery/quarantine/`` so nothing is silently destroyed; the log
        simply stops participating in candidate building, which clears the
        read-only gate after access is re-assessed.
        """

        if not _CHAPTER_ID_PATTERN.fullmatch(chapter_id):
            # Log/checkpoint/quarantine paths embed the chapter id; reject any
            # shape that could escape ``.recovery`` (separators, "..", dots).
            raise NotFoundError("Recovery data not found")
        sources = [
            path
            for path in (self._log_path(chapter_id), self._checkpoint_path(chapter_id))
            if path.is_file()
        ]
        if not sources:
            return []
        stamp = datetime.now(timezone.utc).strftime(_QUARANTINE_STAMP)
        folder = self._recovery_root / "quarantine" / f"{stamp}-{chapter_id}"
        moved: list[str] = []
        with self._locks.transaction([*sources, folder]):
            folder.mkdir(parents=True, exist_ok=True)
            for source in sources:
                target = folder / source.name
                # Guard against an unlikely same-name collision within a folder.
                if target.exists():
                    target = folder / f"{source.stem}-{uuid4().hex[:8]}{source.suffix}"
                os.replace(source, target)
                # Report where the evidence now lives so the UI/audit can point
                # the author to the preserved copy rather than a silent delete.
                moved.append(target.relative_to(self.root).as_posix())
        return moved

    # Conflict copies hold both versions when an external program changed a
    # chapter mid-edit. They must be discoverable and disposable, otherwise
    # they accumulate forever and — being outside the backup authority set —
    # are lost if the local directory is damaged.
    #
    # Two producers write here: the chapter editor writes ``-disk.md`` /
    # ``-memory.md`` pairs, journal preflight writes ``-<index>.bin`` raw
    # snapshots, and per-chapter sync writes ``-sync-local.md`` /
    # ``-sync-remote.md`` pairs. All are evidence, so all are listed, previewed
    # and disposable.
    _CONFLICT_NAME = re.compile(
        r"^[0-9a-f]{32}-(disk|memory|sync-local|sync-remote)\.md$"
    )
    _JOURNAL_CONFLICT_NAME = re.compile(r"^[0-9a-f]{32}-\d+\.bin$")

    def _conflict_root(self) -> Path:
        return self._recovery_root / "conflicts"

    def _conflict_kind(self, name: str) -> str:
        match = self._CONFLICT_NAME.match(name)
        if match:
            return "sync" if match.group(1).startswith("sync-") else "chapter"
        if self._JOURNAL_CONFLICT_NAME.match(name):
            return "journal"
        return ""

    def _conflict_chapter_id(self, path: Path) -> str:
        """Best-effort chapter attribution from the preserved frontmatter."""

        try:
            document = split_frontmatter(path.read_text("utf-8"))
        except (OSError, ValueError):
            return ""
        chapter_id = document.metadata.get("id")
        return chapter_id if isinstance(chapter_id, str) else ""

    def _conflict_preview(self, path: Path) -> str:
        """First readable line of the preserved body, never the whole chapter."""

        try:
            document = split_frontmatter(path.read_text("utf-8"))
        except (OSError, ValueError):
            return ""
        flat = " ".join(document.body.split())
        return flat[:80]

    def list_conflicts(self) -> list[dict]:
        """List preserved conflict copies with size, kind and a short preview."""

        root = self._conflict_root()
        if not root.is_dir():
            return []
        items = []
        for path in sorted(root.iterdir(), key=lambda item: item.name):
            if not path.is_file():
                continue
            kind = self._conflict_kind(path.name)
            if not kind:
                continue
            stat = path.stat()
            items.append({
                "name": path.name,
                "kind": kind,
                "size": stat.st_size,
                "chapterId": self._conflict_chapter_id(path) if kind in {"chapter", "sync"} else "",
                "preview": self._conflict_preview(path) if kind in {"chapter", "sync"} else "",
                "modifiedAt": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
            })
        return items

    def read_conflict(self, name: str) -> dict:
        """Return one preserved artifact so the author can read and copy it.

        Names are strictly validated against the generated patterns, so a
        traversal attempt can never resolve outside the conflicts directory.
        """

        if not self._conflict_kind(name):
            raise NotFoundError("Conflict copy not found")
        path = self._conflict_root() / name
        if not path.is_file():
            raise NotFoundError("Conflict copy not found")
        kind = self._conflict_kind(name)
        if kind in {"chapter", "sync"}:
            try:
                document = split_frontmatter(path.read_text("utf-8"))
            except (OSError, ValueError) as exc:
                raise ConflictError("Conflict copy is not readable") from exc
            chapter_id = document.metadata.get("id")
            return {
                "name": name,
                "kind": kind,
                "chapterId": chapter_id if isinstance(chapter_id, str) else "",
                "body": document.body,
                "binary": False,
            }
        return {"name": name, "kind": kind, "chapterId": "", "body": "", "binary": True}

    def list_quarantine(self) -> list[dict]:
        """List quarantined recovery evidence so it stays visible, not buried."""

        root = self._recovery_root / "quarantine"
        if not root.is_dir():
            return []
        items = []
        for folder in sorted(root.iterdir()):
            if not folder.is_dir():
                continue
            files = sorted(item for item in folder.iterdir() if item.is_file())
            if not files:
                continue
            stamp, _, chapter_id = folder.name.partition("-")
            items.append({
                "folder": folder.name,
                "chapterId": chapter_id,
                "createdAt": _parse_stamp(stamp, folder),
                "files": [item.name for item in files],
                "size": sum(item.stat().st_size for item in files),
            })
        items.sort(key=lambda item: (item["createdAt"], item["folder"]), reverse=True)
        return items

    def dispose_quarantine(self, folders: list[str] | None = None) -> list[str]:
        """Delete quarantined evidence after explicit second confirmation."""

        root = self._recovery_root / "quarantine"
        if not root.is_dir():
            return []
        allowed = {item["folder"] for item in self.list_quarantine()}
        targets = [
            root / name for name in (folders if folders is not None else sorted(allowed))
            if name in allowed
        ]
        removed: list[str] = []
        with self._locks.transaction([*targets, root]):
            for target in targets:
                for item in sorted(target.iterdir()):
                    if item.is_file():
                        item.unlink()
                target.rmdir()
                removed.append(f"quarantine/{target.name}")
        return removed

    def dispose_conflicts(self, names: list[str] | None = None) -> list[str]:
        """Remove listed conflict copies after explicit confirmation.

        With ``names=None`` all conflict copies are removed. Names are strictly
        validated against the generated filename pattern to prevent path
        traversal. Returns the relative paths that were actually removed.
        """

        root = self._conflict_root()
        if not root.is_dir():
            return []
        candidates = self.list_conflicts()
        if names is not None:
            allowed = set(names)
            candidates = [item for item in candidates if item["name"] in allowed]
        removed: list[str] = []
        targets = [root / item["name"] for item in candidates]
        with self._locks.transaction(targets):
            for target in targets:
                if target.is_file():
                    target.unlink()
                    removed.append(target.relative_to(self.root).as_posix())
        return removed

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
            raise RecoveryDataError(RECOVERY_LOG_INVALID, "Recovery log is invalid") from exc
        previous = ZERO_HASH
        expected_seq = 1
        if entries and entries[0].seq == checkpoint.last_applied_seq + 1 and entries[0].seq != 1:
            previous = checkpoint.last_checksum
            expected_seq = checkpoint.last_applied_seq + 1
        for entry in entries:
            if entry.seq != expected_seq or entry.previous_hash != previous:
                raise RecoveryDataError(RECOVERY_CHAIN_BROKEN, "Recovery log chain is broken")
            if _entry_checksum(entry) != entry.checksum:
                raise RecoveryDataError(RECOVERY_CHECKSUM_MISMATCH, "Recovery log checksum mismatch")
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
                raise RecoveryDataError(
                    RECOVERY_BASE_HASH_MISMATCH,
                    "Recovery base file hash does not match the disk version",
                )
            if entry.base_content_hash != body_hash(body):
                raise RecoveryDataError(
                    RECOVERY_CONTENT_HASH_MISMATCH,
                    "Recovery base content hash does not match the replay state",
                )
            result = apply_edit(body, spans, entry.batch.text_ops, entry.batch.provenance_ops)
            if body_hash(result.body) != entry.after_content_hash:
                raise RecoveryDataError(
                    RECOVERY_RESULT_HASH_MISMATCH, "Recovery result hash mismatch"
                )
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
            raise RecoveryDataError(
                RECOVERY_CHECKPOINT_INVALID, "Recovery checkpoint is invalid"
            ) from exc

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
