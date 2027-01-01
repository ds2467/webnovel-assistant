"""B3: per-chapter incremental sync, three-way merge and preserved conflict copies.

Two devices sharing a cloud-drive folder exchange one small JSON file per
chapter (``<sync>/拾墨云同步/<project>/chapters/<chapterId>.json``). Each
device keeps its last agreed base under ``.sync/`` (never backed up or synced),
so the next sync can classify a chapter as local-only change (push),
remote-only change (pull), both changed (three-way merge), or a clash
(overlap -> both versions are preserved as conflict copies; neither side is
overwritten). Deletions are not propagated: a missing remote file is never a
reason to delete local text.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import socket
import threading
from typing import TYPE_CHECKING
from uuid import uuid4

from app.contracts.chapter import ChapterMetadata, ChapterRecord
from app.contracts.sync import (
    SYNC_CONFLICT_CONFIRMATION,
    SyncChapterEnvelope,
    SyncChapterResult,
    SyncChapterState,
    SyncConflict,
    SyncConflictResolveRequest,
    SyncConflictResolveResult,
    SyncDocument,
    SyncRunRequest,
    SyncRunResult,
    SyncRunSummary,
    SyncStatus,
)
from app.domain.provenance import unknown_spans
from app.domain.sync_merge import DERIVED_FIELDS, merge_chapters
from app.domain.text import (
    body_hash,
    count_words,
    normalize_text,
    normalized_file_hash,
    serialize_markdown,
    split_frontmatter,
)
from app.models import (
    BusinessRuleError,
    ChapterProvenance,
    ConflictError,
    FileState,
    NotFoundError,
    ProjectContext,
)
from app.storage.atomic import AtomicFileWriter
from app.storage.file_operations import delete_operation
from app.storage.journal import JournalStore
from app.storage.locks import LockManager
from app.storage.paths import PathGuard
from app.storage.repositories import (
    ChapterRepository,
    ProvenanceRepository,
    chapter_relative_path,
)
from app.storage.sync import (
    SyncStateRepository,
    chapters_dir,
    list_remote_chapter_ids,
    project_sync_root,
    read_envelope,
    write_envelope,
)
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.projects import ProjectService

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.use_cases.chapters import ChapterService


logger = logging.getLogger("writing_workbench")

SYNC_NOTE = (
    "按章增量只交换 05-正文 章节：本地修改上传、云端更新拉取、双方改动自动三方合并；"
    "无法合并时保留两侧冲突副本，不会覆盖任一侧。删除不会自动同步。"
)
MAX_RESOLVED_CONFLICTS = 30


class ChapterSyncService:
    def __init__(
        self, projects: ProjectService, chapters: "ChapterService | None" = None
    ):
        self._projects = projects
        self._chapters_service = chapters
        self._records = ChapterRepository()
        self._provenance = ProvenanceRepository()
        self._state = SyncStateRepository()
        self._lock = threading.RLock()
        self._executor = IdempotentExecutor()

    # ---- read-only status -------------------------------------------------- #

    def status(self, context: ProjectContext) -> SyncStatus:
        settings = self._projects.config_for(context.project_id).cloud_sync
        state = self._state.load(context.root)
        local_chapters = self._records.count(context.root)
        directory = settings.directory
        if not directory:
            return SyncStatus(
                configured=False,
                device_id=state.device_id,
                device_name=state.device_name,
                last_sync_at=state.last_sync_at,
                last_result=state.last_result,
                local_chapters=local_chapters,
                remote_chapters=0,
                open_conflicts=self._open_conflicts(state),
            )
        root = project_sync_root(directory, context.project_id)
        remote_ids = list_remote_chapter_ids(chapters_dir(root))
        return SyncStatus(
            configured=True,
            directory=directory,
            device_id=state.device_id,
            device_name=state.device_name,
            last_sync_at=state.last_sync_at,
            last_result=state.last_result,
            local_chapters=local_chapters,
            remote_chapters=len(remote_ids),
            open_conflicts=self._open_conflicts(state),
        )

    # ---- incremental sync run --------------------------------------------- #

    def run(
        self, context: ProjectContext, payload: SyncRunRequest, key: str
    ) -> SyncRunResult:
        fingerprint = request_fingerprint(
            "sync-run",
            payload.model_dump(mode="json"),
        )

        def apply() -> SyncRunResult:
            return self._run(context, payload)

        return self._executor.execute(
            context.project_id, "sync-run", key, fingerprint, apply
        )

    def _run(self, context: ProjectContext, payload: SyncRunRequest) -> SyncRunResult:
        with self._lock:
            settings = self._projects.config_for(context.project_id).cloud_sync
            directory = settings.directory
            if not directory:
                raise BusinessRuleError("尚未配置云同步文件夹")
            project_root = project_sync_root(directory, context.project_id)
            remote_root = chapters_dir(project_root)
            state = self._state.load(context.root).model_copy(deep=True)
            now = datetime.now(timezone.utc)
            if payload.dry_run:
                # A preview must not mint an identity that never gets persisted;
                # report the stored device (empty when this machine never synced).
                requested_name = (payload.device_name or "").strip()
                if requested_name:
                    state.device_name = requested_name[:120]
            else:
                self._ensure_device(state, payload.device_name)
            if not payload.dry_run:
                try:
                    remote_root.mkdir(parents=True, exist_ok=True)
                except OSError as exc:
                    raise BusinessRuleError("云同步文件夹不可写，请检查目录是否存在") from exc

            local_records = self._records.list(context.root)
            local_by_id = {record.metadata.id: record for record in local_records}
            ordered_ids = [record.metadata.id for record in local_records]
            remote_ids = set(list_remote_chapter_ids(remote_root))
            extras = sorted(
                (chapter_id for chapter_id in remote_ids if chapter_id not in local_by_id),
                key=lambda chapter_id: int(chapter_id[2:]),
            )
            ordered_ids.extend(extras)
            open_by_chapter = {
                conflict.chapter_id: conflict
                for conflict in state.conflicts
                if conflict.status == "open"
            }

            results: list[SyncChapterResult] = []
            for chapter_id in ordered_ids:
                local = local_by_id.get(chapter_id)
                title = local.metadata.title if local is not None else ""
                try:
                    result = self._sync_one(
                        context,
                        chapter_id,
                        local,
                        remote_root,
                        state,
                        open_by_chapter.get(chapter_id),
                        now,
                        payload.dry_run,
                    )
                except ConflictError as exc:
                    logger.warning(
                        "sync chapter skipped chapter_id=%s error=%s",
                        chapter_id, type(exc).__name__,
                    )
                    result = SyncChapterResult(
                        chapter_id=chapter_id, title=title, action="skipped",
                        detail="跳过：同步过程中章节或文件发生变化，请重试本次同步",
                    )
                except OSError as exc:
                    logger.warning(
                        "sync chapter skipped chapter_id=%s error=%s",
                        chapter_id, type(exc).__name__,
                    )
                    result = SyncChapterResult(
                        chapter_id=chapter_id, title=title, action="skipped",
                        detail="跳过：同步文件夹读写失败，请检查磁盘与权限",
                    )
                except ValueError as exc:
                    logger.warning(
                        "sync chapter skipped chapter_id=%s error=%s",
                        chapter_id, type(exc).__name__,
                    )
                    result = SyncChapterResult(
                        chapter_id=chapter_id, title=title, action="skipped",
                        detail="跳过：章节或云端同步文件数据无效",
                    )
                if result is not None:
                    results.append(result)

            summary = _summarize(results)
            if not payload.dry_run:
                self._prune_conflicts(context, state)
                state.last_sync_at = now
                state.last_result = summary
                state.updated_at = now
                self._state.save(context.root, state)
            return SyncRunResult(
                project_id=context.project_id,
                synced_at=now,
                dry_run=payload.dry_run,
                device_id=state.device_id,
                device_name=state.device_name,
                summary=summary,
                chapters=results,
                open_conflicts=self._open_conflicts(state),
                note="预演模式：未写入任何本地或云端文件。" if payload.dry_run else SYNC_NOTE,
            )

    def _sync_one(
        self,
        context: ProjectContext,
        chapter_id: str,
        local: ChapterRecord | None,
        remote_root,
        state: SyncDocument,
        open_conflict: SyncConflict | None,
        now: datetime,
        dry_run: bool,
    ) -> SyncChapterResult | None:
        title = local.metadata.title if local is not None else ""
        base_state = state.chapters.get(chapter_id)
        base_markdown = None
        if base_state is not None and base_state.base_hash:
            candidate = self._state.read_base(context.root, chapter_id)
            if (
                candidate is not None
                and _sync_hash(candidate) == base_state.base_hash
            ):
                base_markdown = candidate

        remote = None
        remote_error = ""
        try:
            remote = read_envelope(remote_root, context.project_id, chapter_id)
        except ValueError as exc:
            remote_error = str(exc)
        if remote is not None and not title:
            title = remote.metadata.title
        if open_conflict is not None:
            return SyncChapterResult(
                chapter_id=chapter_id, title=title, action="skipped",
                detail="存在未解决的同步冲突，请先处理冲突",
            )
        if remote_error:
            return SyncChapterResult(
                chapter_id=chapter_id, title=title, action="skipped",
                detail=f"跳过：云端同步文件无效（{remote_error}），未覆盖任何一侧",
            )

        # Remote-only chapter: create it locally (never touches existing files).
        if local is None:
            if remote is None:
                return None
            if dry_run:
                return SyncChapterResult(
                    chapter_id=chapter_id, title=title, action="pulled",
                    detail="预演：将从云端新增章节",
                    revision=remote.envelope.revision,
                )
            applied = self._apply_markdown(context, None, remote.markdown)
            self._remember_base(
                context, state, chapter_id, remote.markdown,
                _sync_hash(remote.markdown), remote.envelope.revision, now, dry_run,
            )
            return SyncChapterResult(
                chapter_id=chapter_id, title=applied.metadata.title, action="pulled",
                detail=f"从云端新增章节（{remote.envelope.writer_device_name or '另一设备'}）",
                revision=remote.envelope.revision,
            )

        local_markdown = _canonical_markdown(local)
        local_hash = _sync_hash(local_markdown)
        remote_hash = _sync_hash(remote.markdown) if remote is not None else ""
        base_hash = (
            base_state.base_hash
            if base_markdown is not None and base_state is not None
            else ""
        )
        previous_revision = (
            remote.envelope.revision
            if remote is not None
            else (base_state.remote_revision if base_state is not None else 0)
        )

        # Local chapter without a remote file: upload (also heals a lost remote file).
        if remote is None:
            next_revision = max(1, previous_revision + 1) if base_state else 1
            detail = (
                "首次上传章节"
                if not base_markdown
                else "云端缺失该章文件，已按本地补传"
                if local_hash == base_hash
                else "本地上次同步后有修改，已上传"
            )
            if dry_run:
                return SyncChapterResult(
                    chapter_id=chapter_id, title=title, action="pushed",
                    detail=f"预演：{detail}", revision=next_revision,
                )
            self._write_remote(
                context, remote_root, local, local_markdown,
                next_revision, state, now,
            )
            self._remember_base(
                context, state, chapter_id, local_markdown, local_hash,
                next_revision, now, dry_run,
            )
            return SyncChapterResult(
                chapter_id=chapter_id, title=title, action="pushed",
                detail=detail, revision=next_revision,
            )

        # Both sides hold the same canonical content.
        if local_hash == remote_hash:
            self._remember_base(
                context, state, chapter_id, local_markdown, local_hash,
                remote.envelope.revision, now, dry_run,
            )
            return SyncChapterResult(
                chapter_id=chapter_id, title=title, action="in_sync",
                detail="双方版本一致", revision=remote.envelope.revision,
            )

        # Remote unchanged since the last sync, local changed -> push.
        if base_markdown is not None and remote_hash == base_hash:
            next_revision = remote.envelope.revision + 1
            if dry_run:
                return SyncChapterResult(
                    chapter_id=chapter_id, title=title, action="pushed",
                    detail="预演：本地有修改，将上传", revision=next_revision,
                )
            self._write_remote(
                context, remote_root, local, local_markdown,
                next_revision, state, now,
            )
            self._remember_base(
                context, state, chapter_id, local_markdown, local_hash,
                next_revision, now, dry_run,
            )
            return SyncChapterResult(
                chapter_id=chapter_id, title=title, action="pushed",
                detail="本地有修改，已上传", revision=next_revision,
            )

        # Local unchanged since the last sync, remote changed -> pull.
        if base_markdown is not None and local_hash == base_hash:
            if dry_run:
                return SyncChapterResult(
                    chapter_id=chapter_id, title=title, action="pulled",
                    detail="预演：云端有更新，将拉取",
                    revision=remote.envelope.revision,
                )
            applied = self._apply_markdown(context, local, remote.markdown)
            self._remember_base(
                context, state, chapter_id, remote.markdown,
                remote_hash, remote.envelope.revision, now, dry_run,
            )
            writer = remote.envelope.writer_device_name or "另一设备"
            return SyncChapterResult(
                chapter_id=chapter_id, title=applied.metadata.title, action="pulled",
                detail=f"云端有更新（{writer}），已拉取",
                revision=remote.envelope.revision,
            )

        # Both sides changed (or no trustworthy base): try a clean three-way merge.
        if base_markdown is not None:
            outcome = merge_chapters(
                base_markdown, local_markdown, remote.markdown, chapter_id=chapter_id
            )
            if outcome.markdown is not None:
                next_revision = remote.envelope.revision + 1
                if dry_run:
                    return SyncChapterResult(
                        chapter_id=chapter_id, title=title, action="merged",
                        detail=f"预演：将自动合并（{outcome.detail}）",
                        revision=next_revision,
                    )
                applied = self._apply_markdown(context, local, outcome.markdown)
                merged_hash = _sync_hash(outcome.markdown)
                self._write_remote_markdown(
                    context, remote_root, applied.metadata, outcome.markdown,
                    next_revision, state, now,
                )
                self._remember_base(
                    context, state, chapter_id, outcome.markdown, merged_hash,
                    next_revision, now, dry_run,
                )
                return SyncChapterResult(
                    chapter_id=chapter_id, title=applied.metadata.title, action="merged",
                    detail=outcome.detail, revision=next_revision,
                )
            reason = outcome.detail
        else:
            reason = "缺少共同基准，无法自动合并"

        if dry_run:
            return SyncChapterResult(
                chapter_id=chapter_id, title=title, action="conflict",
                detail=f"预演：{reason}；将保留两侧冲突副本等待确认",
                revision=remote.envelope.revision,
            )
        return self._record_conflict(
            context, state, local, local_markdown, local_hash, remote,
            base_hash, now, reason,
        )

    # ---- conflict resolution ---------------------------------------------- #

    def resolve(
        self,
        context: ProjectContext,
        conflict_id: str,
        payload: SyncConflictResolveRequest,
        key: str,
    ) -> SyncConflictResolveResult:
        if payload.confirmation != SYNC_CONFLICT_CONFIRMATION:
            raise BusinessRuleError("解决同步冲突需要显式确认「确认解决同步冲突」")
        fingerprint = request_fingerprint(
            "sync-conflict-resolve",
            {"conflictId": conflict_id, "resolution": payload.resolution},
        )

        def apply() -> SyncConflictResolveResult:
            return self._resolve(context, conflict_id, payload)

        return self._executor.execute(
            context.project_id, "sync-conflict-resolve", key, fingerprint, apply
        )

    def _resolve(
        self,
        context: ProjectContext,
        conflict_id: str,
        payload: SyncConflictResolveRequest,
    ) -> SyncConflictResolveResult:
        with self._lock:
            settings = self._projects.config_for(context.project_id).cloud_sync
            directory = settings.directory
            if not directory:
                raise BusinessRuleError("尚未配置云同步文件夹")
            state = self._state.load(context.root).model_copy(deep=True)
            index = next(
                (
                    position
                    for position, conflict in enumerate(state.conflicts)
                    if conflict.conflict_id == conflict_id
                ),
                None,
            )
            if index is None:
                raise NotFoundError("同步冲突不存在")
            conflict = state.conflicts[index]
            if conflict.status != "open":
                raise BusinessRuleError("该同步冲突已处理")
            remote_root = chapters_dir(
                project_sync_root(directory, context.project_id)
            )
            now = datetime.now(timezone.utc)
            try:
                existing = self._records.get(context.root, conflict.chapter_id)
            except NotFoundError:
                existing = None

            if payload.resolution == "keep_local":
                if existing is None:
                    raise BusinessRuleError("本地已没有该章节，无法以本地为准")
                local_markdown = _canonical_markdown(existing)
                local_hash = _sync_hash(local_markdown)
                try:
                    remote = read_envelope(
                        remote_root, context.project_id, conflict.chapter_id
                    )
                except ValueError:
                    remote = None
                base_revision = remote.envelope.revision if remote is not None else 0
                revision = base_revision + 1
                self._write_remote(
                    context, remote_root, existing, local_markdown,
                    revision, state, now,
                )
                self._remember_base(
                    context, state, conflict.chapter_id, local_markdown,
                    local_hash, revision, now, False,
                )
                note = "以本地版本为准，已覆盖云端章节文件；两侧旧版本仍保留在冲突副本中。"
                resolved = conflict.model_copy(update={
                    "status": "resolved_local",
                    "resolved_at": now,
                    "resolution_note": note,
                    "remote_revision": revision,
                })
                self._finish_resolution(context, state, index, resolved, now)
                fresh = self._records.get(context.root, conflict.chapter_id)
                return SyncConflictResolveResult(
                    conflict=resolved, chapter=fresh, remote_revision=revision, note=note,
                )

            try:
                remote = read_envelope(
                    remote_root, context.project_id, conflict.chapter_id
                )
            except ValueError as exc:
                raise BusinessRuleError(f"云端章节文件无效，无法以云端为准：{exc}") from exc
            if remote is None:
                raise BusinessRuleError("云端章节文件不存在，无法以云端为准")
            self._apply_markdown(context, existing, remote.markdown)
            self._remember_base(
                context, state, conflict.chapter_id, remote.markdown,
                _sync_hash(remote.markdown), remote.envelope.revision, now, False,
            )
            note = "以云端版本为准，已覆盖本地章节；本地旧版本仍保留在冲突副本中。"
            resolved = conflict.model_copy(update={
                "status": "resolved_remote",
                "resolved_at": now,
                "resolution_note": note,
                "remote_revision": remote.envelope.revision,
            })
            self._finish_resolution(context, state, index, resolved, now)
            fresh = self._records.get(context.root, conflict.chapter_id)
            return SyncConflictResolveResult(
                conflict=resolved, chapter=fresh,
                remote_revision=remote.envelope.revision, note=note,
            )

    def _finish_resolution(
        self, context: ProjectContext, state: SyncDocument, index: int,
        resolved: SyncConflict, now: datetime,
    ) -> None:
        # Append the freshly resolved conflict at the tail so pruning drops the
        # oldest resolutions first. Writing it back in place kept it at the head
        # of the resolved block, where a full history pruned (and deleted the
        # archive copies of) the conflict the user had just resolved.
        remaining = [conflict for position, conflict in enumerate(state.conflicts) if position != index]
        state.conflicts = [*remaining, resolved]
        self._prune_conflicts(context, state)
        state.updated_at = now
        self._state.save(context.root, state)

    # ---- filesystem helpers ------------------------------------------------ #

    def _ensure_device(self, state: SyncDocument, requested_name: str) -> None:
        if not state.device_id:
            state.device_id = f"device-{uuid4().hex}"
        name = (requested_name or "").strip()
        if name:
            state.device_name = name[:120]
        elif not state.device_name:
            state.device_name = _default_device_name()

    def _remember_base(
        self,
        context: ProjectContext,
        state: SyncDocument,
        chapter_id: str,
        markdown: str,
        base_hash: str,
        remote_revision: int,
        now: datetime,
        dry_run: bool,
    ) -> None:
        if dry_run:
            return
        previous = state.chapters.get(chapter_id)
        if previous is None or previous.base_hash != base_hash:
            self._state.write_base(context.root, chapter_id, markdown)
        state.chapters[chapter_id] = SyncChapterState(
            chapter_id=chapter_id,
            base_hash=base_hash,
            synced_at=now,
            remote_revision=remote_revision,
        )

    def _write_remote(
        self,
        context: ProjectContext,
        remote_root,
        record: ChapterRecord,
        markdown: str,
        revision: int,
        state: SyncDocument,
        now: datetime,
    ) -> None:
        envelope = SyncChapterEnvelope(
            format=1,
            project_id=context.project_id,
            chapter_id=record.metadata.id,
            title=record.metadata.title,
            volume=record.metadata.volume,
            order=record.metadata.order,
            revision=revision,
            file_hash=normalized_file_hash(markdown),
            content_hash=_body_hash(markdown),
            markdown=markdown,
            written_at=now,
            writer_device_id=state.device_id,
            writer_device_name=state.device_name,
        )
        write_envelope(remote_root, envelope)

    def _write_remote_markdown(
        self,
        context: ProjectContext,
        remote_root,
        metadata: ChapterMetadata,
        markdown: str,
        revision: int,
        state: SyncDocument,
        now: datetime,
    ) -> None:
        envelope = SyncChapterEnvelope(
            format=1,
            project_id=context.project_id,
            chapter_id=metadata.id,
            title=metadata.title,
            volume=metadata.volume,
            order=metadata.order,
            revision=revision,
            file_hash=normalized_file_hash(markdown),
            content_hash=_body_hash(markdown),
            markdown=markdown,
            written_at=now,
            writer_device_id=state.device_id,
            writer_device_name=state.device_name,
        )
        write_envelope(remote_root, envelope)

    def _apply_markdown(
        self, context: ProjectContext, existing: ChapterRecord | None, markdown: str
    ) -> ChapterRecord:
        """Write a validated chapter Markdown into the local project via one journal tx."""

        document = split_frontmatter(markdown)
        metadata = ChapterMetadata.model_validate(document.metadata)
        body = normalize_text(document.body)
        metadata = metadata.model_copy(update={
            "word_count": count_words(body),
            "content_hash": body_hash(body),
            "last_applied_seq": (
                existing.metadata.last_applied_seq if existing is not None else 0
            ),
        })
        chapter_id = metadata.id
        if (
            existing is not None
            and existing.metadata.volume == metadata.volume
            and existing.metadata.order == metadata.order
        ):
            target_rel = existing.relative_path
        else:
            target_rel, metadata = self._target_path(
                context, metadata, existing.relative_path if existing else None
            )
        record = ChapterRecord(
            metadata=metadata,
            body=body,
            relative_path=target_rel,
            file_hash=existing.file_hash if existing is not None else "",
        )
        operations = []
        if existing is None:
            operations.append(
                self._records.operation_for(context.root, record, expected_before_hash=None)
            )
        elif target_rel == existing.relative_path:
            operations.append(
                self._records.operation_for(
                    context.root, record, expected_before_hash=existing.file_hash
                )
            )
        else:
            operations.append(
                self._records.operation_for(context.root, record, expected_before_hash=None)
            )
            operations.append(
                delete_operation(
                    context.root, existing.relative_path, existing.file_hash
                )
            )
        provenance = ChapterProvenance(
            chapter_id=chapter_id,
            spans=unknown_spans(body),
            last_applied_seq=metadata.last_applied_seq,
            updated_at=datetime.now(timezone.utc),
        )
        operations.append(self._provenance.operation_for(context.root, provenance))
        transaction = JournalStore(
            context.root, f"sync-{context.page_session_id}"
        ).execute(operations)
        new_hash = transaction.after_hashes.get(target_rel) or ""
        ChapterRepository.remember(context.root, chapter_id, target_rel)
        if self._chapters_service is not None:
            self._chapters_service.invalidate_buffer(context, chapter_id)
        return record.model_copy(update={"file_hash": new_hash})

    def _target_path(
        self, context: ProjectContext, metadata: ChapterMetadata, exclude_rel: str | None
    ) -> tuple[str, ChapterMetadata]:
        volume = metadata.volume
        if volume in (".", "..") or any(
            character in volume for character in '\\/:*?"<>|'
        ):
            raise ValueError("卷名包含非法路径字符")
        order = metadata.order
        while True:
            relative = chapter_relative_path(volume, order)
            path = PathGuard.resolve_relative(context.root, relative)
            if not path.exists() or relative == exclude_rel:
                break
            order += 1
        if order != metadata.order:
            metadata = metadata.model_copy(update={"order": order})
        return relative, metadata

    def _record_conflict(
        self,
        context: ProjectContext,
        state: SyncDocument,
        local: ChapterRecord,
        local_markdown: str,
        local_hash: str,
        remote,
        base_hash: str,
        now: datetime,
        reason: str,
    ) -> SyncChapterResult:
        hex_id = uuid4().hex
        conflict_id = f"sync-{hex_id}"
        local_name = f"{hex_id}-sync-local.md"
        remote_name = f"{hex_id}-sync-remote.md"
        conflict_root = context.root / ".recovery" / "conflicts"
        local_path = conflict_root / local_name
        remote_path = conflict_root / remote_name
        with LockManager(context.root).transaction([local_path, remote_path]):
            writer = AtomicFileWriter()
            writer.write_text(local_path, local_markdown, FileState.ABSENT, None)
            writer.write_text(remote_path, remote.markdown, FileState.ABSENT, None)
        conflict = SyncConflict(
            conflict_id=conflict_id,
            chapter_id=local.metadata.id,
            chapter_title=local.metadata.title,
            base_hash=base_hash,
            local_hash=local_hash,
            remote_hash=remote.envelope.file_hash,
            local_copy=local_path.relative_to(context.root).as_posix(),
            remote_copy=remote_path.relative_to(context.root).as_posix(),
            remote_device_name=remote.envelope.writer_device_name,
            remote_revision=remote.envelope.revision,
            detected_at=now,
            status="open",
        )
        state.conflicts.append(conflict)
        return SyncChapterResult(
            chapter_id=local.metadata.id,
            title=local.metadata.title,
            action="conflict",
            detail=f"{reason}；已保留本地与云端两侧冲突副本，等待确认",
            conflict_id=conflict_id,
            revision=remote.envelope.revision,
        )

    def _open_conflicts(self, state: SyncDocument) -> list[SyncConflict]:
        return [
            conflict for conflict in state.conflicts if conflict.status == "open"
        ]

    def _prune_conflicts(self, context: ProjectContext, state: SyncDocument) -> None:
        open_items = [c for c in state.conflicts if c.status == "open"]
        resolved = [c for c in state.conflicts if c.status != "open"]
        dropped = resolved[: max(0, len(resolved) - MAX_RESOLVED_CONFLICTS)]
        state.conflicts = open_items + resolved[len(dropped):]
        for conflict in dropped:
            self._remove_conflict_copies(context, conflict)

    def _remove_conflict_copies(
        self, context: ProjectContext, conflict: SyncConflict
    ) -> None:
        """Delete archived copies of a conflict that is no longer tracked.

        Pruning only the state used to leave orphaned copies on disk forever:
        unreachable from the UI yet still consuming space on every new conflict.
        """

        for relative in (conflict.local_copy, conflict.remote_copy):
            if not relative:
                continue
            try:
                path = PathGuard.resolve_relative(context.root, relative)
                path.unlink(missing_ok=True)
            except (ConflictError, NotFoundError):
                continue
            except OSError as exc:
                logger.warning(
                    "conflict copy cleanup failed error=%s", type(exc).__name__
                )


def _canonical_markdown(record: ChapterRecord) -> str:
    return serialize_markdown(
        record.metadata.model_dump(mode="json", by_alias=True), record.body
    )


def _body_hash(markdown: str) -> str:
    return body_hash(split_frontmatter(markdown).body)


def _sync_hash(markdown: str) -> str:
    """Hash chapter meaning, ignoring per-device derived frontmatter fields.

    ``word_count``, ``content_hash``, ``updated_at`` and ``last_applied_seq`` are
    recomputed locally on every write, so including them would make an untouched
    chapter look modified on the other device after every pull. Remote envelope
    ``file_hash`` keeps the full-file hash; sync comparisons and base bookmarks
    use this semantic hash instead.
    """

    document = split_frontmatter(markdown)
    try:
        metadata = ChapterMetadata.model_validate(document.metadata)
    except ValueError:
        return normalized_file_hash(markdown)
    semantic = metadata.model_dump(mode="json", exclude=DERIVED_FIELDS)
    payload = json.dumps(semantic, ensure_ascii=False, sort_keys=True)
    return body_hash(f"{payload}\n\n{document.body}")


def _default_device_name() -> str:
    try:
        name = socket.gethostname().strip()
    except OSError:
        name = ""
    return (name or "本机")[:120]


def _summarize(results: list[SyncChapterResult]) -> SyncRunSummary:
    summary = SyncRunSummary()
    for item in results:
        if item.action == "pushed":
            summary.pushed += 1
        elif item.action == "pulled":
            summary.pulled += 1
        elif item.action == "merged":
            summary.merged += 1
        elif item.action == "in_sync":
            summary.in_sync += 1
        elif item.action == "conflict":
            summary.conflicts += 1
        else:
            summary.skipped += 1
    return summary
