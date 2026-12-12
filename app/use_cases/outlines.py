"""Application workflows for the S1 outline & chapter-card domain (#5)."""

import json
import threading
from datetime import datetime, timezone

from app.domain.outline import validate_card_refs
from app.domain.text import hash_bytes
from app.models import (
    BusinessRuleError,
    ChapterCard,
    ChapterCardUpsertRequest,
    ConflictError,
    HealthIssue,
    OutlineDocument,
    OutlineUpdateRequest,
    ProjectContext,
)
from app.storage.bible_repository import BibleRepository
from app.storage.journal import JournalStore
from app.storage.outline_repository import ChapterCardRepository, OutlineRepository
from app.storage.repositories import ChapterRepository
from app.use_cases.settings import DELETE_CONFIRMATION


class OutlineService:
    """Edit the outline and per-chapter cards through journal transactions."""

    def __init__(
        self,
        outline_repository: OutlineRepository | None = None,
        card_repository: ChapterCardRepository | None = None,
        bible_repository: BibleRepository | None = None,
        chapter_repository: ChapterRepository | None = None,
    ):
        self._outline = outline_repository or OutlineRepository()
        self._cards = card_repository or ChapterCardRepository()
        self._bible = bible_repository or BibleRepository()
        self._chapters = chapter_repository or ChapterRepository()
        self._idempotency: dict[tuple[str, str], tuple[str, object]] = {}
        self._lock = threading.RLock()

    def get_outline(self, context: ProjectContext) -> OutlineDocument:
        return self._outline.get(context.root)

    def update_outline(
        self,
        context: ProjectContext,
        payload: OutlineUpdateRequest,
        idempotency_key: str,
    ) -> OutlineDocument:
        fingerprint = _fingerprint("outline", payload.model_dump(mode="json"))
        def apply():
            document = OutlineDocument(volumes=list(payload.volumes))
            operation = self._outline.operation_for(context.root, document)
            return self._execute_write(context, [operation], document)

        return self._execute(context, idempotency_key, fingerprint, apply)

    def get_card(self, context: ProjectContext, chapter_id: str) -> ChapterCard:
        return self._cards.get(context.root, chapter_id)

    def list_cards(self, context: ProjectContext) -> list[ChapterCard]:
        return self._cards.list(context.root)

    def upsert_card(
        self,
        context: ProjectContext,
        chapter_id: str,
        payload: ChapterCardUpsertRequest,
        idempotency_key: str,
    ) -> ChapterCard:
        fingerprint = _fingerprint(
            "card-upsert", {"chapterId": chapter_id, "payload": payload.model_dump(mode="json")}
        )
        def apply():
            self._chapters.get(context.root, chapter_id)
            card = _build_card(chapter_id, payload)
            operation = self._cards.operation_for(context.root, card)
            return self._execute_write(context, [operation], card)

        return self._execute(context, idempotency_key, fingerprint, apply)

    def delete_card(
        self,
        context: ProjectContext,
        chapter_id: str,
        confirmation: str,
        idempotency_key: str,
    ) -> list[ChapterCard]:
        fingerprint = _fingerprint(
            "card-delete", {"chapterId": chapter_id, "confirmation": confirmation}
        )
        def apply():
            if confirmation != DELETE_CONFIRMATION:
                raise BusinessRuleError("Deleting a chapter card requires explicit confirmation")
            operation = self._cards.delete_operation_for(context.root, chapter_id)
            return self._execute_write(
                context, [operation], lambda: self._cards.list(context.root)
            )

        return self._execute(context, idempotency_key, fingerprint, apply)

    def health_issues(self, context: ProjectContext) -> list[HealthIssue]:
        """Check card refs against the bible and flag cards with no chapter."""

        try:
            cards = self._cards.list(context.root)
        except ConflictError:
            return [
                HealthIssue(
                    severity="error", code="CARD_INVALID", message="章卡文件损坏，无法解析"
                )
            ]
        known_refs = self._safe_known_refs(context)
        chapter_ids = self._safe_chapter_ids(context)
        issues: list[HealthIssue] = []
        for card in cards:
            if known_refs is not None:
                issues.extend(validate_card_refs(card, known_refs))
            if chapter_ids is not None and card.chapter_id not in chapter_ids:
                issues.append(
                    HealthIssue(
                        severity="warning",
                        code="ORPHAN_CARD",
                        message=f"章卡 {card.chapter_id} 没有对应章节",
                        entry_id=card.chapter_id,
                    )
                )
        return issues

    def _execute(self, context, idempotency_key: str, fingerprint: str, operation):
        cache_key = (str(context.project_id), idempotency_key)
        with self._lock:
            if idempotency_key and cache_key in self._idempotency:
                stored_fingerprint, value = self._idempotency[cache_key]
                if stored_fingerprint != fingerprint:
                    raise ConflictError("Idempotency key was already used for another request")
                return value
            value = operation()
            if idempotency_key:
                self._idempotency[cache_key] = (fingerprint, value)
            return value

    def _execute_write(self, context, operations, result):
        JournalStore(context.root, f"outline-{context.page_session_id}").execute(operations)
        return result() if callable(result) else result

    def _safe_known_refs(self, context: ProjectContext) -> set[str] | None:
        try:
            return {entry.id for entry in self._bible.get(context.root).entries}
        except ConflictError:
            return None

    def _safe_chapter_ids(self, context: ProjectContext) -> set[str] | None:
        try:
            return {chapter.metadata.id for chapter in self._chapters.list(context.root)}
        except ConflictError:
            return None


def _fingerprint(operation: str, payload: dict) -> str:
    """Bind a process-local idempotency result to its complete request."""

    serialized = json.dumps(
        {"operation": operation, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hash_bytes(serialized.encode("utf-8"))


def _build_card(chapter_id: str, payload: ChapterCardUpsertRequest) -> ChapterCard:
    return ChapterCard(
        chapter_id=chapter_id,
        goal=payload.goal,
        pov=payload.pov,
        characters=list(payload.characters),
        location=list(payload.location),
        date_in_story=payload.date_in_story,
        foreshadow_ids=list(payload.foreshadow_ids),
        emotion=payload.emotion,
        conflict=payload.conflict,
        status=payload.status,
        updated_at=datetime.now(timezone.utc),
        summary=payload.summary,
    )
