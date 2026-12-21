"""Recoverable trash use cases for chapters and local project folders."""

from __future__ import annotations

import json
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from app.models import (
    AuthorizationError,
    TRASH_DELETE_CONFIRMATION,
    ChapterMetadata,
    ChapterProvenance,
    ChapterRecord,
    ConflictError,
    NotFoundError,
    Platform,
    TrashEntry,
    TrashRestoreResult,
    BusinessRuleError,
)
from app.storage.file_operations import content_operation
from app.storage.outline_repository import card_relative_path
from app.storage.repositories import ChapterRepository, ProvenanceRepository
from app.storage.journal import JournalStore
from app.storage.paths import PathGuard
from app.storage.trash import TrashStore


class TrashService:
    """Archive deleted work locally; restoring is an explicit author action."""

    def __init__(self, store: TrashStore, project_service=None):
        self._store = store
        self._projects = project_service
        self._chapters = ChapterRepository()
        self._provenance = ProvenanceRepository()
        self._lock = threading.RLock()

    def bind_project_service(self, project_service) -> None:
        self._projects = project_service

    def list_entries(self) -> list[TrashEntry]:
        entries = self._store.load_index().entries
        return sorted(entries, key=lambda item: item.deleted_at, reverse=True)

    def archive_chapter(
        self,
        *,
        project_id: UUID,
        root: Path,
        record: ChapterRecord,
        provenance: ChapterProvenance,
        card_text: str,
        project_name: str = "",
    ) -> TrashEntry:
        """Snapshot chapter body/metadata/card before the delete transaction runs."""

        trash_id = f"trash-{uuid4().hex}"
        entry = TrashEntry(
            trash_id=trash_id,
            kind="chapter",
            title=record.metadata.title,
            project_id=str(project_id),
            project_name=project_name or _project_name(root),
            root=str(root.resolve(strict=False)),
            chapter_id=record.metadata.id,
            detail=f"{record.metadata.word_count} 字 · 章节正文与章卡",
            deleted_at=datetime.now(timezone.utc),
        )
        with self._lock:
            self._store.write_chapter_payload(trash_id, {
                "projectId": str(project_id),
                "root": entry.root,
                "chapter": record.metadata.model_dump(mode="json", by_alias=True),
                "body": record.body,
                "relativePath": record.relative_path,
                "provenance": provenance.model_dump(mode="json", by_alias=True),
                "cardText": card_text,
            })
            try:
                self._append_entry(entry)
            except Exception:
                self._store.discard_unindexed(trash_id)
                raise
            return entry

    def archive_project(
        self,
        *,
        project_id: UUID,
        root: Path,
        project_name: str,
        platform: str = "无",
    ) -> TrashEntry:
        """Move one verified project directory into the app-level trash."""

        trash_id = f"trash-{uuid4().hex}"
        normalized = root.resolve(strict=False)
        target = self._store.payload_dir(trash_id) / "project"
        with self._lock:
            try:
                self._store.move_directory(normalized, target)
            except ConflictError:
                raise
            except OSError as exc:
                raise ConflictError("移入回收站失败，本地书库未改动") from exc
            entry = TrashEntry(
                trash_id=trash_id,
                kind="project",
                title=project_name,
                project_id=str(project_id),
                project_name=project_name,
                root=str(normalized),
                platform=platform,
                detail="本地书库目录（正文、设定与索引）",
                deleted_at=datetime.now(timezone.utc),
            )
            try:
                self._append_entry(entry)
            except Exception:
                moved_back = False
                try:
                    self._store.move_directory(target, normalized)
                    moved_back = True
                except ConflictError:
                    pass
                # Only discard the payload when the directory is safely back
                # in its original location; otherwise keep the only full copy.
                if moved_back:
                    self._store.discard_unindexed(trash_id)
                raise
            return entry

    def discard(self, trash_id: str) -> None:
        """Roll back an archive that never reached deletion (internal only)."""

        with self._lock:
            self._remove_entry(trash_id)
            self._store.discard_unindexed(trash_id)

    def restore(self, trash_id: str) -> TrashRestoreResult:
        with self._lock:
            entry = self._find(trash_id)
            if entry.kind == "chapter":
                return self._restore_chapter(entry)
            return self._restore_project(entry)

    def delete_permanent(self, trash_id: str, confirmation: str) -> None:
        if confirmation != TRASH_DELETE_CONFIRMATION:
            raise BusinessRuleError("彻底删除回收站项目需要输入确认词")
        with self._lock:
            entry = self._find(trash_id)
            self._store.remove_payload(entry.trash_id)
            self._remove_entry(entry.trash_id)

    def _restore_chapter(self, entry: TrashEntry) -> TrashRestoreResult:
        payload = self._store.read_chapter_payload(entry.trash_id)
        root = Path(payload.get("root") or entry.root)
        if not root.is_dir() or not (root / "project.json").is_file():
            raise BusinessRuleError("作品书库目录不存在，无法恢复章节；请先恢复或重新打开作品")
        try:
            config = json.loads((root / "project.json").read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("书库目录的 project.json 无法校验，已取消恢复") from exc
        if str(config.get("projectId") or config.get("project_id") or "") != entry.project_id:
            raise ConflictError("书库目录与回收站记录不一致，已取消恢复")
        chapter_id = str(payload.get("chapter", {}).get("id") or entry.chapter_id or "")
        if not chapter_id:
            raise ConflictError("回收站中的章节记录缺少章节 ID，无法恢复")
        records = self._chapters.list(root)
        if any(item.metadata.id == chapter_id for item in records):
            raise ConflictError("相同章节 ID 仍存在，无法恢复；请先移除现有章节")
        relative = str(payload.get("relativePath") or "").replace("\\", "/")
        if not relative:
            raise ConflictError("回收站中的章节记录缺少文件路径，无法恢复")
        relative_parts = Path(relative).parts
        if (
            Path(relative).is_absolute()
            or ".." in relative_parts
            or len(relative_parts) != 3
            or relative_parts[0] != "05-正文"
            or Path(relative).suffix.lower() != ".md"
        ):
            raise ConflictError("回收站中的章节文件路径不在正文目录内，已取消恢复")
        try:
            target = PathGuard.resolve_relative(root.resolve(strict=False), relative)
        except AuthorizationError as exc:
            raise ConflictError("回收站中的章节文件路径非法，已取消恢复") from exc
        if target.exists():
            raise ConflictError("同名章节文件仍存在，无法恢复；请先移动或重命名现有章节")
        try:
            metadata = ChapterMetadata.model_validate(payload.get("chapter") or {})
        except ValueError as exc:
            raise ConflictError("回收站中的章节元数据损坏，无法恢复") from exc
        record = ChapterRecord(
            metadata=metadata,
            body=str(payload.get("body") or ""),
            relative_path=relative,
            file_hash="",
        )
        operations = [self._chapters.operation_for(root, record)]
        provenance_raw = payload.get("provenance")
        if isinstance(provenance_raw, dict):
            try:
                provenance = ChapterProvenance.model_validate(provenance_raw)
            except ValueError as exc:
                raise ConflictError("回收站中的章节来源记录损坏，无法恢复") from exc
            operations.append(self._provenance.operation_for(root, provenance))
        card_text = str(payload.get("cardText") or "")
        if card_text:
            card_relative = card_relative_path(chapter_id)
            if (root / card_relative).exists():
                raise ConflictError("同名章卡文件仍存在，无法恢复；请先移除现有章卡")
            operations.append(content_operation(root, card_relative, card_text))
        try:
            JournalStore(root, chapter_id).execute(operations)
        except ConflictError:
            raise
        except Exception as exc:
            raise ConflictError("章节恢复写入失败，原书库未改动") from exc
        self._remove_entry(entry.trash_id)
        self._store.remove_payload(entry.trash_id)
        return TrashRestoreResult(
            trash_id=entry.trash_id,
            kind="chapter",
            project_id=entry.project_id,
            project_name=entry.project_name,
            chapter_id=chapter_id,
            message=f"已恢复章节「{entry.title}」",
        )

    def _restore_project(self, entry: TrashEntry) -> TrashRestoreResult:
        payload_dir = self._store.payload_dir(entry.trash_id) / "project"
        if not payload_dir.is_dir():
            raise ConflictError("回收站中的书库目录缺失，无法恢复")
        target = Path(entry.root)
        if target.exists():
            raise ConflictError("原书库目录已存在同名文件夹，请先移走后再恢复")
        try:
            self._store.move_directory(payload_dir, target)
        except ConflictError:
            raise
        if self._projects is not None:
            try:
                self._projects.create_or_open(
                    str(target), entry.project_name, Platform(entry.platform or "无")
                )
            except Exception as exc:
                try:
                    self._store.move_directory(target, payload_dir)
                except ConflictError:
                    pass
                raise ConflictError("恢复作品登记失败，书库目录已放回回收站") from exc
        self._remove_entry(entry.trash_id)
        self._store.remove_payload(entry.trash_id)
        return TrashRestoreResult(
            trash_id=entry.trash_id,
            kind="project",
            project_id=entry.project_id,
            project_name=entry.project_name,
            message=f"已恢复作品「{entry.project_name}」",
        )

    def _append_entry(self, entry: TrashEntry) -> None:
        document = self._store.load_index()
        document.entries = [item for item in document.entries if item.trash_id != entry.trash_id]
        document.entries.append(entry)
        self._store.save_index(document)

    def _remove_entry(self, trash_id: str) -> None:
        document = self._store.load_index()
        document.entries = [item for item in document.entries if item.trash_id != trash_id]
        self._store.save_index(document)

    def _find(self, trash_id: str) -> TrashEntry:
        try:
            entries = self._store.load_index().entries
        except ValueError as exc:
            raise NotFoundError("回收站项目不存在") from exc
        for entry in entries:
            if entry.trash_id == trash_id:
                return entry
        raise NotFoundError("回收站项目不存在或已恢复")


def _project_name(root: Path) -> str:
    try:
        data = json.loads((root / "project.json").read_text("utf-8"))
        return str(data.get("name") or "").strip() or root.name
    except (OSError, UnicodeError, ValueError):
        return root.name