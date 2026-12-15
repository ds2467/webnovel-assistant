"""Application workflows for authorized exports, backups, and restores."""

import hashlib
import json
from pathlib import Path
import re
import threading
from uuid import UUID

from app.domain.text import count_words, file_hash, normalize_text
from app.models import (
    BackupResult,
    BusinessRuleError,
    ChapterRecord,
    ConflictError,
    ExportResult,
    FileState,
    GrantKind,
    NotFoundError,
    ProjectContext,
    RestoreResult,
    WriteGrant,
)
from app.storage.atomic import AtomicFileWriter
from app.storage.backup import BackupStore
from app.storage.locks import LockManager
from app.storage.paths import PathGuard
from app.storage.repositories import ChapterRepository
from app.use_cases.bounded_cache import BoundedIdempotencyCache
from app.use_cases.projects import ProjectService


OVERWRITE_CONFIRMATION = "确认覆盖"


class TransferService:
    """Export saved chapter bodies without modifying authoritative project files."""

    def __init__(self, project_service: ProjectService):
        self._projects = project_service
        self._chapters = ChapterRepository()
        self._backups = BackupStore()
        self._idempotency = BoundedIdempotencyCache()
        self._lock = threading.RLock()

    def export_chapters(
        self,
        context: ProjectContext,
        chapter_ids: list[str],
        destination: str,
        one_time_grant: str,
        export_format: str = "markdown",
        overwrite_confirmation: str | None = None,
        idempotency_key: str = "",
    ) -> ExportResult:
        """Render, atomically write, and consume one destination-bound grant.

        ``markdown`` keeps the original per-chapter Markdown output; ``txt``
        renders a whole-book plain-text manuscript with a volume/chapter TOC.
        """

        fingerprint = _export_fingerprint(
            chapter_ids, destination, one_time_grant, export_format, overwrite_confirmation
        )
        cached = self._cached_result(context.project_id, idempotency_key, fingerprint)
        if cached:
            return cached
        target = self._authorized_target(context, destination, one_time_grant, export_format)
        grant = self._projects.one_time_grant_for(
            context, one_time_grant, GrantKind.EXPORT
        )
        with LockManager(context.root).transaction([target]):
            target = PathGuard.resolve(target.parent, target.name, grant)
            chapters = self._select_chapters(context.root, chapter_ids)
            if export_format == "txt":
                book_name = self._projects.config_for(context.project_id).name
                content = _render_txt(chapters, book_name)
            else:
                content = _render_markdown(chapters)
            word_count = sum(count_words(chapter.body) for chapter in chapters)
            result_hash = self._write_target(
                target, content, grant, overwrite_confirmation
            )
            self._projects.consume_one_time_grant(
                context, one_time_grant, GrantKind.EXPORT
            )
        result = ExportResult(
            path=str(target),
            file_hash=result_hash,
            word_count=word_count,
            chapter_ids=[chapter.metadata.id for chapter in chapters],
        )
        self._remember_result(context.project_id, idempotency_key, fingerprint, result)
        return result

    def create_backup(
        self,
        context: ProjectContext,
        target: str,
        one_time_grant: str,
        kind: str,
        base_backup_id: str | None,
        idempotency_key: str = "",
    ) -> BackupResult:
        """Create an immutable backup and consume its grant only after registration."""

        fingerprint = _request_fingerprint(
            {
                "operation": "backup",
                "target": target,
                "oneTimeGrant": one_time_grant,
                "kind": kind,
                "baseBackupId": base_backup_id,
            }
        )
        cached = self._cached_result(context.project_id, idempotency_key, fingerprint)
        if cached:
            if isinstance(cached, BackupResult):
                self._projects.record_backup_success(context, cached)
            return cached
        grant = self._projects.one_time_grant_for(
            context, one_time_grant, GrantKind.BACKUP
        )
        result = self._backups.create(
            context.root,
            context.project_id,
            Path(target),
            kind,
            base_backup_id,
            grant,
        )
        self._projects.consume_one_time_grant(
            context, one_time_grant, GrantKind.BACKUP
        )
        self._projects.record_backup_success(context, result)
        self._remember_result(context.project_id, idempotency_key, fingerprint, result)
        return result

    def restore_backup(
        self,
        context: ProjectContext,
        backup_target: str,
        backup_id: str,
        destination: str,
        one_time_grant: str,
        idempotency_key: str = "",
    ) -> RestoreResult:
        """Verify a backup chain and restore it without touching the active project."""

        fingerprint = _request_fingerprint(
            {
                "operation": "restore",
                "backupTarget": backup_target,
                "backupId": backup_id,
                "destination": destination,
                "oneTimeGrant": one_time_grant,
            }
        )
        cached = self._cached_result(context.project_id, idempotency_key, fingerprint)
        if cached:
            return cached
        grant = self._projects.one_time_grant_for(
            context, one_time_grant, GrantKind.RESTORE
        )
        result = self._backups.restore(
            context.root,
            context.project_id,
            Path(backup_target),
            backup_id,
            Path(destination),
            grant,
        )
        self._projects.consume_one_time_grant(
            context, one_time_grant, GrantKind.RESTORE
        )
        self._remember_result(context.project_id, idempotency_key, fingerprint, result)
        return result

    def list_backups(
        self,
        context: ProjectContext,
        target: str,
        one_time_grant: str,
    ) -> list[BackupResult]:
        """Authorize a target root with a restore grant, then list its backups."""

        grant = self._projects.one_time_grant_for(context, one_time_grant, GrantKind.RESTORE)
        authorized_target = PathGuard.resolve(Path(target), ".", grant)
        return self._backups.list_backups(authorized_target, context.project_id, context.root)

    def _authorized_target(
        self, context: ProjectContext, destination: str, token: str, export_format: str
    ) -> Path:
        path = _export_destination(destination, export_format)
        grant = self._projects.one_time_grant_for(context, token, GrantKind.EXPORT)
        return PathGuard.resolve(path.parent, path.name, grant)

    def _select_chapters(
        self, root: Path, chapter_ids: list[str]
    ) -> list[ChapterRecord]:
        if len(chapter_ids) != len(set(chapter_ids)):
            raise BusinessRuleError("Export chapter IDs must be unique")
        requested = set(chapter_ids)
        chapters = [
            chapter for chapter in self._chapters.list(root)
            if chapter.metadata.id in requested
        ]
        if len(chapters) != len(requested):
            raise NotFoundError("One or more export chapters were not found")
        return chapters

    def _write_target(
        self,
        target: Path,
        content: str,
        grant: WriteGrant,
        confirmation: str | None,
    ) -> str:
        PathGuard.resolve(target.parent, target.name, grant)
        if target.exists() and not target.is_file():
            raise ConflictError("Export target is not a regular file")
        before_state = FileState.PRESENT if target.is_file() else FileState.ABSENT
        if before_state == FileState.PRESENT and confirmation != OVERWRITE_CONFIRMATION:
            raise ConflictError("Export overwrite requires explicit confirmation")
        before_hash = file_hash(target) if before_state == FileState.PRESENT else None
        return AtomicFileWriter().write_text(target, content, before_state, before_hash)

    def _cached_result(
        self, project_id: UUID, key: str, fingerprint: str
    ) -> ExportResult | BackupResult | RestoreResult | None:
        if not key:
            return None
        with self._lock:
            return self._idempotency.get((project_id, key), fingerprint)

    def _remember_result(
        self,
        project_id: UUID,
        key: str,
        fingerprint: str,
        result: ExportResult | BackupResult | RestoreResult,
    ) -> None:
        if key:
            with self._lock:
                self._idempotency.remember((project_id, key), fingerprint, result)


