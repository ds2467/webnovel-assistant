"""Minimal S0 HTTP API with local authentication and safe error responses.

Route handlers are grouped by domain under :mod:`app.api_routes`; this module
keeps the public helpers and error handlers that callers import from
``app.api``.
"""

from __future__ import annotations

import logging
from typing import Literal  # noqa: F401  (kept for backwards-compatible imports)

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette import status
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api_common import (  # noqa: F401
    EmptyRequest,
    _chapter_view,
    _require_loopback_origin,
    _serialize,
    parse_project_id,
    project_context,
    require_bootstrap_token,
    require_bootstrap_write,
    require_client_user,
    require_startup_token,
    require_write,
    required_header,
    success,
)
from app.api_routes.checkup import register_checkup_routes
from app.api_routes.library import register_library_routes
from app.api_routes.memory import register_memory_routes
from app.api_routes.projects import register_project_routes
from app.api_routes.settings import register_settings_routes
from app.api_routes.sync import register_sync_routes
from app.api_routes.writing import register_writing_routes
from app.models import WorkbenchError


def register_routes(app: FastAPI) -> None:
    """Register the domain route groups in their historical order."""

    register_project_routes(app)
    register_writing_routes(app)
    register_settings_routes(app)
    register_library_routes(app)
    register_memory_routes(app)
    register_sync_routes(app)
    register_checkup_routes(app)


def error_response(code: str, message: str, status_code: int) -> JSONResponse:
    """Build a sanitized error response using the shared API envelope."""

    return JSONResponse(
        status_code=status_code,
        content={"code": code, "message": message, "data": None},
    )


def register_error_handlers(app: FastAPI) -> None:
    """Map internal failures to stable, sanitized API errors."""

    @app.exception_handler(WorkbenchError)
    def handle_workbench_error(request: Request, exc: WorkbenchError):
        return error_response(exc.code, str(exc), exc.status_code)

    @app.exception_handler(RequestValidationError)
    def handle_validation_error(request: Request, exc: RequestValidationError):
        return error_response("VALIDATION_FAILED", "Invalid request", 400)

    @app.exception_handler(StarletteHTTPException)
    def handle_http_error(request: Request, exc: StarletteHTTPException):
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            return error_response("RESOURCE_NOT_FOUND", "Resource not found", exc.status_code)
        return error_response("HTTP_ERROR", "Request failed", exc.status_code)

    @app.exception_handler(Exception)
    def handle_unexpected_error(request: Request, exc: Exception):
        # Log the full traceback locally for diagnosis; the response stays
        # sanitized so no internal paths or stack details reach the client.
        logging.getLogger("writing_workbench").exception(
            "unexpected error on %s %s", request.method, request.url.path,
            exc_info=exc,
        )
        return error_response(
            "INTERNAL_ERROR", "Internal server error", status.HTTP_500_INTERNAL_SERVER_ERROR
        )
