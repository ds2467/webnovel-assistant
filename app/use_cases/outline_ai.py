"""AI detailed outline workflow: advisory scene plan, nothing persisted."""

from __future__ import annotations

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
from app.storage.outline_repository import ChapterCardRepository
from app.storage.repositories import ChapterRepository
from app.use_cases.draft import recent_summaries


class OutlineAiService:
    """Read library context, ask the model for scenes, store neither prose nor cards."""

    def __init__(self, gateway: ModelGateway):
        self._gateway = gateway
        self._chapters = ChapterRepository()
        self._cards = ChapterCardRepository()
        self._bible = BibleRepository()

    def preview(self, context: ProjectContext, chapter_id: str) -> ContextPreview:
        record, card, settings, chars, summaries = self._gather(context, chapter_id)
        return assemble_outline_context(
            chapter=record, card=card, settings=settings,
            character_names=chars, recent_summaries=summaries,
        )

    def generate(self, context: ProjectContext, payload: OutlineGenerateRequest) -> OutlineResult:
        if not payload.consentSendContext:
            raise BusinessRuleError("需确认发送本章大纲上下文后才能生成细纲")

        record, card, settings, chars, summaries = self._gather(context, payload.chapterId)
        preview = assemble_outline_context(
            chapter=record, card=card, settings=settings,
            character_names=chars, recent_summaries=summaries,
        )
        messages = build_outline_messages(preview, payload.instruction, payload.sceneCount)
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=payload.temperature,
            max_tokens=1500,
            call=LLMCallContext(
                root=context.root, project_id=str(context.project_id),
                operation="outline", chapter_id=payload.chapterId,
            ),
        ))

        try:
            scenes = parse_outline_scenes(response.text, limit=payload.sceneCount)
        except ValueError as exc:
            raise LLMUnavailableError(
                "E_LLM_BAD_RESPONSE", "模型返回的细纲无法解析，请重试"
            ) from exc

        notes: list[str] = []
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
        summaries = recent_summaries(context, record.metadata.order)
        return record, card, settings, character_names[:40], summaries
