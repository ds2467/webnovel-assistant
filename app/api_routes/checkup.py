"""B4: HTTP routes for the one-click deterministic chapter checkup."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request

from app.api_common import project_context, require_startup_token, success
from app.models import CheckupRequest


def register_checkup_routes(app: FastAPI) -> None:
    @app.post("/api/v1/projects/{project_id}/checkups")
    def run_chapter_checkup(
        project_id: str, payload: CheckupRequest, request: Request
    ):
        """Compute an advisory warn/fail report from the saved chapter text."""

        require_startup_token(request)
        context = project_context(request, project_id)
        report = request.app.state.checkup_service.run(context, payload.chapter_id)
        logging.getLogger("writing_workbench").info(
            "audit operation=manuscript_checkup project_id=%s chapter_id=%s verdict=%s "
            "pass=%d warn=%d fail=%d",
            context.project_id, report.chapter_id, report.verdict,
            report.counts.pass_count, report.counts.warn_count, report.counts.fail_count,
        )
        return success(report)


__all__ = ["register_checkup_routes"]
