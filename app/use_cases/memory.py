"""Long-form memory 2.0: automatic extraction, canon adoption and hybrid recall.

Extraction runs on a saved chapter (manual request or auto-triggered after a
save / candidate adoption when the author opted in). Results land in the
pending memory ledger; confirming an item ("入典") writes the bible or the
foreshadow ledger through the existing services so every canon rule, journal
transaction and idempotency guard still applies. Recall fuses FTS5 with a
local vector index so generation context can include far-back memory.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from uuid import uuid4

from app.domain.context import estimate_tokens
from app.domain.memory import (
    MAX_CHAPTER_CHARS,
    build_extraction_messages,
    fit_planted_excerpt,
    item_signature,
    parse_extraction,
)
from app.domain.text import body_hash
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import (
    MEMORY_CONFIRM_CONFIRMATION,
    BusinessRuleError,
    ChapterRecord,
    ContextBlock,
    ContextPreview,
    ForeshadowCreateRequest,
    ForeshadowResolutionRequest,
    ForeshadowUpdateRequest,
    MemoryAdoptResult,
    MemoryDocument,
    MemoryExtractRequest,
    MemoryExtractResult,
    MemoryExtractionRecord,
    MemoryItem,
    MemoryItemConfirmRequest,
    MemoryItemDismissRequest,
    MemoryPendingChapter,
    MemoryRecallHit,
    MemoryRecallRequest,
    MemoryRecallResult,
    MemorySettingsUpdateRequest,
    MemoryView,
    NotFoundError,
    ProjectContext,
    SettingEntryCreateRequest,
    SettingEntryType,
    SettingEntryUpdateRequest,
)
from app.storage.bible_repository import BibleRepository
from app.storage.foreshadows import ForeshadowRepository
from app.storage.journal import JournalStore
from app.storage.memory import MemoryRepository
from app.storage.outline_repository import ChapterCardRepository
from app.storage.repositories import ChapterRepository
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.foreshadows import RESOLVE_CONFIRMATION, ForeshadowService
from app.use_cases.search import SearchService
from app.use_cases.settings import SettingService


logger = logging.getLogger("writing_workbench")

MAX_EXTRACTION_TOKENS = 1600
RECALL_KINDS = ("memory", "summary")
RECALL_LIMIT = 4


class MemoryService:
    """Own the pending memory ledger, canon adoption and recall for one project."""

    def __init__(
        self,
        gateway: ModelGateway,
        settings: SettingService | None = None,
        foreshadows: ForeshadowService | None = None,
        search: SearchService | None = None,
    ):
        self._gateway = gateway
        self._settings = settings or SettingService()
        self._foreshadow_service = foreshadows or ForeshadowService()
        self._search = search or SearchService()
        self._repo = MemoryRepository()
        self._chapters = ChapterRepository()
        self._bible = BibleRepository()
        self._foreshadows = ForeshadowRepository()
        self._cards = ChapterCardRepository()
        self._executor = IdempotentExecutor()

    # ---- reads ------------------------------------------------------------- #
    def view(self, context: ProjectContext) -> MemoryView:
        """Return pending/confirmed/dismissed items plus chapters awaiting extraction."""

        document = self._repo.get(context.root)
        chapters = self._chapters.list(context.root)
        pending_chapters: list[MemoryPendingChapter] = []
        ordered = sorted(
            chapters,
            key=lambda record: (record.metadata.volume, record.metadata.order, record.metadata.id),
        )
        for record in ordered:
            if not (record.body or "").strip():
                continue
            current_hash = record.metadata.content_hash or body_hash(record.body)
            extracted = document.extractions.get(record.metadata.id)
            if extracted is not None and extracted.body_hash == current_hash:
                continue
            pending_chapters.append(MemoryPendingChapter(
                chapter_id=record.metadata.id,
                title=record.metadata.title,
                chapter_number=record.metadata.order,
                volume=record.metadata.volume,
                word_count=record.metadata.word_count,
                reason="changed" if extracted is not None else "new",
            ))
        items = list(document.items.values())
        pending = sorted(
            (item for item in items if item.status == "pending"),
            key=lambda item: (item.chapter_number, item.created_at, item.item_id),
        )
        confirmed = sorted(
            (item for item in items if item.status == "confirmed"),
            key=lambda item: item.updated_at, reverse=True,
        )
        dismissed = sorted(
            (item for item in items if item.status == "dismissed"),
            key=lambda item: item.updated_at, reverse=True,
        )
        return MemoryView(
            auto_extract=document.auto_extract,
            pending=pending,
            confirmed=confirmed,
            dismissed=dismissed,
            pending_chapters=pending_chapters,
            extracted_chapter_count=len(document.extractions),
            updated_at=document.updated_at,
        )

    def update_settings(
        self, context: ProjectContext, payload: MemorySettingsUpdateRequest, key: str
    ) -> MemoryView:
        """Persist the standing opt-in for automatic extraction after save/adopt."""

        fingerprint = request_fingerprint("memory-settings", payload.model_dump(mode="json"))

        def apply() -> MemoryView:
            document, base_hash = self._repo.get_with_hash(context.root)
            updated = document.model_copy(deep=True)
            updated.auto_extract = bool(payload.auto_extract)
            updated.updated_at = datetime.now(timezone.utc)
            self._commit(context, updated, base_hash)
            return self.view(context)

        return self._executor.execute(
            context.project_id, "memory-settings", key, fingerprint, apply
        )

    def should_auto_extract(self, context: ProjectContext) -> bool:
        return self._repo.get(context.root).auto_extract

    def extraction_preview(self, context: ProjectContext, chapter_id: str) -> ContextPreview:
        """Show exactly what would be sent to the model for one chapter extraction."""

        chapter = self._chapters.get(context.root, chapter_id)
        characters, open_entries, preview, _ = self._inputs(context, chapter)
        return preview

    # ---- extraction -------------------------------------------------------- #
    def extract(
        self,
        context: ProjectContext,
        payload: MemoryExtractRequest,
        key: str,
        *,
        source: str = "manual",
    ) -> MemoryExtractResult:
        """Extract character/relationship/foreshadow changes into the pending ledger."""

        if not payload.consent_send_context:
            raise BusinessRuleError("需确认发送本章正文与设定后才能抽取记忆")
        chapter = self._chapters.get(context.root, payload.chapter_id)
        digest = body_hash(chapter.body or "")
        fingerprint = request_fingerprint(
            "memory-extract",
            {"chapterId": payload.chapter_id, "bodyHash": digest, "source": source},
        )

        def apply() -> MemoryExtractResult:
            return self._extract(context, chapter, digest, source)

        return self._executor.execute(
            context.project_id, "memory-extract", key, fingerprint, apply
        )

    def auto_extract(
        self, context: ProjectContext, chapter_id: str, source: str = "save"
    ) -> MemoryExtractResult | None:
        """Background-friendly trigger used after chapter save / candidate adoption.

        Returns ``None`` when auto extraction is off, the body is empty, or this
        exact body hash was already extracted. A deterministic idempotency key
        ensures repeated triggers never pay for the same chapter twice.
        """

        if not self.should_auto_extract(context):
            return None
        chapter = self._chapters.get(context.root, chapter_id)
        if not (chapter.body or "").strip():
            return None
        digest = body_hash(chapter.body)
        extracted = self._repo.get(context.root).extractions.get(chapter_id)
        if extracted is not None and extracted.body_hash == digest:
            return None
        payload = MemoryExtractRequest(chapter_id=chapter_id, consent_send_context=True)
        return self.extract(
            context, payload, f"auto-memory-{chapter_id}-{digest[:16]}", source=source
        )

    def _extract(
        self,
        context: ProjectContext,
        chapter: ChapterRecord,
        digest: str,
        source: str,
    ) -> MemoryExtractResult:
        if not (chapter.body or "").strip():
            raise BusinessRuleError("本章尚无正文，无法抽取记忆")
        characters, open_entries, preview, messages = self._inputs(context, chapter)
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=0.1,
            max_tokens=MAX_EXTRACTION_TOKENS,
            call=LLMCallContext(
                root=context.root, project_id=str(context.project_id),
                operation="memory", chapter_id=chapter.metadata.id,
            ),
        ))
        if response.truncated:
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED", "模型输出达到长度上限，记忆抽取结果不完整；请重试"
            )
        try:
            draft = parse_extraction(
                response.text,
                open_foreshadow_ids={entry.id for entry in open_entries},
                known_characters=characters,
            )
        except ValueError as exc:
            raise LLMUnavailableError(
                "E_LLM_BAD_RESPONSE", "模型返回的记忆抽取结果无法解析，请重试"
            ) from exc

        now = datetime.now(timezone.utc)
        extracted_items = self._draft_items(chapter, draft, response.model, source, now)
        document, base_hash = self._repo.get_with_hash(context.root)
        updated = document.model_copy(deep=True)
        replaced = 0
        for item_id in [
            key for key, item in updated.items.items()
            if item.chapter_id == chapter.metadata.id and item.status == "pending"
        ]:
            updated.items.pop(item_id)
            replaced += 1
        seen = {
            item_signature(item.kind, item.subject, item.counterpart, item.action, item.summary)
            for item in updated.items.values()
            if item.chapter_id == chapter.metadata.id
        }
        added: list[MemoryItem] = []
        skipped = 0
        for item in extracted_items:
            signature = item_signature(
                item.kind, item.subject, item.counterpart, item.action, item.summary
            )
            if signature in seen:
                skipped += 1
                continue
            seen.add(signature)
            updated.items[item.item_id] = item
            added.append(item)
        updated.extractions[chapter.metadata.id] = MemoryExtractionRecord(
            chapter_id=chapter.metadata.id,
            body_hash=digest,
            extracted_at=now,
            model=response.model,
            item_count=len(added),
        )
        updated.updated_at = now
        self._commit(context, updated, base_hash)

        note = "抽取结果先进入待确认账本，确认入典后才会写入圣经或伏笔台账。"
        if not added and not skipped:
            note = "本章未发现新的人物状态、关系或伏笔变化。"
        return MemoryExtractResult(
            chapter_id=chapter.metadata.id,
            added=len(added),
            replaced=replaced,
            skipped=skipped,
            items=added,
            model=response.model,
            total_tokens=response.total_tokens,
            estimated_cost_cny=response.estimated_cost_cny,
            latency_ms=response.latency_ms,
            context_preview=preview,
            note=note,
        )

    # ---- canon adoption ---------------------------------------------------- #
    def confirm(
        self, context: ProjectContext, item_id: str, payload: MemoryItemConfirmRequest, key: str
    ) -> MemoryAdoptResult:
        """Write one pending memory item into the bible or foreshadow ledger."""

        if payload.confirmation != MEMORY_CONFIRM_CONFIRMATION:
            raise BusinessRuleError("确认入典需要显式确认")
        fingerprint = request_fingerprint(
            "memory-confirm",
            {"itemId": item_id, "confirmation": payload.confirmation},
        )

        def apply() -> MemoryAdoptResult:
            return self._confirm(context, item_id, key)

        return self._executor.execute(
            context.project_id, "memory-confirm", key, fingerprint, apply
        )

    def _confirm(self, context: ProjectContext, item_id: str, key: str) -> MemoryAdoptResult:
        document, base_hash = self._repo.get_with_hash(context.root)
        item = document.items.get(item_id)
        if item is None:
            raise NotFoundError("记忆条目不存在")
        if item.status != "pending":
            raise BusinessRuleError("只有待确认的记忆条目可以入典")
        record = self._chapters.get(context.root, item.chapter_id)
        bible_hash = ""
        adopted_id = ""
        foreshadow_id = ""
        note = ""
        if item.kind == "character_state":
            adopted_id, bible_hash = self._adopt_character(context, item, key)
            note = f"已写入圣经人物「{item.subject}」的当前状态。"
        elif item.kind == "relationship":
            adopted_id, bible_hash = self._adopt_relationship(context, item, key)
            note = "已写入圣经关系条目。"
        else:
            foreshadow_id, note = self._adopt_foreshadow(context, item, record, key)
            adopted_id = foreshadow_id
        now = datetime.now(timezone.utc)
        updated_item = item.model_copy(update={
            "status": "confirmed", "adopted_id": adopted_id, "updated_at": now,
        })
        updated = document.model_copy(deep=True)
        updated.items[item_id] = updated_item
        updated.updated_at = now
        self._commit(context, updated, base_hash)
        return MemoryAdoptResult(
            item=updated_item,
            adopted_id=adopted_id,
            bible_source_hash=bible_hash,
            foreshadow_id=foreshadow_id,
            note=note,
        )

    def _adopt_character(
        self, context: ProjectContext, item: MemoryItem, key: str
    ) -> tuple[str, str]:
        name = item.subject.strip()
        if not name:
            raise BusinessRuleError("缺少人物名称，无法入典")
        document = self._settings.get_bible_document(context)
        entry = next(
            (
                candidate for candidate in document.entries
                if candidate.type == SettingEntryType.CHARACTER
                and (candidate.name == name or name in candidate.aliases)
            ),
            None,
        )
        if entry is not None:
            fields = dict(entry.fields)
            fields["当前状态"] = item.summary
            response = self._settings.update_entry(
                context, entry.id, SettingEntryUpdateRequest(fields=fields), f"{key}:bible",
            )
            return entry.id, response.source_hash
        before = {candidate.id for candidate in document.entries}
        response = self._settings.create_entry(
            context,
            SettingEntryCreateRequest(
                type=SettingEntryType.CHARACTER,
                name=name,
                fields={"当前状态": item.summary},
                body=(item.detail or item.evidence)[:2000],
            ),
            f"{key}:bible",
        )
        created = next(
            (candidate for candidate in response.entries if candidate.id not in before),
            None,
        )
        return (created.id if created else ""), response.source_hash

    def _adopt_relationship(
        self, context: ProjectContext, item: MemoryItem, key: str
    ) -> tuple[str, str]:
        source = item.subject.strip()
        target = item.counterpart.strip()
        if not source or not target:
            raise BusinessRuleError("缺少关系双方名称，无法入典")
        document = self._settings.get_bible_document(context)
        entry = next(
            (
                candidate for candidate in document.entries
                if candidate.type == SettingEntryType.RELATIONSHIP
                and all(name in _entry_haystack(candidate) for name in (source, target))
            ),
            None,
        )
        if entry is not None:
            fields = dict(entry.fields)
            fields["关系"] = item.summary
            response = self._settings.update_entry(
                context, entry.id, SettingEntryUpdateRequest(fields=fields), f"{key}:bible",
            )
            return entry.id, response.source_hash
        before = {candidate.id for candidate in document.entries}
        response = self._settings.create_entry(
            context,
            SettingEntryCreateRequest(
                type=SettingEntryType.RELATIONSHIP,
                name=f"{source} × {target}"[:200],
                aliases=[source, target],
                fields={"关系": item.summary},
                body=(item.detail or item.evidence)[:2000],
            ),
            f"{key}:bible",
        )
        created = next(
            (candidate for candidate in response.entries if candidate.id not in before),
            None,
        )
        return (created.id if created else ""), response.source_hash

    def _adopt_foreshadow(
        self,
        context: ProjectContext,
        item: MemoryItem,
        record: ChapterRecord,
        key: str,
    ) -> tuple[str, str]:
        entries = self._foreshadows.list(context.root)
        target = next(
            (
                entry for entry in entries
                if item.target_id and entry.id == item.target_id and entry.status == "未回收"
            ),
            None,
        )
        if target is not None and item.action == "resolve":
            view = self._foreshadow_service.resolve(
                context,
                target.id,
                ForeshadowResolutionRequest(
                    resolved_chapter_id=item.chapter_id,
                    confirmation=RESOLVE_CONFIRMATION,
                ),
                f"{key}:foreshadow",
            )
            return view.entry.id, f"已回收伏笔 {view.entry.id}。"
        if target is not None and item.action == "advance":
            note = f"[第{item.chapter_number}章] {item.summary}"
            notes = f"{target.notes}\n{note}".strip() if target.notes else note
            view = self._foreshadow_service.update(
                context,
                target.id,
                ForeshadowUpdateRequest(notes=notes[:4000]),
                f"{key}:foreshadow",
            )
            return view.entry.id, f"已更新伏笔 {view.entry.id} 的进展记录。"
        excerpt = fit_planted_excerpt(record.body, item.evidence, item.subject)
        if not excerpt:
            raise BusinessRuleError("本章正文为空或无法定位埋点摘录，无法入典为伏笔")
        planted = excerpt[:2000]
        existing = next(
            (
                entry for entry in entries
                if entry.status == "未回收"
                and entry.planted_chapter_id == item.chapter_id
                and entry.planted_excerpt == planted
            ),
            None,
        )
        if existing is not None:
            # Canon was already written by a previous attempt that failed before
            # the ledger commit; reuse it so a retry never duplicates the beat.
            return existing.id, f"已复用伏笔 {existing.id}。"
        view = self._foreshadow_service.create(
            context,
            ForeshadowCreateRequest(
                type=(item.foreshadow_type or item.subject or "伏笔")[:50],
                planted_chapter_id=item.chapter_id,
                planted_excerpt=planted,
                importance="中",
                notes=item.summary[:4000],
            ),
            f"{key}:foreshadow",
        )
        return view.entry.id, f"已新建伏笔 {view.entry.id}。"

    def dismiss(
        self, context: ProjectContext, item_id: str, payload: MemoryItemDismissRequest, key: str
    ) -> MemoryItem:
        """Mark a pending item as dismissed without touching the manuscript or canon."""

        fingerprint = request_fingerprint(
            "memory-dismiss", {"itemId": item_id, "note": payload.note}
        )

        def apply() -> MemoryItem:
            document, base_hash = self._repo.get_with_hash(context.root)
            item = document.items.get(item_id)
            if item is None:
                raise NotFoundError("记忆条目不存在")
            if item.status != "pending":
                raise BusinessRuleError("只有待确认的记忆条目可以驳回")
            now = datetime.now(timezone.utc)
            updated_item = item.model_copy(update={"status": "dismissed", "updated_at": now})
            updated = document.model_copy(deep=True)
            updated.items[item_id] = updated_item
            updated.updated_at = now
            self._commit(context, updated, base_hash)
            return updated_item

        return self._executor.execute(
            context.project_id, "memory-dismiss", key, fingerprint, apply
        )

    # ---- recall ------------------------------------------------------------ #
    def recall(self, context: ProjectContext, payload: MemoryRecallRequest) -> MemoryRecallResult:
        """Hybrid FTS5 + vector recall over confirmed memory, summaries and settings."""

        hits = self._search.hybrid_recall(
            context, payload.query, ("memory", "summary", "setting"), payload.limit,
        )
        return MemoryRecallResult(
            query=payload.query,
            hits=[
                MemoryRecallHit(
                    kind=hit.document.kind,
                    resource_id=hit.document.resource_id,
                    title=hit.document.title,
                    text=hit.document.body[:400],
                    score=hit.score,
                    lexical_score=hit.lexical_score,
                    vector_score=hit.vector_score,
                )
                for hit in hits
            ],
            searched=len(hits),
        )

    # ---- internals --------------------------------------------------------- #
    def _inputs(
        self, context: ProjectContext, chapter: ChapterRecord
    ) -> tuple[list[str], list, ContextPreview, list[dict]]:
        entries = self._bible.get(context.root).entries
        characters = [entry.name for entry in entries if entry.type == SettingEntryType.CHARACTER]
        if not characters:
            characters = list(chapter.metadata.characters)
        open_entries = [
            entry for entry in self._foreshadows.list(context.root) if entry.status == "未回收"
        ]
        open_payload = [
            {"id": entry.id, "type": entry.type, "excerpt": entry.planted_excerpt}
            for entry in open_entries[:20]
        ]
        body = (chapter.body or "").strip()
        blocks = [
            ContextBlock(
                key="task", label="抽取范围",
                text=(
                    f"第 {chapter.metadata.order} 章《{chapter.metadata.title}》："
                    "只抽取相对既有设定的新变化（人物状态、关系、伏笔）"
                ),
                chars=0,
            ),
        ]
        if characters:
            blocks.append(ContextBlock(
                key="characters", label="已知角色",
                text="、".join(characters[:40]), chars=0,
            ))
        if open_entries:
            blocks.append(ContextBlock(
                key="foreshadows", label="未回收伏笔",
                text="\n".join(
                    f"{entry.id}｜{entry.type}｜{entry.planted_excerpt[:60]}"
                    for entry in open_entries[:20]
                ),
                chars=0,
            ))
        blocks.append(ContextBlock(
            key="manuscript_body", label="本章正文（用于抽取记忆）",
            text=body[:MAX_CHAPTER_CHARS] or "（本章暂无正文）", chars=0,
        ))
        total = 0
        for block in blocks:
            block.chars = len(block.text)
            total += block.chars
        preview = ContextPreview(
            blocks=blocks,
            totalChars=total,
            estimatedPromptTokens=sum(estimate_tokens(block.text) for block in blocks),
            containsManuscript=bool(body),
            styleSourceHash="",
        )
        messages = build_extraction_messages(
            chapter_title=chapter.metadata.title,
            chapter_number=chapter.metadata.order,
            chapter_body=chapter.body or "",
            characters=characters,
            open_foreshadows=open_payload,
        )
        return characters, open_entries, preview, messages

    def _draft_items(
        self,
        chapter: ChapterRecord,
        draft,
        model: str,
        source: str,
        now: datetime,
    ) -> list[MemoryItem]:
        items: list[MemoryItem] = []

        def build(**values) -> MemoryItem:
            return MemoryItem(
                item_id=f"mem-{uuid4().hex[:12]}",
                chapter_id=chapter.metadata.id,
                chapter_number=chapter.metadata.order,
                source=source if source in ("manual", "save", "adopt") else "manual",
                model=(model or "")[:120],
                created_at=now,
                updated_at=now,
                **values,
            )

        for character in draft.characters:
            items.append(build(
                kind="character_state",
                subject=character.name,
                action="change",
                summary=character.state,
                evidence=character.evidence,
            ))
        for relation in draft.relationships:
            items.append(build(
                kind="relationship",
                subject=relation.source,
                counterpart=relation.target,
                action="change",
                summary=relation.change,
                evidence=relation.evidence,
            ))
        for foreshadow in draft.foreshadows:
            items.append(build(
                kind="foreshadow",
                subject=foreshadow.subject,
                action=foreshadow.action,
                foreshadow_type=foreshadow.type,
                summary=foreshadow.change,
                evidence=foreshadow.evidence,
                target_id=foreshadow.target_id,
            ))
        return items

    def _commit(self, context: ProjectContext, document: MemoryDocument, base_hash: str | None):
        operation = self._repo.operation_for(
            context.root, document, expected_before_hash=base_hash,
        )
        JournalStore(context.root, f"memory-{context.page_session_id}").execute([operation])


def _entry_haystack(entry) -> str:
    return " ".join([
        entry.name,
        *entry.aliases,
        *[str(value) for value in entry.fields.values()],
        entry.body or "",
    ])


def recall_memory_lines(
    context: ProjectContext,
    chapter_id: str,
    query_extra: str = "",
    limit: int = RECALL_LIMIT,
) -> list[str]:
    """Best-effort hybrid recall of confirmed memory + summaries for one chapter.

    Returns compact display lines for a context block. Any failure (missing
    cache, unreadable file) yields an empty list so generation never breaks
    because recall is unavailable.
    """

    try:
        record = ChapterRepository().get(context.root, chapter_id)
        try:
            card = ChapterCardRepository().get(context.root, chapter_id)
        except NotFoundError:
            card = None
        parts = [
            record.metadata.title,
            card.goal if card else "",
            card.summary if card else "",
            query_extra,
        ]
        query = " ".join(part for part in parts if part).strip()
        if not query:
            return []
        hits = SearchService().hybrid_recall(context, query, RECALL_KINDS, limit)
        lines: list[str] = []
        for hit in hits:
            text = " ".join(hit.document.body.split())
            if not text:
                continue
            lines.append(f"[{hit.document.title}] {text[:180]}")
        return lines
    except Exception as exc:  # noqa: BLE001 - recall is an enhancement only
        logger.debug("memory recall skipped error=%s", type(exc).__name__)
        return []
