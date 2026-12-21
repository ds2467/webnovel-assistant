"""AI detailed outline workflow: advisory scene plan, nothing persisted."""

from __future__ import annotations

from app.domain.creative_brief import (
    brief_preview_with_cards,
    compose_brief_instruction,
    select_reference_entries,
)
from app.domain.outline_ai import (
    assemble_outline_context,
    build_outline_messages,
    parse_outline_scenes,
)
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import (
    BusinessRuleError,
    ContextPreview,
    NotFoundError,
    OutlineGenerateRequest,
    OutlineResult,
    ProjectContext,
    SettingEntryType,
)
from app.storage.bible_repository import BibleRepository
from app.storage.memo_repository import MemoRepository
from app.storage.outline_repository import ChapterCardRepository
from app.storage.repositories import ChapterRepository
from app.use_cases.draft import recent_summaries
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.reference import render_character_library, render_glossary


class OutlineAiService:
    """Read library context, ask the model for scenes, store neither prose nor cards."""

    def __init__(self, gateway: ModelGateway, library=None):
        self._gateway = gateway
        self._library = library
        self._chapters = ChapterRepository()
        self._cards = ChapterCardRepository()
        self._bible = BibleRepository()
        self._executor = IdempotentExecutor()

    def _base_preview(
        self,
        context: ProjectContext,
        chapter_id: str,
        include_memo: bool | None = None,
        reference_entry_ids: list[str] | None = None,
    ) -> ContextPreview:
        record, card, all_settings, chars, summaries = self._gather(context, chapter_id)
        settings = select_reference_entries(all_settings, reference_entry_ids)
        if reference_entry_ids is not None:
            chars = [
                entry.name for entry in settings if entry.type == SettingEntryType.CHARACTER
            ] or list(record.metadata.characters)
        memo = ""
        if include_memo is not False:
            memo = MemoRepository().read(context.root).content.strip()
        return assemble_outline_context(
            chapter=record, card=card, settings=settings,
            character_names=chars, recent_summaries=summaries,
            memo=memo,
            character_library=render_character_library(settings),
            glossary=render_glossary(settings),
        )

    def preview(
        self,
        context: ProjectContext,
        chapter_id: str,
        knowledge_card_ids: list[str] | None = None,
        include_memo: bool | None = None,
        reference_entry_ids: list[str] | None = None,
    ) -> ContextPreview:
        base = self._base_preview(
            context, chapter_id,
            include_memo=include_memo, reference_entry_ids=reference_entry_ids,
        )
        if not knowledge_card_ids:
            return base
        from app.domain.creative_brief import append_knowledge_cards, select_knowledge_cards
        return append_knowledge_cards(
            base, select_knowledge_cards(self._library, knowledge_card_ids)
        )

    def generate(
        self, context: ProjectContext, payload: OutlineGenerateRequest, key: str
    ) -> OutlineResult:
        if not payload.consentSendContext:
            raise BusinessRuleError("需确认发送本章大纲上下文后才能生成细纲")
        fingerprint = request_fingerprint(
            "outline-ai-generate",
            {"chapterId": payload.chapterId, "payload": payload.model_dump(mode="json")},
        )
        return self._executor.execute(
            context.project_id, "outline-ai-generate", key, fingerprint,
            lambda: self._generate(context, payload),
        )

    def _generate(self, context: ProjectContext, payload: OutlineGenerateRequest) -> OutlineResult:
        preview = brief_preview_with_cards(
            self._base_preview(
                context, payload.chapterId,
                include_memo=payload.include_memo,
                reference_entry_ids=payload.reference_entry_ids,
            ),
            payload,
            self._library,
        )
        instruction = compose_brief_instruction(payload)
        messages = build_outline_messages(preview, instruction, payload.sceneCount)
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=payload.temperature,
            max_tokens=1500,
            call=LLMCallContext(
                root=context.root, project_id=str(context.project_id),
                operation="outline", chapter_id=payload.chapterId,
            ),
        ))

        if response.truncated:
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED", "模型输出达到长度上限，细纲结果不完整；请重试或减少分场数"
            )
        try:
            scenes = parse_outline_scenes(response.text, limit=payload.sceneCount)
        except ValueError as exc:
            raise LLMUnavailableError(
                "E_LLM_BAD_RESPONSE", "模型返回的细纲无法解析，请重试"
            ) from exc

        notes: list[str] = []
        record, card, settings, chars, summaries = self._gather(context, payload.chapterId)
        if not settings and not card:
            notes.append("本地设定与章卡较少，细纲主要依据章名与前文摘要，请核对是否符合预期。")
        elif not card:
            notes.append("本章还没有章卡，细纲依据设定与前文摘要推演，请核对任务方向。")
        notes.append("细纲只作写作参考，不会改动正文或章卡。")

        return OutlineResult(
            chapterId=payload.chapterId,
            scenes=scenes,
            latencyMs=response.latency_ms,
            model=response.model,
            totalTokens=response.total_tokens,
            estimatedCostCny=response.estimated_cost_cny,
            contextPreview=preview,
            note=" ".join(notes),
        )

    def _gather(self, context: ProjectContext, chapter_id: str):
        record = self._chapters.get(context.root, chapter_id)
        try:
            card = self._cards.get(context.root, chapter_id)
        except NotFoundError:
            card = None
        settings = list(self._bible.get(context.root).entries)
        character_names = [
            entry.name for entry in settings if entry.type == SettingEntryType.CHARACTER
        ]
        if not character_names:
            character_names = list(record.metadata.characters)
        summaries = recent_summaries(context, record.metadata.id)
        return record, card, settings, character_names[:40], summaries
