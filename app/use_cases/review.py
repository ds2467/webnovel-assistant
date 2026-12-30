"""A11 extension: AI review — advisory suspicious-point findings only.

The model receives a bounded snapshot (card/settings/summaries plus the chapter
body) and returns JSON findings. Nothing is persisted, no candidate is created
and the manuscript is never modified: the author remains the judge.
"""

from __future__ import annotations

from app.domain.creative_brief import compose_prompt_instruction
from app.domain.review import (
    MAX_BODY_CHARS,
    assemble_review_context,
    build_review_messages,
    parse_review_findings,
)
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import (
    BusinessRuleError,
    ContextPreview,
    NotFoundError,
    ProjectContext,
    ReviewGenerateRequest,
    ReviewResult,
    SettingEntryType,
)
from app.use_cases.draft import recent_summaries
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.memory import recall_memory_lines
from app.use_cases.reference import reference_kwargs
from app.storage.bible_repository import BibleRepository
from app.storage.outline_repository import ChapterCardRepository
from app.storage.repositories import ChapterRepository


class ReviewService:
    """Read library context, ask the model for suspicious points, persist nothing."""

    def __init__(self, gateway: ModelGateway):
        self._gateway = gateway
        self._chapters = ChapterRepository()
        self._cards = ChapterCardRepository()
        self._bible = BibleRepository()
        self._executor = IdempotentExecutor()

    def preview(self, context: ProjectContext, chapter_id: str) -> ContextPreview:
        record, card, settings, chars, summaries = self._gather(context, chapter_id)
        return assemble_review_context(
            chapter=record, card=card, settings=settings,
            character_names=chars, recent_summaries=summaries, body=record.body,
            **reference_kwargs(context.root),
            memory_recall=recall_memory_lines(context, chapter_id),
        )

    def generate(
        self, context: ProjectContext, payload: ReviewGenerateRequest, key: str
    ) -> ReviewResult:
        if not payload.consentSendContext:
            raise BusinessRuleError("需确认发送本章正文与上下文后才能审查")
        fingerprint = request_fingerprint(
            "review-generate",
            {"chapterId": payload.chapterId, "payload": payload.model_dump(mode="json")},
        )
        return self._executor.execute(
            context.project_id, "review-generate", key, fingerprint,
            lambda: self._generate(context, payload),
        )

    def _generate(self, context: ProjectContext, payload: ReviewGenerateRequest) -> ReviewResult:
        record, card, settings, chars, summaries = self._gather(context, payload.chapterId)
        body = (record.body or "").strip()
        if not body:
            raise BusinessRuleError("本章尚无正文，请先写一点内容再审查")

        preview = assemble_review_context(
            chapter=record, card=card, settings=settings,
            character_names=chars, recent_summaries=summaries, body=record.body,
            **reference_kwargs(context.root),
            memory_recall=recall_memory_lines(context, payload.chapterId, payload.focus),
        )
        focus = compose_prompt_instruction(
            payload.focus, payload.template_title, payload.template_content
        )
        messages = build_review_messages(preview, focus)
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=0.2,
            max_tokens=1500,
            call=LLMCallContext(
                root=context.root, project_id=str(context.project_id),
                operation="review", chapter_id=payload.chapterId,
            ),
        ))

        if response.truncated:
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED", "模型输出达到长度上限，审查结果不完整；请重试或精简上下文"
            )
        try:
            findings = parse_review_findings(response.text)
        except ValueError as exc:
            raise LLMUnavailableError(
                "E_LLM_BAD_RESPONSE", "模型返回的审查结果无法解析，请重试"
            ) from exc

        cited: list[str] = []
        for finding in findings:
            if finding.source and finding.source not in cited:
                cited.append(finding.source)

        notes: list[str] = []
        if len(body) > MAX_BODY_CHARS:
            notes.append(f"正文较长，本次仅审查前 {MAX_BODY_CHARS} 字。")
        if not settings and not card:
            notes.append("本地设定与章卡较少，审查主要基于正文本身，结论请以原文核对为准。")

        return ReviewResult(
            chapterId=payload.chapterId,
            findings=findings,
            citedEntries=cited,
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
            card = None  # Card is optional; review can still inspect the chapter alone.
        settings = list(self._bible.get(context.root).entries)
        character_names: list[str] = []
        for entry in settings:
            if entry.type == SettingEntryType.CHARACTER and entry.name not in character_names:
                character_names.append(entry.name)
        if not character_names:
            character_names = list(record.metadata.characters)
        summaries = recent_summaries(context, record.metadata.id)
        return record, card, settings, character_names[:40], summaries
