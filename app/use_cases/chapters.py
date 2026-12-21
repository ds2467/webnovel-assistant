"""Chapter editing, transactional saving, conflicts, and recovery adoption."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
from uuid import uuid4

from app.domain.provenance import apply_edit, unknown_spans, validate_spans
from app.domain.text import (
    body_hash,
    count_words,
    file_hash,
    normalize_text,
    normalized_file_hash,
    serialize_markdown,
)
from app.models import (
    RECOVERY_LOG_INVALID,
    RECOVERY_NO_CANDIDATE,
    RECOVERY_SEQUENCE_MISMATCH,
    BusinessRuleError,
    ChapterMetadata,
    ChapterProvenance,
    ChapterRecord,
    ConflictError,
    EditBatch,
    FileState,
    HealthIssue,
    JournalOperation,
    NotFoundError,
    PathRepairResult,
    ProjectContext,
    RecoveryCandidate,
    RecoveryDataError,
    RecoveryHealthReport,
    RecoveryReceipt,
    SaveResult,
    TrashEntry,
    VolumeInfo,
)
from app.storage.atomic import AtomicFileWriter
from app.storage.file_operations import delete_operation
from app.storage.journal import JournalStore
from app.storage.locks import LockManager
from app.storage.outline_repository import ChapterCardRepository, card_relative_path
from app.storage.paths import PathGuard
from app.storage.recovery import RecoveryStore, request_fingerprint
from app.storage.repositories import (
    ChapterRepository,
    ProvenanceRepository,
    ProjectRepository,
    chapter_relative_path,
)
from app.storage.writing_stats import WritingStatsStore
from app.use_cases.bounded_cache import BoundedIdempotencyCache

if False:  # type-checking only; keeps runtime imports minimal
    from app.use_cases.trash import TrashService


RECOVERY_CONFIRMATION = "确认恢复"
RECOVERY_DISPOSE_CONFIRMATION = "确认丢弃恢复数据"
CONFLICT_DISPOSE_CONFIRMATION = "确认清理冲突副本"
CONFLICT_RESOLUTION_CONFIRMATION = "确认以内存稿覆盖"
QUARANTINE_DISPOSE_CONFIRMATION = "确认清理隔离区"
DELETE_CONFIRMATION = "确认删除"


@dataclass
class EditorBuffer:
    body: str
    spans: list
    revision: int
    last_applied_seq: int
    base_file_hash: str


class ChapterService:
    """Coordinate chapter and provenance writes without direct route storage access."""

    def __init__(self, trash=None, project_service=None):
        self._chapters = ChapterRepository()
        self._provenance = ProvenanceRepository()
        self._trash = trash
        self._projects = project_service
        self._stats = WritingStatsStore()
        self._buffers: dict[tuple[str, str], EditorBuffer] = {}
        self._idempotency = BoundedIdempotencyCache()
        self._lock = threading.RLock()

    def create_chapter(
        self,
        context: ProjectContext,
        title: str,
        volume: str,
        idempotency_key: str = "",
    ) -> ChapterRecord:
        """Create an empty chapter and its provenance entry in one transaction."""

        volume = _clean_volume(volume)
        fingerprint = _fingerprint("create", context.project_id, title, volume)
        with self._lock:
            cached = self._cached(context, idempotency_key, fingerprint)
            if cached:
                return cached
            self._ensure_volume(context, volume)
            record = self._chapters.create_record(context.root, title, volume)
            if PathGuard.resolve_relative(context.root, record.relative_path).exists():
                raise ConflictError("章节目标文件已存在，已阻止覆盖；请先修复书库路径")
            provenance = ChapterProvenance(
                chapter_id=record.metadata.id,
                updated_at=datetime.now(timezone.utc),
            )
            operations = [
                self._chapters.operation_for(context.root, record),
                self._provenance.operation_for(context.root, provenance),
            ]
            self._journal(context, record.metadata.id).execute(operations)
            self._remember(context, idempotency_key, fingerprint, record)
            return record

    def get_chapter(self, context: ProjectContext, chapter_id: str) -> ChapterRecord:
        """Read the current authoritative chapter from disk."""

        return self._chapters.get(context.root, chapter_id)

    def rename_chapter(
        self,
        context: ProjectContext,
        chapter_id: str,
        title: str | None,
        expected_file_hash: str,
        idempotency_key: str = "",
        status: str | None = None,
    ) -> ChapterRecord:
        """Update a chapter title and/or lifecycle status without touching its body."""

        if title is None and status is None:
            raise BusinessRuleError("没有需要更新的章节属性")
        if title is not None:
            title = title.strip()
            if not title:
                raise BusinessRuleError("Chapter title cannot be blank")
        if status is not None and status not in {"草稿", "修改中", "定稿", "已发布"}:
            raise BusinessRuleError("未知的章节状态")
        fingerprint = _fingerprint(
            "rename", context.project_id, chapter_id, title, status, expected_file_hash
        )
        with self._lock:
            cached = self._cached(context, idempotency_key, fingerprint)
            if cached:
                return cached
            record = self._chapters.get(context.root, chapter_id)
            if record.file_hash != expected_file_hash:
                raise ConflictError("Chapter has changed on disk")
            changes: dict = {"updated_at": datetime.now(timezone.utc)}
            if title is not None:
                changes["title"] = title
            if status is not None:
                changes["status"] = status
            metadata = record.metadata.model_copy(update=changes)
            updated = record.model_copy(update={"metadata": metadata})
            transaction = self._journal(context, chapter_id).execute(
                [self._chapters.operation_for(context.root, updated)]
            )
            new_hash = transaction.after_hashes[record.relative_path] or ""
            buffer = self._buffers.get((str(context.project_id), chapter_id))
            if buffer:
                buffer.base_file_hash = new_hash
            result = updated.model_copy(update={"file_hash": new_hash})
            self._remember(context, idempotency_key, fingerprint, result)
            return result

    def delete_chapter(
        self,
        context: ProjectContext,
        chapter_id: str,
        expected_file_hash: str,
        confirmation: str,
        idempotency_key: str = "",
    ) -> TrashEntry | None:
        """Move a chapter to local trash (when available) and delete its artifacts."""

        if confirmation != DELETE_CONFIRMATION:
            raise BusinessRuleError("Deleting a chapter requires explicit confirmation")
        fingerprint = _fingerprint(
            "delete", context.project_id, chapter_id, expected_file_hash
        )
        with self._lock:
            cached = self._cached(context, idempotency_key, fingerprint)
            if cached is not None:
                return cached if isinstance(cached, TrashEntry) else None
            record = self._chapters.get(context.root, chapter_id)
            if record.file_hash != expected_file_hash:
                raise ConflictError("Chapter has changed on disk")
            recovery = RecoveryStore(context.root)
            pending = [
                entry
                for entry in recovery.read_entries(chapter_id)
                if entry.seq > record.metadata.last_applied_seq
            ]
            if pending:
                raise BusinessRuleError(
                    "Adopt or discard pending recovery content before deleting"
                )
            operations = [delete_operation(context.root, record.relative_path)]
            provenance = self._provenance.delete_operation_for(context.root, chapter_id)
            if provenance:
                operations.append(provenance)
            card_path = PathGuard.resolve_relative(context.root, card_relative_path(chapter_id))
            card_text = ""
            if card_path.is_file():
                try:
                    card_text = card_path.read_text("utf-8")
                except (OSError, UnicodeError) as exc:
                    raise ConflictError("章卡文件无法读取，已取消删除") from exc
                operations.append(
                    ChapterCardRepository().delete_operation_for(context.root, chapter_id)
                )
            operations.extend(recovery.delete_operations(chapter_id))
            entry = None
            if self._trash is not None:
                entry = self._trash.archive_chapter(
                    project_id=context.project_id,
                    root=context.root,
                    record=record,
                    provenance=self._provenance.get(context.root, chapter_id),
                    card_text=card_text,
                )
            try:
                self._journal(context, chapter_id).execute(operations)
            except Exception:
                if entry is not None and self._trash is not None:
                    self._trash.discard(entry.trash_id)
                raise
            self._buffers.pop((str(context.project_id), chapter_id), None)
            result = entry if entry is not None else True
            self._remember(context, idempotency_key, fingerprint, result)
            return entry

    def list_chapters(self, context: ProjectContext) -> list[ChapterRecord]:
        """Read the ordered chapter catalog without changing editor state."""

        return self._chapters.list(context.root)

    # --- volume management & chapter ordering ---

    def list_volumes(self, context: ProjectContext) -> list[VolumeInfo]:
        """Return configured + chapter-backed volumes in display order."""

        names = self._current_volume_names(context)
        records = self._chapters.list(context.root)
        infos: list[VolumeInfo] = []
        for index, name in enumerate(names):
            items = [item for item in records if item.metadata.volume == name]
            infos.append(VolumeInfo(
                name=name,
                order=index,
                chapter_count=len(items),
                word_count=sum(item.metadata.word_count for item in items),
            ))
        return infos

    def add_volume(self, context: ProjectContext, name: str) -> list[VolumeInfo]:
        """Append an empty volume to the project's display order."""

        cleaned = _clean_volume(name)
        with self._lock:
            names = self._current_volume_names(context)
            if cleaned in names:
                raise BusinessRuleError("分卷已存在")
            self._save_volume_order(context, [*names, cleaned])
            return self.list_volumes(context)

    def rename_volume(
        self, context: ProjectContext, old_name: str, new_name: str
    ) -> list[VolumeInfo]:
        """Rename a volume, move its chapter files and update the volume order atomically."""

        old_clean = _clean_volume(old_name)
        new_clean = _clean_volume(new_name)
        with self._lock:
            names = self._current_volume_names(context)
            if old_clean not in names:
                raise NotFoundError("Volume not found")
            if new_clean != old_clean and new_clean in names:
                raise BusinessRuleError("分卷已存在")
            if new_clean == old_clean:
                return self.list_volumes(context)
            records = self._chapters.list(context.root)
            now = datetime.now(timezone.utc)
            updated: dict[str, ChapterRecord] = {}
            for record in records:
                if record.metadata.volume != old_clean:
                    continue
                metadata = record.metadata.model_copy(
                    update={"volume": new_clean, "updated_at": now}
                )
                updated[record.metadata.id] = record.model_copy(update={"metadata": metadata})
            renamed_order = [new_clean if name == old_clean else name for name in names]
            operations = self._relocation_operations(context.root, records, updated)
            operations.append(self._volume_order_operation(context.root, renamed_order))
            JournalStore(context.root, "volume-rename").execute(operations)
            if self._projects is not None:
                # Refresh the in-memory config from the freshly committed project.json.
                self._projects.set_volume_order(context.project_id, renamed_order)
            self.invalidate_project_buffers(context.project_id)
            self._prune_empty_volume_dirs(context.root)
            return self.list_volumes(context)

    def delete_volume(self, context: ProjectContext, name: str) -> list[VolumeInfo]:
        """Delete an empty volume; chapters must be moved or removed first."""

        cleaned = _clean_volume(name)
        with self._lock:
            names = self._current_volume_names(context)
            if cleaned not in names:
                raise NotFoundError("Volume not found")
            records = self._chapters.list(context.root)
            if any(record.metadata.volume == cleaned for record in records):
                raise BusinessRuleError("分卷内还有章节，请先移动或删除章节")
            self._save_volume_order(context, [item for item in names if item != cleaned])
            self._prune_empty_volume_dirs(context.root)
            return self.list_volumes(context)

    def reorder_volumes(
        self, context: ProjectContext, names: list[str]
    ) -> list[VolumeInfo]:
        """Persist a complete permutation of the current volume names."""

        cleaned = [_clean_volume(name) for name in names]
        if len(cleaned) != len(set(cleaned)):
            raise BusinessRuleError("分卷顺序包含重复项")
        with self._lock:
            current = self._current_volume_names(context)
            if set(cleaned) != set(current):
                raise BusinessRuleError("分卷顺序必须包含全部分卷")
            self._save_volume_order(context, cleaned)
            return self.list_volumes(context)

    def move_chapter(
        self, context: ProjectContext, chapter_id: str, volume: str, position: int
    ) -> ChapterRecord:
        """Move/reorder a chapter and renumber affected volumes atomically."""

        target_volume = _clean_volume(volume)
        with self._lock:
            records = self._chapters.list(context.root)
            moving = next((item for item in records if item.metadata.id == chapter_id), None)
            if moving is None:
                raise NotFoundError("Chapter not found")
            names = self._current_volume_names(context)
            if target_volume not in names:
                names.append(target_volume)
                self._save_volume_order(context, names)
            source_volume = moving.metadata.volume
            target_peers = [
                item for item in records
                if item.metadata.volume == target_volume and item.metadata.id != chapter_id
            ]
            index = max(0, min(int(position), len(target_peers)))
            ordered_target = [*target_peers[:index], moving, *target_peers[index:]]
            now = datetime.now(timezone.utc)
            changes: dict[str, ChapterRecord] = {}
            for order, record in enumerate(ordered_target, start=1):
                if record.metadata.volume != target_volume or record.metadata.order != order:
                    metadata = record.metadata.model_copy(
                        update={"volume": target_volume, "order": order, "updated_at": now}
                    )
                    changes[record.metadata.id] = record.model_copy(update={"metadata": metadata})
            if source_volume != target_volume:
                source_peers = [
                    item for item in records
                    if item.metadata.volume == source_volume and item.metadata.id != chapter_id
                ]
                for order, record in enumerate(source_peers, start=1):
                    if record.metadata.order != order:
                        metadata = record.metadata.model_copy(
                            update={"order": order, "updated_at": now}
                        )
                        changes[record.metadata.id] = record.model_copy(
                            update={"metadata": metadata}
                        )
            if changes:
                operations = self._relocation_operations(context.root, records, changes)
                JournalStore(context.root, "chapter-order").execute(operations)
                self.invalidate_project_buffers(context.project_id)
                self._prune_empty_volume_dirs(context.root)
            return self._chapters.get(context.root, chapter_id)

    def _relocation_operations(
        self,
        root: Path,
        records: list[ChapterRecord],
        updated: dict[str, ChapterRecord],
    ) -> list[JournalOperation]:
        """Rewrite changed frontmatter and move chapter files in one journal transaction.

        Chapters listed in ``updated`` land on the canonical ``05-正文/<卷>/第NN章.md``
        path derived from their new volume/order; every other chapter keeps its
        current path. Files vacated by the move are removed in the same transaction.
        """

        placement: dict[str, str] = {}
        for record in records:
            chapter = updated.get(record.metadata.id)
            if chapter is None:
                placement[record.metadata.id] = record.relative_path
            else:
                placement[record.metadata.id] = chapter_relative_path(
                    chapter.metadata.volume, chapter.metadata.order
                )
        occupied: dict[str, str] = {}
        for chapter_id, relative_path in placement.items():
            other = occupied.get(relative_path)
            if other is not None and other != chapter_id:
                raise ConflictError("章节文件路径冲突，请先修复书库路径后再操作")
            occupied[relative_path] = chapter_id
        current_paths = {record.relative_path for record in records}
        for record in records:
            chapter = updated.get(record.metadata.id)
            if chapter is None:
                continue
            target_path = placement[record.metadata.id]
            if (
                target_path != record.relative_path
                and target_path not in current_paths
                and PathGuard.resolve_relative(root, target_path).exists()
            ):
                raise ConflictError("章节目标路径已被其他文件占用，已阻止覆盖")
        operations: list[JournalOperation] = []
        for record in records:
            chapter = updated.get(record.metadata.id)
            if chapter is None:
                continue
            target = chapter.model_copy(update={"relative_path": placement[record.metadata.id]})
            operations.append(self._chapters.operation_for(root, target))
        live_paths = set(placement.values())
        for record in records:
            if record.relative_path in live_paths:
                continue
            operations.append(delete_operation(root, record.relative_path))
        return operations

    def _volume_order_operation(self, root: Path, names: list[str]) -> JournalOperation:
        """Build a project.json update for the volume display order."""

        config = ProjectRepository().load(root)
        updated = config.model_copy(update={"volume_order": list(names)})
        payload = (
            json.dumps(updated.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2)
            + "\n"
        )
        project_path = PathGuard.resolve_relative(root, "project.json")
        return JournalOperation(
            op="update",
            path="project.json",
            before_state=FileState.PRESENT,
            after_state=FileState.PRESENT,
            before_hash=file_hash(project_path),
            after_content=payload,
            after_hash=normalized_file_hash(payload),
        )

    def _prune_empty_volume_dirs(self, root: Path) -> None:
        """Remove empty folders left behind under 05-正文 (best effort)."""

        chapter_root = root / "05-正文"
        if not chapter_root.is_dir():
            return
        for directory in chapter_root.iterdir():
            if not directory.is_dir():
                continue
            try:
                directory.rmdir()
            except OSError:
                pass

    # --- library path health ---

    def path_issues(self, context: ProjectContext) -> list[HealthIssue]:
        """Report chapters whose on-disk path disagrees with volume/order metadata."""

        records = self._chapters.list(context.root)
        counts: dict[str, int] = {}
        for record in records:
            canonical = chapter_relative_path(record.metadata.volume, record.metadata.order)
            counts[canonical] = counts.get(canonical, 0) + 1
        issues: list[HealthIssue] = []
        reported_conflicts: set[str] = set()
        for record in records:
            canonical = chapter_relative_path(record.metadata.volume, record.metadata.order)
            if counts[canonical] > 1:
                if canonical in reported_conflicts:
                    continue
                reported_conflicts.add(canonical)
                issues.append(HealthIssue(
                    severity="warning",
                    code="CHAPTER_PATH_CONFLICT",
                    message=f"分卷《{record.metadata.volume}》中存在重复的章节序号，修复前请先调整章节顺序。",
                ))
            elif record.relative_path != canonical:
                issues.append(HealthIssue(
                    severity="warning",
                    code="CHAPTER_PATH_MISMATCH",
                    message=f"章节《{record.metadata.title}》的文件位置与分卷/序号不一致，可运行路径修复。",
                    entry_id=record.metadata.id,
                ))
        return issues

    def repair_chapter_paths(self, context: ProjectContext) -> PathRepairResult:
        """Move chapter files back to their canonical volume/order paths in one transaction."""

        with self._lock:
            records = self._chapters.list(context.root)
            updated: dict[str, ChapterRecord] = {}
            for record in records:
                canonical = chapter_relative_path(record.metadata.volume, record.metadata.order)
                if record.relative_path != canonical:
                    updated[record.metadata.id] = record
            if updated:
                operations = self._relocation_operations(context.root, records, updated)
                JournalStore(context.root, "chapter-paths").execute(operations)
                self.invalidate_project_buffers(context.project_id)
            self._prune_empty_volume_dirs(context.root)
            return PathRepairResult(repaired=len(updated), chapter_ids=list(updated))

    def _current_volume_names(self, context: ProjectContext) -> list[str]:
        config = ProjectRepository().load(context.root)
        names = []
        for name in config.volume_order:
            if isinstance(name, str) and name.strip() and name not in names:
                names.append(name)
        for record in self._chapters.list(context.root):
            if record.metadata.volume not in names:
                names.append(record.metadata.volume)
        return names

    def _ensure_volume(self, context: ProjectContext, volume: str) -> None:
        names = self._current_volume_names(context)
        if volume not in names:
            self._save_volume_order(context, [*names, volume])

    def _save_volume_order(self, context: ProjectContext, names: list[str]) -> None:
        if self._projects is not None:
            self._projects.set_volume_order(context.project_id, names)
        else:
            ProjectRepository().save_fields(context.root, {"volume_order": names})

    def chapters_with_recovery(
        self, context: ProjectContext, records: list[ChapterRecord]
    ) -> set[str]:
        """Flag chapters whose recovery log holds entries beyond the saved version."""

        recovery = RecoveryStore(context.root)
        flagged: set[str] = set()
        for record in records:
            chapter_id = record.metadata.id
            try:
                if not recovery.has_entries(chapter_id):
                    continue
                entries = recovery.read_entries(chapter_id)
            except (ConflictError, OSError):
                # A damaged log must stay visible so the author can resolve it.
                flagged.add(chapter_id)
                continue
            if any(entry.seq > record.metadata.last_applied_seq for entry in entries):
                flagged.add(chapter_id)
        return flagged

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
        with self._lock:
            cached = self._cached(context, idempotency_key, fingerprint)
            if cached:
                return cached
            record = self._chapters.get(context.root, chapter_id)
            buffer = self._buffer_for(context, record)
            self._assert_current_disk(context, record, buffer, expected_file_hash)
            result = self._save_buffer(context, record, buffer)
            self._remember(context, idempotency_key, fingerprint, result)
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
            raise RecoveryDataError(
                RECOVERY_SEQUENCE_MISMATCH,
                "Chapter and provenance recovery sequences differ",
            )
        return RecoveryStore(context.root).build_candidate(
            chapter_id,
            record.body,
            provenance.spans,
            record.file_hash,
            record.metadata.last_applied_seq,
        )

    def recovery_health(self, context: ProjectContext) -> list[RecoveryHealthReport]:
        """Classify each chapter with a recovery log as recoverable or invalid.

        This never mutates project data. Invalid states carry a distinct code so
        the UI can offer an explicit disposal action instead of a dead end.
        """

        store = RecoveryStore(context.root)
        reports: list[RecoveryHealthReport] = []
        for chapter_id in store.logged_chapter_ids():
            try:
                candidate = self.recovery_candidate(context, chapter_id)
            except RecoveryDataError as exc:
                reports.append(RecoveryHealthReport(
                    chapter_id=chapter_id, state="invalid",
                    code=exc.code, message=str(exc),
                ))
                continue
            except (ConflictError, OSError) as exc:
                reports.append(RecoveryHealthReport(
                    chapter_id=chapter_id, state="invalid",
                    code=RECOVERY_LOG_INVALID, message=str(exc),
                ))
                continue
            if candidate:
                reports.append(RecoveryHealthReport(
                    chapter_id=chapter_id, state="recoverable",
                    message="存在可接管的未保存修订。",
                ))
        return reports

    def dispose_recovery(
        self,
        context: ProjectContext,
        chapter_id: str | None,
        confirmation: str,
    ) -> list[str]:
        """Quarantine recovery logs for one or all chapters after confirmation.

        Authoritative chapter bodies are untouched. In-memory buffers for the
        affected chapters are dropped so stale content cannot be replayed after
        the read-only gate is re-assessed.
        """

        if confirmation != RECOVERY_DISPOSE_CONFIRMATION:
            raise BusinessRuleError("丢弃恢复数据需要显式确认")
        store = RecoveryStore(context.root)
        if chapter_id:
            targets = [chapter_id]
        else:
            targets = store.logged_chapter_ids()
        moved: list[str] = []
        with self._lock:
            for target in targets:
                moved.extend(store.quarantine(target))
                self._buffers.pop((str(context.project_id), target), None)
                try:
                    self._repair_disk_provenance(context, self._chapters.get(context.root, target))
                except NotFoundError:
                    continue
        return moved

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
            raise RecoveryDataError(RECOVERY_NO_CANDIDATE, "No recovery candidate is available")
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

    def pending_recovery_count(self, context: ProjectContext) -> int:
        """Detect pending recovery on the server before enabling project writes."""

        recovery = RecoveryStore(context.root)
        count = 0
        for record in self._chapters.list(context.root):
            if not recovery.has_entries(record.metadata.id):
                continue
            if self.recovery_candidate(context, record.metadata.id):
                count += 1
        return count

    def invalidate_buffer(self, context: ProjectContext, chapter_id: str) -> None:
        """Discard a stale in-memory buffer after an explicit rollback."""

        with self._lock:
            self._buffers.pop((str(context.project_id), chapter_id), None)

    def invalidate_project_buffers(self, project_id) -> None:
        """Prevent buffers from a previous project session from being revived."""

        prefix = str(project_id)
        with self._lock:
            for key in [key for key in self._buffers if key[0] == prefix]:
                self._buffers.pop(key, None)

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
        try:
            self._stats.record_save(
                context.root, record.metadata.word_count, count_words(buffer.body)
            )
        except (OSError, ValueError, ConflictError):
            # Statistics are best-effort and must never block saving a chapter.
            pass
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

    def _cached(self, context: ProjectContext, key: str, fingerprint: str):
        if not key:
            return None
        return self._idempotency.get((str(context.project_id), key), fingerprint)

    def _remember(
        self, context: ProjectContext, key: str, fingerprint: str, result
    ) -> None:
        if key:
            self._idempotency.remember((str(context.project_id), key), fingerprint, result)


def _fingerprint(kind: str, *parts) -> str:
    payload = json.dumps([kind, *map(str, parts)], ensure_ascii=False).encode("utf-8")
    from app.domain.text import hash_bytes

    return hash_bytes(payload)


def _clean_volume(value: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise BusinessRuleError("分卷名称不能为空")
    if len(cleaned) > 100:
        raise BusinessRuleError("分卷名称不能超过 100 个字符")
    if cleaned in (".", "..") or any(character in cleaned for character in '\\/:*?"<>|'):
        raise BusinessRuleError("分卷名称包含非法字符")
    return cleaned
