"""Creative toolbox workflows: golden opening / golden finger / name generator."""

from __future__ import annotations

from app.domain.creative import (
    DEFAULT_COUNTS,
    KIND_LABELS,
    build_creative_messages,
    parse_creative_items,
)
from app.domain.creative_brief import (
    brief_preview_with_cards,
    compose_brief_instruction,
)
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import (
    BusinessRuleError,
    ContextPreview,
    CreativeGenerateRequest,
    CreativeGenerateResult,
    ProjectContext,
)
from app.use_cases.book_meta import BookMetaService
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.projects import ProjectService


class CreativeService:
    """Advisory creative tools grounded in the current book's outline/settings."""

    def __init__(self, gateway: ModelGateway, projects: ProjectService, library=None):
        self._gateway = gateway
        self._library = library
        self._meta = BookMetaService(gateway, projects, library=library)
        self._executor = IdempotentExecutor()

    def preview(
        self,
        context: ProjectContext,
        knowledge_card_ids: list[str] | None = None,
        include_memo: bool | None = None,
        reference_entry_ids: list[str] | None = None,
    ) -> ContextPreview:
        return self._meta.preview(
            context, knowledge_card_ids,
            include_memo=include_memo, reference_entry_ids=reference_entry_ids,
        )

    def generate(
        self, context: ProjectContext, payload: CreativeGenerateRequest, key: str
    ) -> CreativeGenerateResult:
        fingerprint = request_fingerprint(
            "creative-generate",
            {"kind": payload.kind, "payload": payload.model_dump(mode="json")},
        )
        return self._executor.execute(
            context.project_id,
            "creative-generate",
            key,
            fingerprint,
            lambda: self._generate(context, payload),
        )

    def _generate(
        self, context: ProjectContext, payload: CreativeGenerateRequest
    ) -> CreativeGenerateResult:
        if not payload.consent_send_context:
            raise BusinessRuleError("需确认发送作品设定与大纲后才能生成创意候选")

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
            raise BusinessRuleError(
                "作品还没有大纲与设定，请先补充大纲或设定，或填写具体要求后再生成"
            )

        count = payload.count or DEFAULT_COUNTS[payload.kind]
        messages = build_creative_messages(
            preview, kind=payload.kind, instruction=instruction, count=count
        )
        max_tokens = {
            "opening": 2600, "golden_finger": 2400, "names": 1400, "outline": 3800,
        }[payload.kind]
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=0.9 if payload.kind in {"names", "outline"} else 0.95,
            max_tokens=max_tokens,
            call=LLMCallContext(
                root=context.root,
                project_id=str(context.project_id),
                operation="creative",
            ),
        ))

        if response.truncated:
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED", "模型输出达到长度上限，本次结果不完整；请减少条数或重试"
            )
        try:
            items = parse_creative_items(response.text, kind=payload.kind, count=count)
        except ValueError as exc:
            raise LLMUnavailableError(
                "E_LLM_BAD_RESPONSE", "模型返回的创意候选无法解析，请重试"
            ) from exc

        notes: list[str] = []
        if not has_material:
            notes.append("作品大纲与设定较少，结果主要依据作品现状与具体要求。")
        if payload.kind == "names":
            notes.append("可对单个名字查重，确认不与现有设定重名后再写入角色库或词条库。")
        elif payload.kind == "opening":
            notes.append("开篇候选只作参考，不会写入正文；可存为素材或复制后到写作台使用。")
        elif payload.kind == "outline":
            notes.append("大纲候选只作规划参考，不会自动覆盖现有大纲；可复制或应用到编辑区后再保存。")
        else:
            notes.append("金手指方案只作参考，采用前请核对与现有设定是否冲突。")
        return CreativeGenerateResult(
            kind=payload.kind,
            items=items,
            latency_ms=response.latency_ms,
            model=response.model,
            total_tokens=response.total_tokens,
            estimated_cost_cny=response.estimated_cost_cny,
            context_preview=preview,
            note=f"{KIND_LABELS[payload.kind]}：{' '.join(notes)}",
        )