"""P3-26: local-first collaborative review annotations and shareable review packages.

Notes live inside the project under ``06-审稿/review-notes.json`` so they are
included in normal backups/exports and survive restarts. No network service is
required: reviewers exchange a JSON review package (or paste its notes) which
is merged into the project with content-based de-duplication.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import threading
from uuid import uuid4

from app.models import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    ProjectContext,
    ReviewImportResult,
    ReviewNote,
    ReviewNoteCreateRequest,
    ReviewNoteDocument,
    ReviewNoteUpdateRequest,
    ReviewPackage,
    ReviewNotesImportRequest,
)
from app.storage.atomic import AtomicFileWriter, atomic_write_text
from app.storage.locks import LockManager
from app.storage.paths import PathGuard
from app.storage.repositories import ChapterRepository

REVIEW_NOTES_RELATIVE = "06-审稿/review-notes.json"


class ReviewNoteService:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._chapters = ChapterRepository()

    def _path(self, context: ProjectContext):
        return PathGuard.resolve(context.root, REVIEW_NOTES_RELATIVE, context.grant)

    def get(self, context: ProjectContext) -> ReviewNoteDocument:
        return self._read(context)

    def _read(self, context: ProjectContext) -> ReviewNoteDocument:
        path = PathGuard.resolve_relative(context.root, REVIEW_NOTES_RELATIVE)
        if not path.exists():
            return ReviewNoteDocument()
        try:
            return ReviewNoteDocument.model_validate_json(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("审稿批注文件损坏，请备份后修复再试") from exc

    def _write(self, context: ProjectContext, document: ReviewNoteDocument) -> None:
        path = self._path(context)
        payload = json.dumps(
            document.model_dump(mode="json", by_alias=True),
            ensure_ascii=False, indent=2,
        ) + "\n"
        atomic_write_text(path, payload, "审稿批注保存失败")

    def _chapter_ids(self, context: ProjectContext) -> set[str]:
        return {item.metadata.id for item in self._chapters.list(context.root)}

    def add(self, context: ProjectContext, payload: ReviewNoteCreateRequest) -> ReviewNoteDocument:
        if payload.chapter_id not in self._chapter_ids(context):
            raise NotFoundError("审稿批注对应的章节不存在")
        body = payload.body.strip()
        if not body:
            raise BusinessRuleError("批注内容不能为空")
        now = datetime.now(timezone.utc)
        note = ReviewNote(
            id=f"rn-{uuid4().hex[:12]}",
            chapter_id=payload.chapter_id,
            author=payload.author.strip(),
            quote=payload.quote.strip(),
            body=body,
            status="open",
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            with LockManager(context.root).transaction([self._path(context)]):
                document = self._read(context)
                next_doc = ReviewNoteDocument(
                    notes=[*document.notes, note], updated_at=now,
                )
                self._write(context, next_doc)
                return next_doc

    def update(
        self, context: ProjectContext, note_id: str, payload: ReviewNoteUpdateRequest
    ) -> ReviewNoteDocument:
        with self._lock:
            with LockManager(context.root).transaction([self._path(context)]):
                document = self._read(context)
                found = False
                now = datetime.now(timezone.utc)
                notes: list[ReviewNote] = []
                for note in document.notes:
                    if note.id != note_id:
                        notes.append(note)
                        continue
                    found = True
                    updates: dict = {"updated_at": now}
                    if payload.author is not None:
                        updates["author"] = payload.author.strip()
                    if payload.quote is not None:
                        updates["quote"] = payload.quote.strip()
                    if payload.body is not None:
                        cleaned = payload.body.strip()
                        if not cleaned:
                            raise BusinessRuleError("批注内容不能为空")
                        updates["body"] = cleaned
                    if payload.status is not None:
                        updates["status"] = payload.status
                    notes.append(note.model_copy(update=updates))
                if not found:
                    raise NotFoundError("审稿批注不存在")
                next_doc = ReviewNoteDocument(notes=notes, updated_at=now)
                self._write(context, next_doc)
                return next_doc

    def delete(self, context: ProjectContext, note_id: str) -> ReviewNoteDocument:
        with self._lock:
            with LockManager(context.root).transaction([self._path(context)]):
                document = self._read(context)
                remaining = [note for note in document.notes if note.id != note_id]
                if len(remaining) == len(document.notes):
                    raise NotFoundError("审稿批注不存在")
                next_doc = ReviewNoteDocument(
                    notes=remaining, updated_at=datetime.now(timezone.utc),
                )
                self._write(context, next_doc)
                return next_doc

    def export_package(self, context: ProjectContext, project_name: str = "") -> ReviewPackage:
        document = self._read(context)
        return ReviewPackage(
            project_name=project_name,
            exported_at=datetime.now(timezone.utc),
            notes=list(document.notes),
        )

    def import_notes(
        self, context: ProjectContext, payload: ReviewNotesImportRequest
    ) -> ReviewImportResult:
        valid_chapters = self._chapter_ids(context)
        with self._lock:
            with LockManager(context.root).transaction([self._path(context)]):
                document = self._read(context)
                seen = {
                    (note.chapter_id, note.author.strip(), note.quote.strip(), note.body.strip())
                    for note in document.notes
                }
                now = datetime.now(timezone.utc)
                imported = 0
                skipped = 0
                notes = list(document.notes)
                for raw in payload.notes:
                    body = raw.body.strip()
                    if not body or raw.chapter_id not in valid_chapters:
                        skipped += 1
                        continue
                    key = (raw.chapter_id, raw.author.strip(), raw.quote.strip(), body)
                    if key in seen:
                        skipped += 1
                        continue
                    seen.add(key)
                    notes.append(ReviewNote(
                        id=f"rn-{uuid4().hex[:12]}",
                        chapter_id=raw.chapter_id,
                        author=raw.author.strip(),
                        quote=raw.quote.strip(),
                        body=body,
                        status="open",
                        created_at=now,
                        updated_at=now,
                    ))
                    imported += 1
                next_doc = ReviewNoteDocument(
                    notes=notes, updated_at=now if imported else document.updated_at,
                )
                if imported:
                    self._write(context, next_doc)
                return ReviewImportResult(
                    imported=imported, skipped=skipped, document=next_doc,
                )