"""Application workflows for the standalone creative idea scratchpad."""

from __future__ import annotations

import threading

from app.domain.creative_brief import (
    append_knowledge_cards,
    compose_brief_instruction,
    select_knowledge_cards,
)
from app.domain.creative_studio import (
    STUDIO_DEFAULT_COUNTS,
    STUDIO_KIND_LABELS,
    build_studio_context,
    build_studio_messages,
    has_studio_material,
    parse_studio_items,
)
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import (
    BusinessRuleError,
    ContextPreview,
    CreativeStudioDocument,
    CreativeStudioDraft,
    CreativeStudioGenerateRequest,
    CreativeStudioGenerateResult,
    CreativeStudioPreviewRequest,
)
from app.storage.creative_studio import CreativeStudioStore
from app.use_cases.book_analysis import STUDIO_SCOPE_ID
from app.use_cases.execution import IdempotentExecutor, request_fingerprint

_MAX_TOKENS = {
    "opening": 2600,
    "golden_finger": 2400,
    "names": 1400,
    "outline": 3800,
    "book_title": 1200,
    "book_synopsis": 2400,
    "detailed_outline": 2600,
}
_TEMPERATURE = {
    "opening": 0.95,
    "golden_finger": 0.95,
    "names": 0.9,
    "outline": 0.9,
    "book_title": 0.9,
    "book_synopsis": 0.9,
    "detailed_outline": 0.9,
}


class CreativeStudioService:
    """Free-form idea scratchpad that powers creative tools without a project."""

    def __init__(self, store: CreativeStudioStore, gateway: ModelGateway, library=None):
        self._store = store
        self._gateway = gateway
        self._library = library
        self._executor = IdempotentExecutor()
        self._lock = threading.RLock()

    @property
    def root(self):
        """App-data root that owns the studio draft and its AI cost ledger."""

        return self._store.root

    def get_document(self) -> CreativeStudioDocument:
        with self._lock:
            return self._store.get()

    def save_draft(self, draft: CreativeStudioDraft) -> CreativeStudioDocument:
        with self._lock:
            return self._store.save(draft)

    def preview(self, payload: CreativeStudioPreviewRequest) -> ContextPreview:
        base = build_studio_context(
            payload.draft,
            include_memo=payload.include_memo,
            reference_entry_ids=payload.reference_entry_ids,
        )
        cards = select_knowledge_cards(self._library, payload.knowledge_card_ids)
        return append_knowledge_cards(base, cards)

    def _preview(
        self,
        draft: CreativeStudioDraft,
        knowledge_card_ids: list[str],
        *,
        include_memo: bool | None = None,
        reference_entry_ids: list[str] | None = None,
    ) -> ContextPreview:
        base = build_studio_context(
            draft,
            include_memo=include_memo,
            reference_entry_ids=reference_entry_ids,
        )
        cards = select_knowledge_cards(self._library, knowledge_card_ids)
        return append_knowledge_cards(base, cards)

    def generate(
        self, payload: CreativeStudioGenerateRequest, key: str
    ) -> CreativeStudioGenerateResult:
        fingerprint = request_fingerprint(
            "creative-studio-generate", payload.model_dump(mode="json")
        )

        def apply() -> CreativeStudioGenerateResult:
            return self._generate(payload)

        return self._executor.execute(
            STUDIO_SCOPE_ID, "creative-studio-generate", key, fingerprint, apply
        )

    def _generate(
        self, payload: CreativeStudioGenerateRequest
    ) -> CreativeStudioGenerateResult:
        if not payload.consent_send_context:
            raise BusinessRuleError("需确认发送灵感草稿内容后才能生成")

        instruction = compose_brief_instruction(payload)
        has_material = has_studio_material(payload.draft)
        if not has_material and not instruction:
            raise BusinessRuleError(
                "灵感草稿还是空的，请先写下想法、大纲或设定，或填写具体要求后再生成"
            )

        preview = self._preview(
            payload.draft,
            payload.knowledge_card_ids,
            include_memo=payload.include_memo,
            reference_entry_ids=payload.reference_entry_ids,
        )
        count = payload.count or STUDIO_DEFAULT_COUNTS[payload.kind]
        messages = build_studio_messages(
            preview, kind=payload.kind, instruction=instruction, count=count
        )
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=_TEMPERATURE[payload.kind],
            max_tokens=_MAX_TOKENS[payload.kind],
            call=LLMCallContext(
                root=self._store.root,
                project_id="studio",
                operation="creative",
            ),
        ))

        if response.truncated:
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED", "模型输出达到长度上限，本次结果不完整；请减少条数或重试"
            )
        try:
            items = parse_studio_items(response.text, kind=payload.kind, count=count)
        except ValueError as exc:
            raise LLMUnavailableError(
                "E_LLM_BAD_RESPONSE", "模型返回的创意候选无法解析，请重试"
            ) from exc

        notes: list[str] = []
        if not has_material:
            notes.append("灵感草稿内容较少，结果主要依据具体要求和你的描述。")
        notes.append("结果只作独立灵感候选，不依附任何作品，也不会写入任何作品内容。")
        if payload.kind == "names":
            notes.append("可对照灵感设定的词条检查重名，再把满意的名字写入灵感设定。")
        elif payload.kind in {"book_title", "book_synopsis"}:
            notes.append("可一键采用为灵感草稿的工作书名或现有简介，或存为提示词。")
        elif payload.kind == "detailed_outline":
            notes.append("可将满意的细纲写入灵感草稿对应章节的纲要。")
        elif payload.kind == "outline":
            notes.append("可复制或写入灵感大纲编辑区，确认后再保存灵感草稿。")
        else:
            notes.append("可存为提示词，或追加到灵感草稿继续完善。")

        return CreativeStudioGenerateResult(
            kind=payload.kind,
            items=items,
            latency_ms=response.latency_ms,
            model=response.model,
            total_tokens=response.total_tokens,
            estimated_cost_cny=response.estimated_cost_cny,
            context_preview=preview,
            note=f"{STUDIO_KIND_LABELS[payload.kind]}：{' '.join(notes)}",
        )