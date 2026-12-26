"""AI 生成「写作技能包」预览：一段需求 -> 提示词模板 + 知识卡（不直接落库）。"""

from __future__ import annotations

import threading
from uuid import UUID

from app.domain.skill_pack_ai import build_skill_messages, parse_skill_package
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import BusinessRuleError, SkillGenerateRequest, SkillGenerateResult
from app.storage.local_library import LocalLibraryStore
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.marketplace import MarketplaceService

SKILL_STUDIO_SCOPE_ID = UUID("6d3f2a4c-1b7e-4f6d-9c2a-8e5b7d9f0a11")
_SKILL_TEMPERATURE = 0.7
_SKILL_MAX_TOKENS = 3200


class SkillStudioService:
    """把作者的技能需求交给模型，生成可预览、可编辑、可保存的技能包草稿。"""

    def __init__(
        self,
        store: LocalLibraryStore,
        marketplace: MarketplaceService,
        gateway: ModelGateway,
    ):
        self._store = store
        self._marketplace = marketplace
        self._gateway = gateway
        self._executor = IdempotentExecutor()
        self._lock = threading.RLock()

    @property
    def root(self):
        """素材库根目录：技能包预览的调用记在账号级成本台账上。"""

        return self._store.root

    def generate(self, payload: SkillGenerateRequest, key: str) -> SkillGenerateResult:
        fingerprint = request_fingerprint(
            "skill-pack-generate", payload.model_dump(mode="json")
        )

        def apply() -> SkillGenerateResult:
            return self._generate(payload)

        return self._executor.execute(
            SKILL_STUDIO_SCOPE_ID, "skill-pack-generate", key, fingerprint, apply
        )

    def _generate(self, payload: SkillGenerateRequest) -> SkillGenerateResult:
        idea = payload.idea.strip()
        if not idea:
            raise BusinessRuleError("请先写下你想要的技能描述")
        messages = build_skill_messages(idea)
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=_SKILL_TEMPERATURE,
            max_tokens=_SKILL_MAX_TOKENS,
            call=LLMCallContext(
                root=self.root,
                project_id="library",
                operation="skill_pack",
            ),
        ))
        if response.truncated:
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED", "模型输出达到长度上限，本次结果不完整；请精简描述后重试"
            )
        with self._lock:
            view = self._marketplace.list_view()
            taken_ids = {pack.id for pack in view.packs}
            taken_names = {pack.name for pack in view.packs}
        try:
            package = parse_skill_package(
                response.text, idea=idea, taken_ids=taken_ids, taken_names=taken_names
            )
        except ValueError as exc:
            raise LLMUnavailableError(
                "E_LLM_BAD_RESPONSE", "模型返回的技能包无法解析，请重试"
            ) from exc
        return SkillGenerateResult(
            package=package,
            model=response.model,
            latency_ms=response.latency_ms,
            total_tokens=response.total_tokens,
            estimated_cost_cny=response.estimated_cost_cny,
            note="这是预览，还没有保存；确认或修改后再点「保存并安装」，才会写入素材库。",
        )


__all__ = ["SKILL_STUDIO_SCOPE_ID", "SkillStudioService"]