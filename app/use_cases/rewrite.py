"""Selection-scoped AI rewrite workflow (advisory only; persists nothing).

The full chapter is never sent. The selected excerpt plus the chapter task and
character names form the bounded context; the frontend applies the returned
fragment to the selection locally, taking a snapshot first so it can be rolled
back. No candidate row is created because a fragment must never be adopted as
the whole chapter.
"""

from __future__ import annotations

from app.domain.creative_brief import compose_prompt_instruction
from app.domain.rewrite import (
    MAX_SELECTION_CHARS,
    action_label,
    assemble_rewrite_context,
    build_rewrite_messages,
)
from app.domain.style import find_banned_hits
from app.domain.style_imitation import resolve_style_target
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import (
    BusinessRuleError,
    ContextPreview,
    ProjectContext,
    RewriteGenerateRequest,
    RewriteGenerateResult,
)
from app.use_cases.draft import gather_context
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.reference import reference_kwargs
from app.use_cases.style_profile import StyleProfileService

_MAX_TOKENS_FACTOR: dict[str, float] = {
    "expand": 3.2,
    "shrink": 1.6,
    "polish": 2.4,
    "dialogue": 3.0,
    "style": 2.6,
}
_TEMPERATURE: dict[str, float] = {
    "expand": 0.7,
    "shrink": 0.4,
    "polish": 0.5,
    "dialogue": 0.75,
    "style": 0.55,
}


class RewriteService:
    """Rewrite a selected excerpt with a bounded, chapter-aware context."""

    def __init__(self, gateway: ModelGateway, styles: StyleProfileService):
        self._gateway = gateway
        self._styles = styles
        self._executor = IdempotentExecutor()

    def preview(
        self, context: ProjectContext, chapter_id: str, selection: str
    ) -> ContextPreview:
        text = self._clean_selection(selection)
        record, card, _names, chars, _summaries, _view = gather_context(
            context, chapter_id, self._styles
        )
        return assemble_rewrite_context(
            chapter=record, card=card, character_names=chars, selection=text,
            **reference_kwargs(context.root),
        )

    def generate(
        self, context: ProjectContext, payload: RewriteGenerateRequest, key: str
    ) -> RewriteGenerateResult:
        if not payload.consentSendContext:
            raise BusinessRuleError("需确认发送所选片段与上下文后才能改写")
        selection = self._clean_selection(payload.selection)
        style_target = (payload.styleTarget or "").strip() if payload.action == "style" else ""
        instruction = compose_prompt_instruction(
            payload.instruction, payload.template_title, payload.template_content
        )
        fingerprint = request_fingerprint(
            "rewrite-generate",
            {
                "chapterId": payload.chapterId,
                "action": payload.action,
                "selection": selection,
                "instruction": instruction,
                "templateTitle": (payload.template_title or "").strip(),
                "templateContent": (payload.template_content or "").strip(),
                "styleTarget": style_target,
            },
        )
        return self._executor.execute(
            context.project_id,
            "rewrite-generate",
            key,
            fingerprint,
            lambda: self._generate(context, payload, selection),
        )

    def _generate(
        self, context: ProjectContext, payload: RewriteGenerateRequest, selection: str
    ) -> RewriteGenerateResult:
        record, card, _names, chars, _summaries, view = gather_context(
            context, payload.chapterId, self._styles
        )
        style_label = ""
        style_directive = ""
        if payload.action == "style":
            style_label, style_directive = resolve_style_target(
                view.document, payload.styleTarget or ""
            )
        preview = assemble_rewrite_context(
            chapter=record, card=card, character_names=chars, selection=selection,
            style_label=style_label, style_directive=style_directive,
            **reference_kwargs(context.root),
        )
        instruction = compose_prompt_instruction(
            payload.instruction, payload.template_title, payload.template_content
        )
        messages = build_rewrite_messages(
            preview, action=payload.action, instruction=instruction
        )
        max_tokens = int(max(256, min(4000, len(selection) * _MAX_TOKENS_FACTOR.get(payload.action, 2.5))))
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=_TEMPERATURE.get(payload.action, 0.6),
            max_tokens=max_tokens,
            call=LLMCallContext(
                root=context.root,
                project_id=str(context.project_id),
                operation="rewrite",
                chapter_id=payload.chapterId,
            ),
        ))

        if response.truncated:
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED",
                "模型输出达到长度上限，改写不完整；请缩短选中片段或重试",
            )
        rewritten = (response.text or "").strip()
        if not rewritten:
            raise LLMUnavailableError(
                "E_LLM_BAD_RESPONSE", "模型返回了空的改写结果，请重试"
            )

        hits = find_banned_hits(rewritten, list(view.document.banned.values()))
        notes: list[str] = [
            f"已按「{action_label(payload.action)}{' · ' + style_label if style_label else ''}」"
            "生成改写建议；改写结果不会自动改动正文，"
            "点击「替换选区」前请核对，应用时会先创建快照以便回滚。"
        ]
        if hits:
            notes.append("改写结果仍命中禁用词，应用前请人工核对。")

        return RewriteGenerateResult(
            chapterId=payload.chapterId,
            action=payload.action,
            text=rewritten,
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
            originalChars=len(selection),
            rewrittenChars=len(rewritten),
        )

    @staticmethod
    def _clean_selection(selection: str) -> str:
        text = selection or ""
        if not text.strip():
            raise BusinessRuleError("请先选中要改写的正文片段")
        if len(text) > MAX_SELECTION_CHARS:
            raise BusinessRuleError(
                f"单次选区改写最多支持 {MAX_SELECTION_CHARS} 字，请缩小选区后重试"
            )
        return text