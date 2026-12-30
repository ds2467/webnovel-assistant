"""A11 extension: AI continuation from the open chapter's ending excerpt.

Continuation differs from a blank-chapter draft in exactly one way: it carries a
bounded tail of the manuscript (opt-in per call, visible in the context preview,
flagged by ``containsManuscript``). The result still travels through the same A9
base — stored as an ``source="ai"`` candidate, never written to the manuscript
until the author adopts it (with "追加到末尾" to splice a continuation).
"""

from __future__ import annotations

from app.domain.context import assemble_context, render_continue_messages
from app.domain.creative_brief import compose_prompt_instruction
from app.domain.style import find_banned_hits
from app.llm_gateway import LLMCallContext, LLMRequest, ModelGateway
from app.models import (
    BusinessRuleError,
    CandidateCreateRequest,
    ContextPreview,
    ContinueGenerateRequest,
    ContinueGenerateResult,
    ProjectContext,
)
from app.use_cases.candidates import CandidateService
from app.use_cases.draft import gather_context
from app.use_cases.memory import recall_memory_lines
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.reference import reference_kwargs
from app.use_cases.style_profile import StyleProfileService


def manuscript_tail(body: str, tail_chars: int) -> str:
    """Return the bounded ending excerpt that will be sent for continuation."""

    if tail_chars <= 0:
        return ""
    text = (body or "").rstrip()
    return text[-tail_chars:] if len(text) > tail_chars else text


class ContinueService:
    """Generate a continuation candidate from the chapter tail plus library context."""

    def __init__(self, gateway: ModelGateway, candidates: CandidateService, styles: StyleProfileService):
        self._gateway = gateway
        self._candidates = candidates
        self._styles = styles
        self._executor = IdempotentExecutor()

    def preview(self, context: ProjectContext, chapter_id: str, tail_chars: int = 1200) -> ContextPreview:
        """Show exactly what would be sent, including the manuscript tail."""

        record, card, names, chars, summaries, view = gather_context(context, chapter_id, self._styles)
        tail = manuscript_tail(record.body, tail_chars)
        return assemble_context(
            chapter=record, card=card,
            setting_names=names, character_names=chars,
            recent_summaries=summaries,
            samples=list(view.document.samples.values()),
            parameters=view.parameters,
            manuscript_excerpt=tail,
            **reference_kwargs(context.root),
            memory_recall=recall_memory_lines(context, chapter_id),
        )

    def generate(
        self,
        context: ProjectContext,
        payload: ContinueGenerateRequest,
        key: str,
    ) -> ContinueGenerateResult:
        """Generate a continuation candidate; the manuscript stays untouched.

        The whole paid flow (gateway call, ledger write, candidate creation) is
        idempotent on the request key: an exact retry returns the first result
        without calling the model again.
        """

        if not payload.consentSendContext:
            raise BusinessRuleError("需确认发送本次上下文后才能生成续写草稿")
        fingerprint = request_fingerprint(
            "continue-generate",
            {"chapterId": payload.chapterId, "payload": payload.model_dump(mode="json")},
        )
        return self._executor.execute(
            context.project_id, "continue-generate", key, fingerprint,
            lambda: self._generate(context, payload, key),
        )

    def _generate(
        self,
        context: ProjectContext,
        payload: ContinueGenerateRequest,
        key: str,
    ) -> ContinueGenerateResult:
        record, card, names, chars, summaries, view = gather_context(
            context, payload.chapterId, self._styles
        )
        tail = manuscript_tail(record.body, payload.tailChars)
        preview = assemble_context(
            chapter=record, card=card,
            setting_names=names, character_names=chars,
            recent_summaries=summaries,
            samples=list(view.document.samples.values()),
            parameters=view.parameters,
            manuscript_excerpt=tail,
            **reference_kwargs(context.root),
            memory_recall=recall_memory_lines(
                context, payload.chapterId, payload.instruction,
            ),
        )
        if not preview.blocks:
            raise BusinessRuleError("上下文为空，请先补充本章大纲或设定")

        instruction = compose_prompt_instruction(
            payload.instruction, payload.template_title, payload.template_content
        )
        messages = render_continue_messages(
            preview, instruction, payload.maxChars, view.document.targets
        )
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=payload.temperature,
            max_tokens=max(256, payload.maxChars * 2),
            call=LLMCallContext(
                root=context.root, project_id=str(context.project_id),
                operation="continue", chapter_id=payload.chapterId,
            ),
        ))

        # Submit-time filter: banned terms are scanned and reported, never rewritten.
        banned = list(view.document.banned.values())
        hits = find_banned_hits(response.text, banned)

        title = f"AI 续写 · {record.metadata.title}"[:200]
        candidate_view = self._candidates.create(
            context,
            payload.chapterId,
            CandidateCreateRequest(text=response.text, title=title, source="ai"),
            key,
            truncated=response.truncated,
        )

        tail_sent = len(tail) if any(b.key == "manuscript_tail" for b in preview.blocks) else 0
        notes = [view.readiness.note]
        if tail_sent:
            notes.append("采纳时选「追加到末尾」即可把续写接在正文结尾；采纳前正文不变。")
        else:
            notes.append("未携带正文节选，本次按章卡与设定续写；采纳时请核对衔接位置。")
        if response.truncated:
            notes.append(
                "模型输出达到长度上限，本次续写可能不完整；已标记为「可能被截断」，采纳时只能追加到末尾，请核对结尾后再使用。"
            )

        return ContinueGenerateResult(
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
            readinessLevel=view.readiness.level,
            note=" ".join(note for note in notes if note),
            tailCharsSent=tail_sent,
            truncated=response.truncated,
        )
