"""Minimal S0 HTTP API with local authentication and safe error responses."""

import hmac
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from starlette import status
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.models import (
    AuthenticationError,
    BackupLookupRequest,
    BackupRequest,
    BackupRestoreRequest,
    ChapterCardUpsertRequest,
    ChapterCreateRequest,
    ChapterRecord,
    ConfirmationRequest,
    EditBatch,
    ExportRequest,
    GrantIssueRequest,
    GrantKind,
    GrantToken,
    HealthReport,
    OutlineUpdateRequest,
    ProjectCreateRequest,
    RollbackRequest,
    SettingEntryCreateRequest,
    SettingEntryDeleteRequest,
    SettingEntryUpdateRequest,
    SnapshotRequest,
    WorkbenchError,
)


class EmptyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", alias_generator=to_camel)


def success(data, status_code: int = 200) -> JSONResponse:
    """Wrap non-streaming responses in the shared API envelope."""

    return JSONResponse(
        status_code=status_code,
        content={"code": 0, "message": "success", "data": _serialize(data)},
    )


def _serialize(data):
    if hasattr(data, "model_dump"):
        return data.model_dump(mode="json", by_alias=True)
    if isinstance(data, list):
        return [_serialize(item) for item in data]
    if isinstance(data, dict):
        return {key: _serialize(value) for key, value in data.items()}
    return data


def require_startup_token(request: Request) -> None:
    """Require an unlogged bearer token and a loopback Host/Origin."""

    _require_loopback_origin(request)
    expected = request.app.state.startup_token
    authorization = request.headers.get("Authorization", "")
    supplied = authorization.removeprefix("Bearer ")
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise AuthenticationError()


def require_write(request: Request) -> None:
    """Require startup and CSRF credentials for every write operation."""

    require_startup_token(request)
    expected = request.app.state.csrf_token
    supplied = request.headers.get("X-CSRF-Token", "")
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise AuthenticationError("CSRF validation failed")


def parse_project_id(value: str) -> UUID:
    """Parse a path project ID without leaking parser details."""

    try:
        return UUID(value)
    except ValueError as exc:
        raise WorkbenchError("VALIDATION_FAILED", "Invalid project ID", 400) from exc


def project_context(request: Request, project_id: str):
    """Bind the route project, page token, and server-side project context."""

    token = request.headers.get("X-Page-Token", "")
    return request.app.state.project_service.context_for(parse_project_id(project_id), token)


def required_header(request: Request, name: str) -> str:
    """Require a non-empty protocol header without logging its value."""

    value = request.headers.get(name, "")
    if not value:
        raise WorkbenchError("VALIDATION_FAILED", f"Missing required header: {name}", 400)
    return value