EXPORT_EXTENSIONS = {"markdown": ".md", "txt": ".txt"}
CHAPTER_NUMBER_PATTERN = re.compile(
    r"^第[0-9０-９零〇一二三四五六七八九十百千万两]+[章节回卷]"
)
TOC_SEPARATOR = "----------------------------------------"


def _export_destination(value: str, export_format: str = "markdown") -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise BusinessRuleError("Export destination must be an absolute path")
    expected = EXPORT_EXTENSIONS.get(export_format)
    if expected is None:
        raise BusinessRuleError("Unsupported export format")
    if path.suffix.lower() != expected:
        raise BusinessRuleError(
            f"{export_format} export destination must use the {expected} suffix"
        )
    return path


def _render_markdown(chapters: list[ChapterRecord]) -> str:
    blocks = []
    current_volume = None
    for chapter in chapters:
        if chapter.metadata.volume != current_volume:
            current_volume = chapter.metadata.volume
            blocks.append(f"# {current_volume}")
        blocks.extend((f"## {chapter.metadata.title}", chapter.body))
    return normalize_text("\n\n".join(blocks) + "\n")


def _render_txt(chapters: list[ChapterRecord], book_name: str) -> str:
    """Render a whole-book UTF-8 plain-text manuscript with a TOC.

    Layout: book title, compact volume/chapter TOC, a rule, then each volume
    heading followed by chapter headings and bodies in chapter-list order.
    Chapter numbering follows the sidebar order unless the title already
    carries a 第N章 prefix.
    """

    toc_lines: list[str] = []
    body_blocks: list[str] = []
    current_volume = None
    for chapter in chapters:
        heading = _chapter_heading(chapter)
        if chapter.metadata.volume != current_volume:
            current_volume = chapter.metadata.volume
            toc_lines.append(current_volume)
            body_blocks.append(current_volume)
        toc_lines.append(f"  {heading}")
        body_blocks.append(heading)
        if chapter.body:
            body_blocks.append(chapter.body)
    header = [f"《{book_name}》", "目录", "\n".join(toc_lines), TOC_SEPARATOR]
    return normalize_text("\n\n".join([*header, *body_blocks]) + "\n")


def _chapter_heading(chapter: ChapterRecord) -> str:
    title = chapter.metadata.title
    if CHAPTER_NUMBER_PATTERN.match(title):
        return title
    return f"第{chapter.metadata.order}章 {title}"


def _export_fingerprint(
    chapter_ids: list[str],
    destination: str,
    grant: str,
    export_format: str,
    confirmation: str | None,
) -> str:
    return _request_fingerprint(
        {
            "operation": "export",
            "chapterIds": chapter_ids,
            "destination": destination,
            "oneTimeGrant": grant,
            "format": export_format,
            "overwriteConfirmation": confirmation,
        }
    )


def _request_fingerprint(value: dict) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
