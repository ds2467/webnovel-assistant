"""Local proxy routes for the central AI service (client mode only)."""

from __future__ import annotations

from fastapi import FastAPI, Request

from app.api_common import require_startup_token, require_write, success
from app.contracts.central_models import (
    AiChannelSelectRequest,
    AiChannelSelectView,
    ModelRequestCreateRequest,
)
from app.models import BusinessRuleError


def _service(request: Request):
    service = getattr(request.app.state, "client_session_service", None)
    if service is None:
        raise BusinessRuleError("当前为个人单机模式，无需申请 AI 服务")
    return service


def register_ai_service_routes(app: FastAPI) -> None:
    @app.get("/api/v1/ai/service")
    def get_ai_service(request: Request):
        require_startup_token(request)
        service = _service(request)
        return success(service.model_mine())

    @app.get("/api/v1/ai/service/channel")
    def get_ai_service_channel(request: Request):
        require_startup_token(request)
        service = _service(request)
        return success(AiChannelSelectView(channel_id=service.preferred_channel_id()))

    @app.put("/api/v1/ai/service/channel")
    def set_ai_service_channel(payload: AiChannelSelectRequest, request: Request):
        require_write(request)
        service = _service(request)
        return success(
            AiChannelSelectView(
                channel_id=service.set_preferred_channel_id(payload.channel_id)
            )
        )

    @app.post("/api/v1/ai/service/request")
    def request_ai_service(payload: ModelRequestCreateRequest, request: Request):
        require_write(request)
        service = _service(request)
        return success(service.request_model(payload.channel_id))


__all__ = ["register_ai_service_routes"]