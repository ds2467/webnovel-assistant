"""A11 candidate-draft generation, wired to A13/A14/A15 on the A9 base.

A draft never writes the manuscript. It assembles a bounded context (A14),
calls the single provider gateway (A13), runs the author's banned-term filter,
and stores the result as an ``source="ai"`` candidate through the same
CandidateService used by A9. Adoption and rollback therefore remain exactly the
same explicit, reversible operations the author already trusts.
"""

from __future__ import annotations


from app.domain.context import assemble_context, render_messages
from app.domain.creative_brief import compose_prompt_instruction
from app.domain.style import find_banned_hits
from app.llm_gateway import LLMCallContext, LLMRequest, ModelGateway
from app.models import (
    BusinessRuleError,
    CandidateCreateRequest,
    ContextPreview,
    DraftGenerateRequest,
    DraftGenerateResult,
    NotFoundError,
    ProjectContext,
    SettingEntryType,
)
from app.storage.bible_repository import BibleRepository
from app.storage.outline_repository import ChapterCardRepository
from app.storage.repositories import ChapterRepository
from app.storage.style_profile import StyleProfileRepository
from app.storage.summaries import SummaryRepository
from app.use_cases.candidates import CandidateService
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.memory import recall_memory_lines
from app.use_cases.reference import reference_kwargs
from app.use_cases.style_profile import StyleProfileService


class DraftService:
    """Generate a filtered AI candidate from library context, never from thin air."""

    def __init__(self, gateway: ModelGateway, candidates: CandidateService, styles: StyleProfileService):
        self._gateway = gateway
        self._candidates = candidates
        self._styles = styles
        self._chapters = ChapterRepository()
        self._cards = ChapterCardRepository()
        self._bible = BibleRepository()
        self._style_repo = StyleProfileRepository()
        self._summaries = SummaryRepository()
        self._executor = IdempotentExecutor()

    def preview(self, context: ProjectContext, chapter_id: str) -> ContextPreview:
        """Return exactly what would be sent, without calling any model."""

        chapter, card, names, chars, summaries, view = self._gather(context, chapter_id)
        return assemble_context(
            chapter=chapter, card=card,
            setting_names=names, character_names=chars,
            recent_summaries=summaries,
            samples=list(view.document.samples.values()),
            parameters=view.parameters,
            **reference_kwargs(context.root),
            memory_recall=recall_memory_lines(context, chapter_id),
        )

    def generate(
        self,
        context: ProjectContext,
        payload: DraftGenerateRequest,
        key: str,
    ) -> DraftGenerateResult:
        """Generate a candidate draft and store it off the manuscript.

        The whole paid flow (gateway call, ledger write, candidate creation) is
        idempotent on the request key: an exact retry returns the first result
        without calling the model again.
        """

        # Privacy gate: the author must opt in to sending this context each call.
        if not payload.consentSendContext:
            raise BusinessRuleError("需确认发送本次上下文后才能生成草稿")
        fingerprint = request_fingerprint(
            "draft-generate",
            {"chapterId": payload.chapterId, "payload": payload.model_dump(mode="json")},
        )
        return self._executor.execute(
            context.project_id, "draft-generate", key, fingerprint,
            lambda: self._generate(context, payload, key),
        )

    def _generate(
        self,
        context: ProjectContext,
        payload: DraftGenerateRequest,
        key: str,
    ) -> DraftGenerateResult:
        chapter, card, names, chars, summaries, view = self._gather(context, payload.chapterId)
        preview = assemble_context(
            chapter=chapter, card=card,
            setting_names=names, character_names=chars,
            recent_summaries=summaries,
            samples=list(view.document.samples.values()),
            parameters=view.parameters,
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
        messages = render_messages(
            preview, instruction, payload.maxChars, view.document.targets
        )
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=payload.temperature,
            max_tokens=max(256, payload.maxChars * 2),
            call=LLMCallContext(
                root=context.root, project_id=str(context.project_id),
                operation="draft", chapter_id=payload.chapterId,
            ),
        ))

        # Submit-time filter: banned terms are scanned and reported; the raw
        # generated text is never silently altered.
        banned = list(view.document.banned.values())
        hits = find_banned_hits(response.text, banned)

        title = f"AI 草稿 · {chapter.metadata.title}"[:200]
        candidate_view = self._candidates.create(
            context,
            payload.chapterId,
            CandidateCreateRequest(text=response.text, title=title, source="ai"),
            key,
            truncated=response.truncated,
        )

        notes = [view.readiness.note]
        if response.truncated:
            notes.append(
                "模型输出达到长度上限，本次草稿可能不完整；已标记为「可能被截断」，采纳时只能追加到末尾，请核对结尾后再使用。"
            )

        return DraftGenerateResult(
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
            truncated=response.truncated,
        )

    def _gather(self, context: ProjectContext, chapter_id: str):
        return gather_context(context, chapter_id, self._styles)


def recent_summaries(context: ProjectContext, chapter_id: str, limit: int = 5) -> list[str]:
    """Recent prior-chapter summaries in reverse reading order.

    Summary items are keyed by ``summary-{uuid5(kind:parent_id)}``; match by the
    recorded ``parent_id`` instead of guessing the synthetic key. Prior chapters
    are located by the repository's canonical list order (volume, order) so a
    new volume that restarts local chapter numbers still sees the previous
    volume's summaries.
    """

    doc = SummaryRepository().get(context.root)
    by_parent: dict[str, str] = {}
    for item in doc.items.values():
        if getattr(item, "text", ""):
            by_parent.setdefault(item.parent_id, str(item.text))
    chapters = ChapterRepository().list(context.root)
    index = next(
        (i for i, chapter in enumerate(chapters) if chapter.metadata.id == chapter_id),
        None,
    )
    if index is None:
        return []
    before = list(reversed(chapters[:index]))
    out: list[str] = []
    for prev in before[:limit]:
        text = by_parent.get(prev.metadata.id)
        if text:
            out.append(text)
    return out


def gather_context(context: ProjectContext, chapter_id: str, styles: StyleProfileService | None = None):
    """Load the shared A14 library inputs for one chapter (draft/continuation)."""

    record = ChapterRepository().get(context.root, chapter_id)
    try:
        card = ChapterCardRepository().get(context.root, chapter_id)
    except NotFoundError:
        card = None  # Chapter card is optional: drafts may start from a title alone.

    entries = BibleRepository().get(context.root).entries
    setting_names = [e.name for e in entries if e.type != SettingEntryType.CHARACTER][:40]
    character_names = [e.name for e in entries if e.type == SettingEntryType.CHARACTER][:40]
    if not character_names:
        character_names = list(record.metadata.characters)[:40]

    summaries = recent_summaries(context, record.metadata.id)
    view = (styles or StyleProfileService()).view(context)
    return record, card, setting_names, character_names, summaries, view
