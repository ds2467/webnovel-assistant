"""AI book metadata suggestions (titles / synopses); nothing is persisted."""

from __future__ import annotations

from app.domain.creative_brief import (
    brief_preview_with_cards,
    compose_brief_instruction,
    select_knowledge_cards,
    select_reference_entries,
    append_knowledge_cards,
)
from app.domain.book_meta import (
    DEFAULT_SYNOPSIS_COUNT,
    DEFAULT_TITLE_COUNT,
    assemble_book_meta_context,
    build_book_meta_messages,
    outline_to_text,
    parse_book_meta_items,
)
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import (
    BookMetaGenerateRequest,
    BookMetaGenerateResult,
    BusinessRuleError,
    ContextPreview,
    ProjectContext,
)
from app.storage.bible_repository import BibleRepository
from app.storage.memo_repository import MemoRepository
from app.storage.outline_repository import OutlineRepository
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.projects import ProjectService
from app.use_cases.reference import render_character_library, render_glossary


class BookMetaService:
    """Read outline + settings, ask the model for title / synopsis candidates."""

    def __init__(self, gateway: ModelGateway, projects: ProjectService, library=None):
        self._gateway = gateway
        self._projects = projects
        self._library = library
        self._outline = OutlineRepository()
        self._bible = BibleRepository()
        self._executor = IdempotentExecutor()

    def preview(
        self,
        context: ProjectContext,
        knowledge_card_ids: list[str] | None = None,
        include_memo: bool | None = None,
        reference_entry_ids: list[str] | None = None,
    ) -> ContextPreview:
        config = self._projects.config_for(context.project_id)
        outline_text = outline_to_text(self._outline.get(context.root))
        all_settings = list(self._bible.get(context.root).entries)
        settings = select_reference_entries(all_settings, reference_entry_ids)
        memo = ""
        if include_memo is not False:
            memo = MemoRepository().read(context.root).content.strip()
        base = assemble_book_meta_context(
            name=config.name,
            description=config.description,
            tags=list(config.tags),
            platform=getattr(config.platform, "value", str(config.platform)),
            target_words=config.target_words,
            outline_text=outline_text,
            settings=settings,
            memo=memo,
            character_library=render_character_library(settings),
            glossary=render_glossary(settings),
        )
        if knowledge_card_ids:
            cards = select_knowledge_cards(self._library, knowledge_card_ids)
            return append_knowledge_cards(base, cards)
        return base

    def generate(
        self, context: ProjectContext, payload: BookMetaGenerateRequest, key: str
    ) -> BookMetaGenerateResult:
        fingerprint = request_fingerprint(
            "book-meta-generate",
            {"kind": payload.kind, "payload": payload.model_dump(mode="json")},
        )
        return self._executor.execute(
            context.project_id,
            "book-meta-generate",
            key,
            fingerprint,
            lambda: self._generate(context, payload),
        )

    def _generate(
        self, context: ProjectContext, payload: BookMetaGenerateRequest
    ) -> BookMetaGenerateResult:
        if not payload.consentSendContext:
            raise BusinessRuleError("需确认发送作品设定与大纲后才能生成")

        preview = brief_preview_with_cards(
            self.preview(
                context,
                include_memo=payload.include_memo,
                reference_entry_ids=payload.reference_entry_ids,
            ),
            payload,
            self._library,
        )
        instruction = compose_brief_instruction(payload)
        blocks = {block.key: block for block in preview.blocks}
        has_outline = "outline" in blocks and not blocks["outline"].text.startswith("（暂无")
        has_settings = "settings" in blocks and bool(blocks["settings"].text.strip())
        has_material = has_outline or has_settings
        if not has_material and not instruction:
            raise BusinessRuleError("作品还没有大纲与设定，请先补充大纲或设定，或填写附加要求后再生成")

        count = payload.count or (
            DEFAULT_TITLE_COUNT if payload.kind == "title" else DEFAULT_SYNOPSIS_COUNT
        )
        messages = build_book_meta_messages(
            preview, kind=payload.kind, instruction=instruction, count=count
        )
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=0.9,
            max_tokens=1200 if payload.kind == "title" else 2400,
            call=LLMCallContext(
                root=context.root,
                project_id=str(context.project_id),
                operation="book_meta",
            ),
        ))

        if response.truncated:
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED", "模型输出达到长度上限，本次结果不完整；请减少条数或重试"
            )
        try:
            items = parse_book_meta_items(response.text, kind=payload.kind, count=count)
        except ValueError as exc:
            raise LLMUnavailableError(
                "E_LLM_BAD_RESPONSE", "模型返回的书名/简介无法解析，请重试"
            ) from exc

        notes: list[str] = []
        if not has_material:
            notes.append("作品大纲与设定较少，结果主要依据作品现状与附加要求。")
        notes.append("生成结果只作候选建议，点击「采用」后才会写入作品信息。")

        return BookMetaGenerateResult(
            kind=payload.kind,
            items=items,
            latencyMs=response.latency_ms,
            model=response.model,
            totalTokens=response.total_tokens,
            estimatedCostCny=response.estimated_cost_cny,
            contextPreview=preview,
            note=" ".join(notes),
        )