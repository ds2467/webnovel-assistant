"""B3 routes: per-chapter incremental sync, status and conflict resolution."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request

from app.api_common import (
    project_context,
    require_startup_token,
    require_write,
    required_header,
    success,
)
from app.models import *  # noqa: F401,F403


logger = logging.getLogger("writing_workbench")


def register_sync_routes(app: FastAPI) -> None:
    @app.get("/api/v1/projects/{project_id}/sync")
    def get_sync_status(project_id: str, request: Request):
        """Read-only sync overview: configured folder, counts and open conflicts."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.chapter_sync_service.status(context))

    @app.post("/api/v1/projects/{project_id}/sync/run")
    def run_chapter_sync(
        project_id: str, payload: SyncRunRequest, request: Request
    ):
        """Exchange changed chapters with the sync folder (dry-run supported)."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.chapter_sync_service.run(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logger.info(
            "audit operation=sync_run project_id=%s dry_run=%s pushed=%d pulled=%d "
            "merged=%d in_sync=%d conflicts=%d skipped=%d",
            context.project_id, payload.dry_run, result.summary.pushed,
            result.summary.pulled, result.summary.merged, result.summary.in_sync,
            result.summary.conflicts, result.summary.skipped,
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/sync/conflicts/{conflict_id}/resolve")
    def resolve_sync_conflict(
        project_id: str,
        conflict_id: str,
        payload: SyncConflictResolveRequest,
        request: Request,
    ):
        """Apply the confirmed choice for a sync conflict; both old copies stay kept."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.chapter_sync_service.resolve(
            context,
            conflict_id,
            payload,
            required_header(request, "Idempotency-Key"),
        )
        logger.info(
            "audit operation=sync_conflict_resolve project_id=%s conflict_id=%s "
            "chapter_id=%s status=%s",
            context.project_id, conflict_id, result.conflict.chapter_id,
            result.conflict.status,
        )
        return success(result)
