"""AI de-flavor (去味) workflow: rewrite the open chapter into a candidate.

The manuscript is never modified here. The rewritten text is stored as an
``source="ai"`` candidate through the same A9 base as drafts: adoption replaces
the chapter explicitly and can be rolled back. Whole-chapter rewrite means an
over-long body is refused instead of being truncated into a lossy candidate.
"""

from __future__ import annotations

from app.domain.creative_brief import compose_prompt_instruction
from app.domain.deflavor import (
    MAX_BODY_CHARS,
    assemble_deflavor_context,
    build_deflavor_messages,
)
from app.domain.style import find_banned_hits
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import (
    BusinessRuleError,
    CandidateCreateRequest,
    ContextPreview,
    DeflavorGenerateRequest,
    DeflavorGenerateResult,
    ProjectContext,
)
from app.storage.bible_repository import BibleRepository
from app.use_cases.candidates import CandidateService
from app.use_cases.draft import gather_context
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.reference import reference_kwargs
from app.use_cases.style_profile import StyleProfileService


class DeflavorService:
    """Rewrite the chapter's prose to remove AI flavor; store only a candidate."""

    def __init__(self, gateway: ModelGateway, candidates: CandidateService, styles: StyleProfileService):
        self._gateway = gateway
        self._candidates = candidates
        self._styles = styles
        self._executor = IdempotentExecutor()

    def preview(self, context: ProjectContext, chapter_id: str) -> ContextPreview:
        record, card, _names, chars, summaries, view = gather_context(
            context, chapter_id, self._styles
        )
        return assemble_deflavor_context(
            chapter=record, card=card,
            settings=self._settings(context), character_names=chars,
            recent_summaries=summaries,
            banned_terms=[term.term for term in view.document.banned.values()],
            parameters=view.parameters,
            body=record.body,
            **reference_kwargs(context.root),
        )

    def generate(
        self, context: ProjectContext, payload: DeflavorGenerateRequest, key: str
    ) -> DeflavorGenerateResult:
        """Rewrite the chapter into a candidate; idempotent on the request key."""

        if not payload.consentSendContext:
            raise BusinessRuleError("需确认发送本章正文与上下文后才能去味")
        fingerprint = request_fingerprint(
            "deflavor-generate",
            {"chapterId": payload.chapterId, "payload": payload.model_dump(mode="json")},
        )
        return self._executor.execute(
            context.project_id, "deflavor-generate", key, fingerprint,
            lambda: self._generate(context, payload, key),
        )

    def _generate(
        self, context: ProjectContext, payload: DeflavorGenerateRequest, key: str
    ) -> DeflavorGenerateResult:
        record, card, _names, chars, summaries, view = gather_context(
            context, payload.chapterId, self._styles
        )
        body = (record.body or "").strip()
        if not body:
            raise BusinessRuleError("本章尚无正文，无法去味改写")
        if len(body) > MAX_BODY_CHARS:
            raise BusinessRuleError(
                f"本章正文超过单次去味上限（{MAX_BODY_CHARS} 字），请分段处理"
            )

        preview = assemble_deflavor_context(
            chapter=record, card=card,
            settings=self._settings(context),
            character_names=chars,
            recent_summaries=summaries,
            banned_terms=[term.term for term in view.document.banned.values()],
            parameters=view.parameters,
            body=body,
            **reference_kwargs(context.root),
        )
        instruction = compose_prompt_instruction(
            payload.instruction, payload.template_title, payload.template_content
        )
        messages = build_deflavor_messages(preview, instruction)
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=0.3,
            max_tokens=min(8000, max(512, len(body) * 2)),
            call=LLMCallContext(
                root=context.root, project_id=str(context.project_id),
                operation="deflavor", chapter_id=payload.chapterId,
            ),
        ))

        # A truncated rewrite would silently cut the chapter on "替换正文", so a
        # rewrite that hit the output-token limit is rejected instead of stored.
        if response.truncated:
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED",
                "模型输出达到长度上限，改写不完整，本次未生成候选；请缩短章节或分段处理后重试",
            )

        banned = list(view.document.banned.values())
        hits = find_banned_hits(response.text, banned)

        title = f"AI 去味 · {record.metadata.title}"[:200]
        candidate_view = self._candidates.create(
            context,
            payload.chapterId,
            CandidateCreateRequest(text=response.text, title=title, source="ai"),
            key,
        )

        notes = ["去味改写已存入「候选」面板；采纳时选「替换正文」应用到正文，采纳前正文不变，采纳后可回滚。"]
        if hits:
            notes.append("改写结果仍命中禁用词，采纳前请人工核对。")
        return DeflavorGenerateResult(
            candidateId=candidate_view.candidate.candidate_id,
            chapterId=payload.chapterId,
            text=response.text,
            filteredHits=[
                {"term": h.term, "excerpt": h.excerpt, "start": h.start, "end": h.end}
                for h in hits
            ],
            latencyMs=response.latency_ms,
            model=response.model,
            totalTokens=response.total_tokens,
            estimatedCostCny=response.estimated_cost_cny,
            contextPreview=preview,
            note=" ".join(notes),
            original_chars=len(body),
            rewritten_chars=len(response.text.strip()),
        )

    def _settings(self, context: ProjectContext):
        return list(BibleRepository().get(context.root).entries)
