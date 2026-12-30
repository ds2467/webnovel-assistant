"""Client-mode delegate that routes AI calls through the central gateway."""

from __future__ import annotations

import logging

from app.llm_gateway import (
    LLMRequest,
    LLMResponse,
    LLMUnavailableError,
)
from app.models import AuthenticationError, WorkbenchError
from app.use_cases.client_auth import ClientSessionService

logger = logging.getLogger("writing_workbench")


class CentralGatewayClient:
    """Adapt local ``ModelGateway`` calls to ``/api/central/ai/generate``."""

    def __init__(self, session_service: ClientSessionService):
        self._sessions = session_service

    def config_view(self) -> dict:
        try:
            mine = self._sessions.model_mine()
        except WorkbenchError:
            return {
                "provider": "central",
                "baseUrl": "",
                "model": "中心 AI 服务",
                "keyConfigured": True,
                "keyLabel": "中心共享通道（暂不可用）",
                "profiles": [],
                "activeProfileId": self._sessions.preferred_channel_id(),
                "central": None,
            }
        channels = mine.get("channels")
        if not isinstance(channels, list):
            channels = []
        active = [
            item for item in channels
            if isinstance(item, dict)
            and item.get("status") == "active"
            and item.get("channelActive", True)
        ]
        preferred = self._sessions.preferred_channel_id()
        current = next(
            (
                item for item in active
                if preferred and str(item.get("channelId") or "") == preferred
            ),
            None,
        )
        if current is None and active:
            current = active[0]
        active_id = str(current.get("channelId") or "") if current else ""
        pending = [
            item for item in channels
            if isinstance(item, dict) and item.get("status") == "pending"
        ]
        if active and current is not None:
            label = f"已开通 {len(active)} 个模型"
            model = str(current.get("model") or "中心 AI 模型")
        elif pending:
            label = f"{len(pending)} 个模型申请待审批"
            model = "等待管理员审批"
        else:
            label = "未开通 AI 模型"
            model = "未开通模型"
        central = {
            "activeCount": int(mine.get("activeCount") or 0),
            "pendingCount": int(mine.get("pendingCount") or 0),
            "totalMonthCalls": int(mine.get("totalMonthCalls") or 0),
            "totalMonthTokens": int(mine.get("totalMonthTokens") or 0),
            "totalMonthCost": float(mine.get("totalMonthCost") or 0.0),
            "channels": channels,
        }
        return {
            "provider": "central",
            "baseUrl": "",
            "model": model,
            "keyConfigured": True,
            "keyLabel": label,
            "profiles": [],
            "activeProfileId": active_id,
            "central": central,
        }

    def _payload(self, request: LLMRequest) -> dict:
        payload = {
            "messages": [
                {"role": str(message.get("role", "user")), "content": str(message.get("content", ""))}
                for message in request.messages
            ],
            "temperature": request.temperature,
            "maxTokens": request.max_tokens,
            "operation": str(request.call.operation) if request.call is not None else "",
        }
        preferred = self._sessions.preferred_channel_id()
        if preferred:
            payload["channelId"] = preferred
        return payload

    @staticmethod
    def _translate(exc: WorkbenchError) -> Exception:
        if exc.code.startswith("E_LLM_"):
            return LLMUnavailableError(exc.code, str(exc))
        if exc.status_code == 401:
            return AuthenticationError(str(exc))
        if exc.__class__ is WorkbenchError:
            return exc
        return WorkbenchError(exc.code, str(exc), exc.status_code)

    @staticmethod
    def _response_from(data) -> LLMResponse:
        if not isinstance(data, dict):
            raise LLMUnavailableError("E_LLM_BAD_RESPONSE", "中心 AI 服务返回了无法识别的响应")
        text = data.get("text")
        if not isinstance(text, str) or not text.strip():
            raise LLMUnavailableError("E_LLM_EMPTY", "模型返回空内容")
        prompt_tokens = int(data.get("promptTokens") or 0)
        completion_tokens = int(data.get("completionTokens") or 0)
        total_tokens = int(data.get("totalTokens") or (prompt_tokens + completion_tokens))
        return LLMResponse(
            text=text,
            model=str(data.get("model") or ""),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=int(data.get("latencyMs") or 0),
            attempts=int(data.get("attempts") or 1),
            estimated_cost_cny=float(data.get("estimatedCostCny") or 0.0),
            usage_reported=bool(data.get("usageReported", True)),
            truncated=bool(data.get("truncated", False)),
            finish_reason=str(data.get("finishReason") or ""),
        )

    def generate(self, request: LLMRequest) -> LLMResponse:
        payload = self._payload(request)
        try:
            data = self._sessions.ai_generate(
                payload, idempotency_key=request.idempotency_key
            )
        except WorkbenchError as exc:
            raise self._translate(exc) from exc
        return self._response_from(data)

    def generate_stream(self, request: LLMRequest, sink) -> LLMResponse:
        """Stream through the central SSE gateway, forwarding each delta."""

        payload = self._payload(request)
        try:
            data = self._sessions.ai_generate_stream(
                payload, sink, idempotency_key=request.idempotency_key
            )
        except WorkbenchError as exc:
            raise self._translate(exc) from exc
        return self._response_from(data)


__all__ = ["CentralGatewayClient"]