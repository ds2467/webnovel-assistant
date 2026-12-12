"""Application workflows for the foreshadow ledger and resolution reminders."""

from __future__ import annotations

from uuid import uuid4

from app.domain.foreshadow import is_due, planted_paragraph
from app.models import (
    BusinessRuleError,
    ChapterRecord,
    ConflictError,
    ForeshadowCreateRequest,
    ForeshadowEntry,
    ForeshadowResolutionRequest,
    ForeshadowUpdateRequest,
    ForeshadowView,
    HealthIssue,
    NotFoundError,
    ProjectContext,
)
from app.storage.bible_repository import BibleRepository
from app.storage.foreshadows import ForeshadowRepository
from app.storage.journal import JournalStore
from app.storage.repositories import ChapterRepository
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.settings import DELETE_CONFIRMATION


RESOLVE_CONFIRMATION = "确认回收"


class ForeshadowService:
    """Own the only foreshadow write path and keep every excerpt reversible."""

    def __init__(self):
        self._foreshadows = ForeshadowRepository()
        self._chapters = ChapterRepository()
        self._bible = BibleRepository()
        self._executor = IdempotentExecutor()

    def list(
        self, context: ProjectContext, current_chapter_id: str | None = None
    ) -> list[ForeshadowView]:
        """Return paragraph anchors and due flags without changing the ledger."""

        entries = self._foreshadows.list(context.root)
        chapters = self._chapters.list(context.root)
        current = self._find_chapter(chapters, current_chapter_id) if current_chapter_id else None
        volumes = list(dict.fromkeys(record.metadata.volume for record in chapters))
        by_id = {record.metadata.id: record for record in chapters}
        return [self._view(entry, by_id, current, volumes) for entry in entries]

    def due_reminders(self, context: ProjectContext, chapter_id: str) -> list[ForeshadowView]:
        """Return only unresolved rows due at the selected saved chapter."""

        return [view for view in self.list(context, chapter_id) if view.due]

    def create(
        self, context: ProjectContext, payload: ForeshadowCreateRequest, key: str
    ) -> ForeshadowView:
        fingerprint = request_fingerprint("foreshadow-create", payload.model_dump(mode="json"))

        def apply() -> ForeshadowView:
            try:
                entry = ForeshadowEntry(id=f"f-{uuid4().hex[:12]}", **payload.model_dump())
            except ValueError as exc:
                raise BusinessRuleError("Foreshadow fields are invalid") from exc
            self._validate_entry(context, entry)
            entries = [*self._foreshadows.list(context.root), entry]
            self._commit(context, entries)
            return self.list(context)[-1]

        return self._executor.execute(context.project_id, "foreshadow-create", key, fingerprint, apply)

    def update(
        self,
        context: ProjectContext,
        foreshadow_id: str,
        payload: ForeshadowUpdateRequest,
        key: str,
    ) -> ForeshadowView:
        fingerprint = request_fingerprint(
            "foreshadow-update",
            {"foreshadowId": foreshadow_id, "payload": payload.model_dump(mode="json", exclude_unset=True)},
        )

        def apply() -> ForeshadowView:
            entries = self._foreshadows.list(context.root)
            current = self._find(entries, foreshadow_id)
            updates = payload.model_dump(exclude_unset=True)
            try:
                entry = ForeshadowEntry.model_validate({**current.model_dump(), **updates})
            except ValueError as exc:
                raise BusinessRuleError("Foreshadow fields are invalid") from exc
            self._validate_entry(context, entry)
            updated = [entry if item.id == foreshadow_id else item for item in entries]
            self._commit(context, updated)
            return next(view for view in self.list(context) if view.entry.id == foreshadow_id)

        return self._executor.execute(context.project_id, "foreshadow-update", key, fingerprint, apply)

    def resolve(
        self,
        context: ProjectContext,
        foreshadow_id: str,
        payload: ForeshadowResolutionRequest,
        key: str,
    ) -> ForeshadowView:
        """Resolve a row only after chapter validation and explicit confirmation."""

        fingerprint = request_fingerprint(
            "foreshadow-resolve",
            {"foreshadowId": foreshadow_id, "payload": payload.model_dump(mode="json")},
        )

        def apply() -> ForeshadowView:
            if payload.confirmation != RESOLVE_CONFIRMATION:
                raise BusinessRuleError("Resolving a foreshadow requires explicit confirmation")
            entries = self._foreshadows.list(context.root)
            current = self._find(entries, foreshadow_id)
            if current.status != "未回收":
                raise BusinessRuleError("Only an unresolved foreshadow can be resolved")
            self._chapters.get(context.root, payload.resolved_chapter_id)
            resolved = current.model_copy(update={
                "status": "已回收", "resolved_chapter_id": payload.resolved_chapter_id,
            })
            updated = [resolved if item.id == foreshadow_id else item for item in entries]
            self._commit(context, updated)
            return next(view for view in self.list(context) if view.entry.id == foreshadow_id)

        return self._executor.execute(context.project_id, "foreshadow-resolve", key, fingerprint, apply)

    def delete(
        self, context: ProjectContext, foreshadow_id: str, confirmation: str, key: str
    ) -> list[ForeshadowView]:
        fingerprint = request_fingerprint(
            "foreshadow-delete", {"foreshadowId": foreshadow_id, "confirmation": confirmation}
        )

        def apply() -> list[ForeshadowView]:
            if confirmation != DELETE_CONFIRMATION:
                raise BusinessRuleError("Deleting a foreshadow requires explicit confirmation")
            entries = self._foreshadows.list(context.root)
            self._find(entries, foreshadow_id)
            self._commit(context, [item for item in entries if item.id != foreshadow_id])
            return self.list(context)

        return self._executor.execute(context.project_id, "foreshadow-delete", key, fingerprint, apply)

    def health_issues(self, context: ProjectContext) -> list[HealthIssue]:
        """Turn broken chapter/entity references or excerpt anchors into error findings."""

        try:
            entries = self._foreshadows.list(context.root)
        except ConflictError:
            return [HealthIssue(
                severity="error", code="FORESHADOW_INVALID", message="伏笔台账格式损坏，无法解析"
            )]
        issues: list[HealthIssue] = []
        for entry in entries:
            try:
                self._validate_entry(context, entry)
            except (BusinessRuleError, ConflictError, NotFoundError) as exc:
                issues.append(HealthIssue(
                    severity="error", code="BROKEN_FORESHADOW_REF",
                    message=f"伏笔引用或埋点摘录无效: {entry.id}", entry_id=entry.id,
                ))
        return issues

    def _validate_entry(self, context: ProjectContext, entry: ForeshadowEntry) -> None:
        chapter = self._chapters.get(context.root, entry.planted_chapter_id)
        if planted_paragraph(chapter.body, entry.planted_excerpt) is None:
            raise BusinessRuleError("Planted excerpt must be found in one chapter paragraph")
        known_refs = {item.id for item in self._bible.get(context.root).entries}
        if len(entry.entity_refs) != len(set(entry.entity_refs)):
            raise BusinessRuleError("Foreshadow entity references must be unique")
        if any(ref not in known_refs for ref in entry.entity_refs):
            raise BusinessRuleError("Foreshadow references an unknown setting entry")
        if entry.resolved_chapter_id:
            self._chapters.get(context.root, entry.resolved_chapter_id)

    def _view(self, entry, chapters, current, volumes) -> ForeshadowView:
        planted = chapters.get(entry.planted_chapter_id)
        return ForeshadowView(
            entry=entry,
            planted_paragraph=planted_paragraph(planted.body, entry.planted_excerpt) if planted else None,
            due=is_due(entry, current, volumes) if current else False,
        )

    def _find(self, entries: list[ForeshadowEntry], foreshadow_id: str) -> ForeshadowEntry:
        return next((item for item in entries if item.id == foreshadow_id), None) or self._missing()

    def _find_chapter(self, chapters: list[ChapterRecord], chapter_id: str) -> ChapterRecord:
        return next((item for item in chapters if item.metadata.id == chapter_id), None) or self._missing_chapter()

    def _missing(self):
        raise NotFoundError("Foreshadow not found")

    def _missing_chapter(self):
        raise NotFoundError("Chapter not found")

    def _commit(self, context: ProjectContext, entries: list[ForeshadowEntry]) -> None:
        operation = self._foreshadows.operation_for(context.root, entries)
        JournalStore(context.root, f"foreshadow-{context.page_session_id}").execute([operation])
