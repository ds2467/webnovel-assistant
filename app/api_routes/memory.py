"""Long-form memory 2.0 routes: ledger, extraction, canon adoption and recall."""

from __future__ import annotations

import logging

from fastapi import BackgroundTasks, FastAPI, Query, Request

from app.api_common import (
    project_context,
    require_startup_token,
    require_write,
    required_header,
    success,
)
from app.models import *  # noqa: F401,F403
from app.streaming import sse_generation
from app.user_context import get_current_user_id, reset_current_user_id, set_current_user_id


logger = logging.getLogger("writing_workbench")


def schedule_auto_memory(
    background_tasks: BackgroundTasks | None,
    request: Request,
    context,
    chapter_id: str | None,
    source: str,
) -> None:
    """Queue best-effort memory extraction after a save/adopt when opted in.

    Auto extraction is strictly additive: when the standing switch is off, the
    gateway is unconfigured, or the model fails, the chapter save already
    succeeded and the background task only logs a warning.
    """

    if background_tasks is None or not chapter_id:
        return
    service = getattr(request.app.state, "memory_service", None)
    if service is None:
        return
    try:
        if not service.should_auto_extract(context):
            return
    except Exception as exc:  # noqa: BLE001 - never break the primary write
        logger.debug("auto memory precheck skipped error=%s", type(exc).__name__)
        return
    user_id = get_current_user_id()
    background_tasks.add_task(
        _run_auto_memory, service, context, chapter_id, source, user_id
    )


def _run_auto_memory(service, context, chapter_id: str, source: str, user_id: str | None) -> None:
    token = set_current_user_id(user_id)
    try:
        service.auto_extract(context, chapter_id, source=source)
    except Exception as exc:  # noqa: BLE001 - background extraction must stay best effort
        logger.warning(
            "auto memory extraction skipped chapter_id=%s error=%s",
            chapter_id, type(exc).__name__,
        )
    finally:
        reset_current_user_id(token)


def register_memory_routes(app: FastAPI) -> None:
    @app.get("/api/v1/projects/{project_id}/memory")
    def get_memory(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.memory_service.view(context))

    @app.put("/api/v1/projects/{project_id}/memory/settings")
    def update_memory_settings(
        project_id: str, payload: MemorySettingsUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.memory_service.update_settings(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.get("/api/v1/projects/{project_id}/memory/extraction-preview")
    def memory_extraction_preview(
        project_id: str,
        request: Request,
        chapter_id: str = Query(alias="chapterId", pattern=r"^c-[0-9]+$"),
    ):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(
            request.app.state.memory_service.extraction_preview(context, chapter_id)
        )

    @app.post("/api/v1/projects/{project_id}/memory/extractions")
    def extract_memory(project_id: str, payload: MemoryExtractRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.memory_service.extract(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logger.info(
            "audit operation=memory_extract project_id=%s chapter_id=%s added=%d replaced=%d tokens=%d",
            context.project_id, payload.chapter_id, result.added, result.replaced,
            result.total_tokens,
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/memory/extractions/stream")
    def extract_memory_stream(
        project_id: str, payload: MemoryExtractRequest, request: Request
    ):
        """SSE twin of extraction so the UI can show live output progress."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.memory_service

        def run():
            result = service.extract(context, payload, key)
            logger.info(
                "audit operation=memory_extract project_id=%s chapter_id=%s added=%d tokens=%d",
                context.project_id, payload.chapter_id, result.added, result.total_tokens,
            )
            return result

        return sse_generation(run)

    @app.post("/api/v1/projects/{project_id}/memory/items/{item_id}/confirm")
    def confirm_memory_item(
        project_id: str,
        item_id: str,
        payload: MemoryItemConfirmRequest,
        request: Request,
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.memory_service.confirm(
            context, item_id, payload, required_header(request, "Idempotency-Key")
        )
        logger.info(
            "audit operation=memory_confirm project_id=%s item_id=%s adopted_id=%s",
            context.project_id, item_id, result.adopted_id,
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/memory/items/{item_id}/dismiss")
    def dismiss_memory_item(
        project_id: str,
        item_id: str,
        payload: MemoryItemDismissRequest,
        request: Request,
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.memory_service.dismiss(
            context, item_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/memory/recall")
    def recall_memory(project_id: str, payload: MemoryRecallRequest, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.memory_service.recall(context, payload))
