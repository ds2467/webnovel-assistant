"""P2-17 AI consistency review: deterministic rules plus advisory model findings."""

from __future__ import annotations

from datetime import datetime, timezone

from app.domain.consistency_review import (
    MAX_BODY_CHARS,
    MAX_BOOK_CHAPTERS,
    assemble_consistency_context,
    build_consistency_review_messages,
    scope_records,
)
from app.domain.creative_brief import compose_prompt_instruction
from app.domain.review import parse_review_findings
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import (
    BusinessRuleError,
    ConsistencyAiCheckRequest,
    ConsistencyAiCheckResult,
    ConsistencyReport,
    ContextPreview,
    NotFoundError,
    ProjectContext,
)
from app.storage.bible_repository import BibleRepository
from app.storage.foreshadows import ForeshadowRepository
from app.storage.outline_repository import ChapterCardRepository
from app.storage.repositories import ChapterRepository
from app.storage.summaries import SummaryRepository
from app.use_cases.consistency import ConsistencyService
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.memory import recall_memory_lines
from app.use_cases.reference import reference_kwargs


class ConsistencyReviewService:
    """Combine the rule report with a consent-gated, read-only model review."""

    def __init__(self, gateway: ModelGateway, consistency: ConsistencyService | None = None):
        self._gateway = gateway
        self._rules = consistency or ConsistencyService()
        self._chapters = ChapterRepository()
        self._bible = BibleRepository()
        self._cards = ChapterCardRepository()
        self._foreshadows = ForeshadowRepository()
        self._summaries = SummaryRepository()
        self._executor = IdempotentExecutor()

    def preview(self, context: ProjectContext, chapter_id: str | None = None) -> ContextPreview:
        """Return exactly the bounded snapshot an AI consistency review would send."""

        report = self._rules.check(context, chapter_id)
        return self._build_preview(context, chapter_id, report)

    def check(
        self, context: ProjectContext, payload: ConsistencyAiCheckRequest, key: str
    ) -> ConsistencyAiCheckResult:
        if not payload.consent_send_context:
            raise BusinessRuleError("需确认发送本次复核上下文后才能进行 AI 一致性复核")
        fingerprint = request_fingerprint(
            "consistency-ai-check", payload.model_dump(mode="json")
        )
        return self._executor.execute(
            context.project_id, "consistency-ai-check", key, fingerprint,
            lambda: self._check(context, payload),
        )

    def _check(
        self, context: ProjectContext, payload: ConsistencyAiCheckRequest
    ) -> ConsistencyAiCheckResult:
        report = self._rules.check(context, payload.chapter_id)
        if not report.readiness.ready:
            raise BusinessRuleError("一致性输入不齐，请先补齐设定、章卡、伏笔与摘要后再进行 AI 复核")
        chapters = self._chapters.list(context.root)
        selected = scope_records(chapters, payload.chapter_id)
        if not selected:
            raise BusinessRuleError("全书尚无章节，无法进行 AI 一致性复核")
        if not any((record.body or "").strip() for record in selected):
            raise BusinessRuleError("待复核章节尚无正文，请先写一点内容再复核")

        preview = self._build_preview(context, payload.chapter_id, report, chapters=chapters)
        instruction = compose_prompt_instruction(
            payload.focus, payload.template_title, payload.template_content
        )
        messages = build_consistency_review_messages(preview, instruction)
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=0.2,
            max_tokens=1500,
            call=LLMCallContext(
                root=context.root, project_id=str(context.project_id),
                operation="review",
                chapter_id=payload.chapter_id or selected[0].metadata.id,
            ),
        ))
        if response.truncated:
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED", "模型输出达到长度上限，一致性复核结果不完整；请重试或缩小复核范围"
            )
        try:
            findings = parse_review_findings(response.text)
        except ValueError as exc:
            raise LLMUnavailableError(
                "E_LLM_BAD_RESPONSE", "模型返回的一致性复核结果无法解析，请重试"
            ) from exc

        known_ids = {record.metadata.id for record in selected}
        if payload.chapter_id:
            findings = [
                finding.model_copy(update={"chapter_id": payload.chapter_id})
                for finding in findings
            ]
        else:
            findings = [
                finding.model_copy(update={
                    "chapter_id": finding.chapter_id if finding.chapter_id in known_ids else None,
                })
                for finding in findings
            ]

        cited: list[str] = []
        for finding in findings:
            if finding.source and finding.source not in cited:
                cited.append(finding.source)

        notes: list[str] = []
        if not payload.chapter_id and len(chapters) > MAX_BOOK_CHAPTERS:
            notes.append(f"全书章节较多，本次仅复核按卷/序号排列的前 {MAX_BOOK_CHAPTERS} 章。")
        if not payload.chapter_id:
            notes.append("全书复核中每章正文为节选，结论请以原文核对为准。")
        if payload.chapter_id and len((selected[0].body or "")) > MAX_BODY_CHARS:
            notes.append(f"正文较长，本次仅复核已保存正文的前 {MAX_BODY_CHARS} 字。")

        return ConsistencyAiCheckResult(
            chapter_id=payload.chapter_id,
            checked_chapter_count=len(selected),
            source_hashes=report.source_hashes,
            generated_at=datetime.now(timezone.utc),
            rule_report=report,
            findings=findings,
            cited_entries=cited,
            latency_ms=response.latency_ms,
            model=response.model,
            total_tokens=response.total_tokens,
            estimated_cost_cny=response.estimated_cost_cny,
            context_preview=preview,
            note=" ".join(notes),
        )

    def _build_preview(
        self,
        context: ProjectContext,
        chapter_id: str | None,
        report: ConsistencyReport,
        *,
        chapters=None,
    ) -> ContextPreview:
        records = chapters if chapters is not None else self._chapters.list(context.root)
        if chapter_id and not any(record.metadata.id == chapter_id for record in records):
            raise NotFoundError("Chapter not found")
        recall_chapter = chapter_id or next(
            (record.metadata.id for record in records if (record.body or "").strip()),
            None,
        )
        return assemble_consistency_context(
            chapters=records,
            cards=self._cards.list(context.root),
            settings=self._bible.get(context.root).entries,
            foreshadows=self._foreshadows.list(context.root),
            summaries=self._summaries.get(context.root),
            focus_chapter_id=chapter_id,
            rule_issues=report.issues,
            **reference_kwargs(context.root),
            memory_recall=(
                recall_memory_lines(context, recall_chapter) if recall_chapter else []
            ),
        )