def register_routes(app: FastAPI) -> None:
    """Register only the currently implemented S0 routes."""

    @app.post("/api/v1/projects", status_code=201)
    def create_project(payload: ProjectCreateRequest, request: Request):
        require_write(request)
        project = request.app.state.project_service.create_or_open(
            payload.root,
            payload.name,
            payload.platform,
        )
        return success(project, 201)

    @app.post("/api/v1/projects/{project_id}/sessions", status_code=201)
    def open_session(project_id: str, request: Request):
        require_write(request)
        session = request.app.state.workspace_service.open_session(
            parse_project_id(project_id),
            request.app.state.csrf_token,
        )
        return success(session, 201)

    @app.post("/api/v1/projects/{project_id}/grants", status_code=201)
    def issue_grant(project_id: str, payload: GrantIssueRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        token = request.app.state.project_service.issue_one_time_grant(
            context,
            GrantKind(payload.kind),
            Path(payload.root),
        )
        return success(GrantToken(token=token), 201)

    @app.post("/api/v1/projects/{project_id}/chapters", status_code=201)
    def create_chapter(project_id: str, payload: ChapterCreateRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        record = request.app.state.chapter_service.create_chapter(
            context,
            payload.title,
            payload.volume,
            required_header(request, "Idempotency-Key"),
        )
        return success(_chapter_view(record), 201)

    @app.get("/api/v1/projects/{project_id}/chapters")
    def list_chapters(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        records = request.app.state.chapter_service.list_chapters(context)
        return success([record.metadata for record in records])

    @app.get("/api/v1/projects/{project_id}/chapters/{chapter_id}")
    def get_chapter(project_id: str, chapter_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        record = request.app.state.chapter_service.get_chapter(context, chapter_id)
        return success(_chapter_view(record))

    @app.post("/api/v1/projects/{project_id}/chapters/{chapter_id}/edits", status_code=201)
    def append_edit(project_id: str, chapter_id: str, payload: EditBatch, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        if required_header(request, "If-Match") != payload.base_file_hash:
            raise WorkbenchError("VALIDATION_FAILED", "If-Match must equal baseFileHash", 400)
        receipt = request.app.state.chapter_service.append_edit(
            context,
            chapter_id,
            payload,
            required_header(request, "Idempotency-Key"),
        )
        return success(receipt, 201)

    @app.post("/api/v1/projects/{project_id}/chapters/{chapter_id}/saves")
    def save_chapter(project_id: str, chapter_id: str, payload: EmptyRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.chapter_service.save_chapter(
            context,
            chapter_id,
            required_header(request, "If-Match"),
            required_header(request, "Idempotency-Key"),
        )
        return success(result)

    @app.get("/api/v1/projects/{project_id}/chapters/{chapter_id}/recovery-candidates")
    def recovery_candidates(project_id: str, chapter_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        candidate = request.app.state.chapter_service.recovery_candidate(context, chapter_id)
        return success([candidate] if candidate else [])

    @app.post("/api/v1/projects/{project_id}/chapters/{chapter_id}/recovery-adoptions")
    def adopt_recovery(
        project_id: str,
        chapter_id: str,
        payload: ConfirmationRequest,
        request: Request,
    ):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.chapter_service.adopt_recovery(
            context,
            chapter_id,
            required_header(request, "If-Match"),
            payload.confirmation,
            required_header(request, "Idempotency-Key"),
        )
        return success(result)

    @app.get("/api/v1/projects/{project_id}/chapters/{chapter_id}/snapshots")
    def list_snapshots(project_id: str, chapter_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        snapshots = request.app.state.version_service.list_snapshots(context, chapter_id)
        return success(snapshots)

    @app.post("/api/v1/projects/{project_id}/chapters/{chapter_id}/snapshots", status_code=201)
    def create_snapshot(
        project_id: str,
        chapter_id: str,
        payload: SnapshotRequest,
        request: Request,
    ):
        require_write(request)
        context = project_context(request, project_id)
        snapshot = request.app.state.version_service.create_snapshot(
            context,
            chapter_id,
            payload.reason,
            required_header(request, "Idempotency-Key"),
        )
        return success(snapshot, 201)

    @app.post("/api/v1/projects/{project_id}/snapshot-rollbacks")
    def rollback_snapshot(project_id: str, payload: RollbackRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.version_service.rollback(
            context,
            payload.snapshot_id,
            required_header(request, "If-Match"),
            payload.confirmation,
            required_header(request, "Idempotency-Key"),
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/exports", status_code=201)
    def export_markdown(project_id: str, payload: ExportRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.transfer_service.export_markdown(
            context,
            payload.chapter_ids,
            payload.destination,
            payload.one_time_grant,
            payload.overwrite_confirmation,
            required_header(request, "Idempotency-Key"),
        )
        return success(result, 201)

    @app.post("/api/v1/projects/{project_id}/backups", status_code=201)
    def create_backup(project_id: str, payload: BackupRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.transfer_service.create_backup(
            context,
            payload.target,
            payload.one_time_grant,
            payload.kind,
            payload.base_backup_id,
            required_header(request, "Idempotency-Key"),
        )
        return success(result, 201)

    @app.post("/api/v1/projects/{project_id}/backup-restores", status_code=201)
    def restore_backup(project_id: str, payload: BackupRestoreRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.transfer_service.restore_backup(
            context,
            payload.backup_target,
            payload.backup_id,
            payload.destination,
            payload.one_time_grant,
            required_header(request, "Idempotency-Key"),
        )
        return success(result, 201)

    @app.post("/api/v1/projects/{project_id}/backup-lookups")
    def list_backups(project_id: str, payload: BackupLookupRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.transfer_service.list_backups(
            context,
            payload.target,
            payload.one_time_grant,
        )
        return success(result)

    # --- S1: bible single-source setting domain (#3, #4, #6) ---

    @app.get("/api/v1/projects/{project_id}/bible")
    def get_bible(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.setting_service.get_bible(context))

    @app.post("/api/v1/projects/{project_id}/bible/entries", status_code=201)
    def create_bible_entry(
        project_id: str, payload: SettingEntryCreateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.setting_service.create_entry(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result, 201)

    @app.patch("/api/v1/projects/{project_id}/bible/entries/{entry_id}")
    def update_bible_entry(
        project_id: str, entry_id: str, payload: SettingEntryUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.setting_service.update_entry(
            context, entry_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.delete("/api/v1/projects/{project_id}/bible/entries/{entry_id}")
    def delete_bible_entry(
        project_id: str, entry_id: str, payload: SettingEntryDeleteRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.setting_service.delete_entry(
            context, entry_id, payload.confirmation, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.get("/api/v1/projects/{project_id}/settings/derivatives")
    def get_derivatives(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.setting_service.get_derivatives(context))

    @app.post("/api/v1/projects/{project_id}/settings/regenerate")
    def regenerate_derivatives(project_id: str, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.setting_service.regenerate_derivatives(
            context, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.get("/api/v1/projects/{project_id}/health")
    def get_health(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        report = request.app.state.setting_service.health_check(context)
        extra = request.app.state.outline_service.health_issues(context)
        return success(HealthReport(issues=[*report.issues, *extra]))

    # --- S1: outline & chapter-card domain (#5) ---

    @app.get("/api/v1/projects/{project_id}/outline")
    def get_outline(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.outline_service.get_outline(context))

    @app.put("/api/v1/projects/{project_id}/outline")
    def update_outline(project_id: str, payload: OutlineUpdateRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.outline_service.update_outline(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.get("/api/v1/projects/{project_id}/cards")
    def list_cards(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.outline_service.list_cards(context))

    @app.get("/api/v1/projects/{project_id}/chapters/{chapter_id}/card")
    def get_card(project_id: str, chapter_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.outline_service.get_card(context, chapter_id))

    @app.put("/api/v1/projects/{project_id}/chapters/{chapter_id}/card")
    def upsert_card(
        project_id: str, chapter_id: str, payload: ChapterCardUpsertRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.outline_service.upsert_card(
            context, chapter_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.delete("/api/v1/projects/{project_id}/chapters/{chapter_id}/card")
    def delete_card(
        project_id: str, chapter_id: str, payload: ConfirmationRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.outline_service.delete_card(
            context, chapter_id, payload.confirmation, required_header(request, "Idempotency-Key")
        )
        return success(result)


def _chapter_view(record: ChapterRecord) -> dict:
    return {
        "id": record.metadata.id,
        "title": record.metadata.title,
        "volume": record.metadata.volume,
        "body": record.body,
        "relativePath": record.relative_path,
        "fileHash": record.file_hash,
        "metadata": record.metadata.model_dump(mode="json", by_alias=True),
    }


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
        return error_response(
            "INTERNAL_ERROR", "Internal server error", status.HTTP_500_INTERNAL_SERVER_ERROR
        )


def _require_loopback_origin(request: Request) -> None:
    from urllib.parse import urlsplit

    host = request.headers.get("host", "")
    hostname = urlsplit(f"//{host}").hostname
    if hostname != "127.0.0.1":
        raise AuthenticationError("Only the loopback Host is accepted")
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).hostname != "127.0.0.1":
        raise AuthenticationError("Origin is not allowed")
