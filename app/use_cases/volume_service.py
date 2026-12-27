"""Volume management, chapter ordering, path health and repair (ChapterService mixin)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from app.domain.text import file_hash, normalized_file_hash
from app.models import (
    BusinessRuleError,
    ChapterRecord,
    ConflictError,
    FileState,
    HealthIssue,
    JournalOperation,
    NotFoundError,
    PathRepairResult,
    ProjectContext,
    VolumeInfo,
)
from app.storage.file_operations import delete_operation
from app.storage.journal import JournalStore
from app.storage.paths import PathGuard
from app.storage.repositories import ProjectRepository, chapter_relative_path
from app.use_cases.chapter_support import _clean_volume


class VolumeService:
    """Mix in volume ordering, chapter relocation and library path repair."""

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
        before_hashes = {
            record.relative_path: record.file_hash for record in records
        }
        for record in records:
            chapter = updated.get(record.metadata.id)
            if chapter is None:
                continue
            target = chapter.model_copy(update={"relative_path": placement[record.metadata.id]})
            expected_before_hash = before_hashes.get(target.relative_path)
            operations.append(
                self._chapters.operation_for(root, target, expected_before_hash)
            )
        live_paths = set(placement.values())
        for record in records:
            if record.relative_path in live_paths:
                continue
            operations.append(
                delete_operation(root, record.relative_path, record.file_hash)
            )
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
