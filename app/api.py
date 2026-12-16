"""Minimal S0 HTTP API with local authentication and safe error responses."""

import hmac
import logging
from pathlib import Path
from uuid import UUID

from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from starlette import status
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.models import (
    AuthenticationError,
    BackupLookupRequest,
    BackupRequest,
    BackupRestoreRequest,
    BannedTermCreateRequest,
    CandidateAdoptRequest,
    CandidateCreateRequest,
    CandidateRollbackRequest,
    ConnectionCheckResult,
    ContinueGenerateRequest,
    DeflavorGenerateRequest,
    DraftGenerateRequest,
    ModelConfigSaveRequest,
    ModelConfigView,
    OutlineGenerateRequest,
    ReviewGenerateRequest,
    ChapterCardUpsertRequest,
    ChapterCreateRequest,
    ChapterDeleteRequest,
    ChapterRecord,
    ChapterUpdateRequest,
    ColdStartApplyRequest,
    ConfirmationRequest,
    ConflictDisposeRequest,
    ConflictDisposeResult,
    ConflictResolutionRequest,
    ConsistencyCheckRequest,
    EditBatch,
    HealthIssue,
    ExportRequest,
    FilterPreviewRequest,
    ForeshadowCreateRequest,
    ForeshadowResolutionRequest,
    ForeshadowUpdateRequest,
    GrantIssueRequest,
    GrantKind,
    GrantToken,
    HealthReport,
    MaterialCreateRequest,
    MaterialUpdateRequest,
    NameMatchRequest,
    OutlineUpdateRequest,
    ProjectCreateRequest,
    QuarantineDisposeRequest,
    RecoveryDisposeRequest,
    RecoveryDisposeResult,
    RollbackRequest,
    SettingEntryCreateRequest,
    SettingEntryDeleteRequest,
    SettingEntryUpdateRequest,
    SnapshotRequest,
    StyleSampleCreateRequest,
    StyleTargetsUpdateRequest,
    SummaryCandidateAdoptionRequest,
    SummaryGenerateRequest,
    SummaryManualUpdateRequest,
    TxtImportRequest,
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


def project_context(request: Request, project_id: str, write: bool = False):
    """Bind project credentials and enforce the server-side read-only gate."""

    token = request.headers.get("X-Page-Token", "")
    return request.app.state.project_service.context_for(
        parse_project_id(project_id), token, write=write
    )


def required_header(request: Request, name: str) -> str:
    """Require a non-empty protocol header without logging its value."""

    value = request.headers.get(name, "")
    if not value:
        raise WorkbenchError("VALIDATION_FAILED", f"Missing required header: {name}", 400)
    return value


def register_routes(app: FastAPI) -> None:
    """Register only the currently implemented S0 routes."""

    @app.get("/api/v1/projects")
    def list_projects(request: Request):
        require_startup_token(request)
        return success(request.app.state.project_service.list_projects())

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
        logging.getLogger("writing_workbench").info(
            "audit operation=grant project_id=%s kind=%s",
            context.project_id, payload.kind,
        )
        return success(GrantToken(token=token), 201)

    @app.delete("/api/v1/projects/{project_id}/grants", status_code=204)
    def revoke_grant(project_id: str, payload: GrantToken, request: Request):
        require_write(request)
        required_header(request, "Idempotency-Key")
        context = project_context(request, project_id)
        request.app.state.project_service.revoke_one_time_grant(context, payload.token)
        return Response(status_code=204)

    @app.post("/api/v1/projects/{project_id}/chapters", status_code=201)
    def create_chapter(project_id: str, payload: ChapterCreateRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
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
        flagged = request.app.state.chapter_service.chapters_with_recovery(context, records)
        return success([
            {
                **record.metadata.model_dump(mode="json", by_alias=True),
                "hasRecoveryCandidate": record.metadata.id in flagged,
            }
            for record in records
        ])

    @app.get("/api/v1/projects/{project_id}/chapters/{chapter_id}")
    def get_chapter(project_id: str, chapter_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        record = request.app.state.chapter_service.get_chapter(context, chapter_id)
        return success(_chapter_view(record))

    @app.patch("/api/v1/projects/{project_id}/chapters/{chapter_id}")
    def rename_chapter(
        project_id: str, chapter_id: str, payload: ChapterUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        record = request.app.state.chapter_service.rename_chapter(
            context,
            chapter_id,
            payload.title,
            required_header(request, "If-Match"),
            required_header(request, "Idempotency-Key"),
        )
        return success(_chapter_view(record))

    @app.delete("/api/v1/projects/{project_id}/chapters/{chapter_id}", status_code=204)
    def delete_chapter(
        project_id: str, chapter_id: str, payload: ChapterDeleteRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        request.app.state.chapter_service.delete_chapter(
            context,
            chapter_id,
            required_header(request, "If-Match"),
            payload.confirmation,
            required_header(request, "Idempotency-Key"),
        )
        return Response(status_code=204)

    @app.post("/api/v1/projects/{project_id}/chapters/{chapter_id}/edits", status_code=201)
    def append_edit(project_id: str, chapter_id: str, payload: EditBatch, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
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
        context = project_context(request, project_id, write=True)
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

    @app.get("/api/v1/projects/{project_id}/recovery-health")
    def recovery_health(project_id: str, request: Request):
        """Report recoverable vs. invalid candidates without mutating data."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.chapter_service.recovery_health(context))

    @app.post("/api/v1/projects/{project_id}/recovery-disposal")
    def dispose_recovery(project_id: str, payload: RecoveryDisposeRequest, request: Request):
        """Quarantine damaged recovery data after explicit confirmation.

        Recovery disposal must remain available while the project is read-only;
        otherwise a damaged candidate would be an unrecoverable deadlock. The
        write gate is intentionally not applied here, but CSRF and the explicit
        confirmation phrase still are.
        """

        require_write(request)
        context = project_context(request, project_id)
        moved = request.app.state.chapter_service.dispose_recovery(
            context, payload.chapter_id, payload.confirmation
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=recovery_disposal project_id=%s chapter_id=%s quarantined=%d",
            context.project_id, payload.chapter_id, len(moved),
        )
        # Re-assess access so a healthy project becomes writable immediately.
        request.app.state.workspace_service.refresh_access(context)
        health = request.app.state.chapter_service.recovery_health(context)
        return success(RecoveryDisposeResult(
            confirmation=payload.confirmation,
            chapter_id=payload.chapter_id,
            quarantined_files=moved,
            remaining_invalid=sum(1 for item in health if item.state == "invalid"),
            read_only=context.read_only,
            read_only_reasons=list(context.read_only_reasons),
        ))

    @app.get("/api/v1/projects/{project_id}/conflict-copies")
    def list_conflict_copies(project_id: str, request: Request):
        """List preserved both-version conflict artifacts for review."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.chapter_service.conflict_copies(context))

    @app.post("/api/v1/projects/{project_id}/conflict-copies/disposal")
    def dispose_conflict_copies(project_id: str, payload: ConflictDisposeRequest, request: Request):
        """Remove conflict copies after explicit second confirmation."""

        require_write(request)
        context = project_context(request, project_id)
        removed = request.app.state.chapter_service.dispose_conflicts(
            context, payload.names, payload.confirmation
        )
        remaining = request.app.state.chapter_service.conflict_copies(context)
        logging.getLogger("writing_workbench").info(
            "audit operation=conflict_disposal project_id=%s removed=%d",
            context.project_id, len(removed),
        )
        return success(ConflictDisposeResult(
            confirmation=payload.confirmation, removed=removed, remaining=len(remaining),
        ))

    @app.get("/api/v1/projects/{project_id}/conflict-copies/{name}")
    def read_conflict_copy(project_id: str, name: str, request: Request):
        """Return one preserved artifact so the author can read and copy it."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.chapter_service.read_conflict_copy(context, name))

    @app.get("/api/v1/projects/{project_id}/recovery-quarantine")
    def list_recovery_quarantine(project_id: str, request: Request):
        """List quarantined recovery evidence; never mutates it."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.chapter_service.quarantined_recovery(context))

    @app.post("/api/v1/projects/{project_id}/recovery-quarantine/disposal")
    def dispose_recovery_quarantine(
        project_id: str, payload: QuarantineDisposeRequest, request: Request
    ):
        """Delete quarantined evidence only after an explicit confirmation."""

        require_write(request)
        context = project_context(request, project_id)
        removed = request.app.state.chapter_service.dispose_quarantine(
            context, payload.folders, payload.confirmation
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=quarantine_disposal project_id=%s removed=%d",
            context.project_id, len(removed),
        )
        remaining = request.app.state.chapter_service.quarantined_recovery(context)
        return success({
            "confirmation": payload.confirmation,
            "removed": removed,
            "remaining": len(remaining),
        })

    @app.post("/api/v1/projects/{project_id}/chapters/{chapter_id}/conflict-resolutions")
    def resolve_conflict(
        project_id: str,
        chapter_id: str,
        payload: ConflictResolutionRequest,
        request: Request,
    ):
        """Exit a conflict frozen chapter with an explicit, reversible choice.

        Both directions bypass the read-only write gate on purpose: the stale
        recovery evidence is exactly what keeps that gate closed, so requiring
        writability here would restore the deadlock this endpoint exists to
        break. Safety comes from elsewhere — ``keep_disk`` never touches the
        Markdown file, and ``keep_memory`` needs the explicit confirmation
        phrase plus a match with the hash currently on disk, and archives that
        disk version before overwriting it.
        """

        require_write(request)
        context = project_context(request, project_id, write=False)
        result = request.app.state.chapter_service.resolve_conflict(
            context,
            chapter_id,
            payload.resolution,
            payload.expected_file_hash,
            payload.confirmation,
        )
        request.app.state.workspace_service.refresh_access(context)
        data = _serialize(result)
        data["readOnly"] = context.read_only
        data["readOnlyReasons"] = list(context.read_only_reasons)
        logging.getLogger("writing_workbench").info(
            "audit operation=conflict_resolution project_id=%s chapter_id=%s resolution=%s",
            context.project_id, chapter_id, payload.resolution,
        )
        return success(data)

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
        request.app.state.workspace_service.refresh_access(context)
        return success(result)

    @app.get("/api/v1/projects/{project_id}/chapters/{chapter_id}/comparisons")
    def compare_versions(
        project_id: str,
        chapter_id: str,
        request: Request,
        left_snapshot_id: str = Query(alias="leftSnapshotId", min_length=1),
        right_snapshot_id: str | None = Query(default=None, alias="rightSnapshotId", min_length=1),
    ):
        require_startup_token(request)
        context = project_context(request, project_id)
        result = request.app.state.version_service.compare(
            context, chapter_id, left_snapshot_id, right_snapshot_id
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
        context = project_context(request, project_id, write=True)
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
        context = project_context(request, project_id, write=True)
        result = request.app.state.version_service.rollback(
            context,
            payload.snapshot_id,
            required_header(request, "If-Match"),
            payload.confirmation,
            required_header(request, "Idempotency-Key"),
        )
        return success(result)

    # --- chapter text candidates: propose, adopt, dismiss, roll back ---

    @app.get("/api/v1/projects/{project_id}/chapters/{chapter_id}/candidates")
    def list_candidates(project_id: str, chapter_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.candidate_service.list(context, chapter_id))

    @app.post(
        "/api/v1/projects/{project_id}/chapters/{chapter_id}/candidates", status_code=201
    )
    def create_candidate(
        project_id: str, chapter_id: str, payload: CandidateCreateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.candidate_service.create(
            context, chapter_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result, 201)

    @app.post(
        "/api/v1/projects/{project_id}/chapters/{chapter_id}/candidates/{candidate_id}/adoptions"
    )
    def adopt_candidate(
        project_id: str,
        chapter_id: str,
        candidate_id: str,
        payload: CandidateAdoptRequest,
        request: Request,
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.candidate_service.adopt(
            context,
            chapter_id,
            candidate_id,
            payload,
            required_header(request, "If-Match"),
            required_header(request, "Idempotency-Key"),
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=candidate_adopt project_id=%s chapter_id=%s candidate_id=%s mode=%s",
            context.project_id, chapter_id, candidate_id, payload.mode,
        )
        return success(result)

    @app.post(
        "/api/v1/projects/{project_id}/chapters/{chapter_id}/candidates/{candidate_id}/dismissals"
    )
    def dismiss_candidate(
        project_id: str, chapter_id: str, candidate_id: str, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.candidate_service.dismiss(
            context, chapter_id, candidate_id, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.post(
        "/api/v1/projects/{project_id}/chapters/{chapter_id}/candidates/{candidate_id}/rollbacks"
    )
    def rollback_candidate(
        project_id: str,
        chapter_id: str,
        candidate_id: str,
        payload: CandidateRollbackRequest,
        request: Request,
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.candidate_service.rollback(
            context,
            chapter_id,
            candidate_id,
            payload,
            required_header(request, "If-Match"),
            required_header(request, "Idempotency-Key"),
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=candidate_rollback project_id=%s chapter_id=%s candidate_id=%s",
            context.project_id, chapter_id, candidate_id,
        )
        return success(result)

    # --- 2.0 A10: local style profile (deterministic; no model call) ---

    @app.get("/api/v1/projects/{project_id}/style-profile")
    def get_style_profile(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.style_profile_service.view(context))

    @app.post("/api/v1/projects/{project_id}/style-profile/filter-preview")
    def style_filter_preview(
        project_id: str, payload: FilterPreviewRequest, request: Request
    ):
        """Non-destructive banned-word scan of an arbitrary local text."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.style_profile_service.filter_preview(context, payload))

    @app.post(
        "/api/v1/projects/{project_id}/style-profile/samples", status_code=201
    )
    def create_style_sample(
        project_id: str, payload: StyleSampleCreateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.style_profile_service.create_sample(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result, 201)

    @app.delete("/api/v1/projects/{project_id}/style-profile/samples/{sample_id}")
    def delete_style_sample(
        project_id: str, sample_id: str, payload: ConfirmationRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.style_profile_service.delete_sample(
            context, sample_id, payload.confirmation,
            required_header(request, "Idempotency-Key"),
        )
        return success(result)

    @app.post(
        "/api/v1/projects/{project_id}/style-profile/banned", status_code=201
    )
    def create_banned_term(
        project_id: str, payload: BannedTermCreateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.style_profile_service.create_banned(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result, 201)

    @app.delete("/api/v1/projects/{project_id}/style-profile/banned/{term_id}")
    def delete_banned_term(
        project_id: str, term_id: str, payload: ConfirmationRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.style_profile_service.delete_banned(
            context, term_id, payload.confirmation,
            required_header(request, "Idempotency-Key"),
        )
        return success(result)

    @app.patch("/api/v1/projects/{project_id}/style-profile/targets")
    def update_style_targets(
        project_id: str, payload: StyleTargetsUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.style_profile_service.update_targets(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    # --- 2.0 A13/A14/A15: model gateway, context preview, candidate drafts ---

    @app.get("/api/v1/model/config")
    def get_model_config(request: Request):
        """Non-secret settings + masked key label + in-process cost stats."""

        require_startup_token(request)
        return success(ModelConfigView(**request.app.state.model_gateway.config_view()))

    @app.put("/api/v1/model/config")
    def save_model_config(payload: ModelConfigSaveRequest, request: Request):
        """Persist provider settings and optionally rotate the key.

        The key is written only to LOCALAPPDATA and is never echoed back; the
        response is the same masked view used by GET.
        """

        require_write(request)
        from app.llm_credentials import ModelConfig
        config = ModelConfig.normalize(payload.provider, payload.baseUrl, payload.model)
        store = request.app.state.credential_store
        if payload.apiKey:
            store.save(payload.apiKey, config)
        elif store.has_key():
            store.save_config(config)
        else:
            raise WorkbenchError("MODEL_KEY_REQUIRED", "首次配置需要填写 API Key", 400)
        return success(ModelConfigView(**request.app.state.model_gateway.config_view()))

    @app.post("/api/v1/model/check")
    def check_model(request: Request):
        """Bounded connectivity probe; no key or prompt text in the response."""

        require_startup_token(request)
        result = request.app.state.model_gateway.check_connection()
        return success(ConnectionCheckResult(**result))

    @app.get("/api/v1/projects/{project_id}/draft/context-preview")
    def draft_context_preview(
        project_id: str, request: Request, chapter_id: str = Query(..., alias="chapterId")
    ):
        """Show exactly what would be sent for a chapter, before any consent."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.draft_service.preview(context, chapter_id))

    @app.post("/api/v1/projects/{project_id}/draft/generate")
    def draft_generate(project_id: str, payload: DraftGenerateRequest, request: Request):
        """Generate a filtered AI candidate; consent is mandatory per call."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.draft_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=draft_generate project_id=%s chapter_id=%s model=%s tokens=%d",
            context.project_id, payload.chapterId, result.model, result.totalTokens,
        )
        return success(result)

    # --- 2.0 A11 extension: AI continuation & AI review (right-rail assistant) ---

    @app.get("/api/v1/projects/{project_id}/continue/context-preview")
    def continue_context_preview(
        project_id: str, request: Request,
        chapter_id: str = Query(..., alias="chapterId"),
        tail_chars: int = Query(1200, alias="tailChars", ge=0, le=3000),
    ):
        """Show exactly what continuation would send, including the manuscript tail."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.continue_service.preview(context, chapter_id, tail_chars))

    @app.post("/api/v1/projects/{project_id}/continue/generate")
    def continue_generate(project_id: str, payload: ContinueGenerateRequest, request: Request):
        """Generate a continuation candidate; consent is mandatory per call."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.continue_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=continue_generate project_id=%s chapter_id=%s model=%s tokens=%d",
            context.project_id, payload.chapterId, result.model, result.totalTokens,
        )
        return success(result)

    @app.get("/api/v1/projects/{project_id}/review/context-preview")
    def review_context_preview(
        project_id: str, request: Request,
        chapter_id: str = Query(..., alias="chapterId"),
    ):
        """Show exactly what AI review would send, including the chapter body."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.review_service.preview(context, chapter_id))

    @app.post("/api/v1/projects/{project_id}/review/generate")
    def review_generate(project_id: str, payload: ReviewGenerateRequest, request: Request):
        """Return suspicious-point findings only; nothing is stored or rewritten."""

        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.review_service.generate(context, payload)
        logging.getLogger("writing_workbench").info(
            "audit operation=review_generate project_id=%s chapter_id=%s model=%s tokens=%d findings=%d",
            context.project_id, payload.chapterId, result.model, result.totalTokens, len(result.findings),
        )
        return success(result)

    # --- 2.0 right-rail extension: AI detailed outline & AI de-flavor (去味) ---

    @app.get("/api/v1/projects/{project_id}/cost-ledger")
    def get_cost_ledger(project_id: str, request: Request):
        """Persistent per-project A15 ledger: totals + newest-first metadata entries."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.cost_ledger_service.view(context))

    @app.get("/api/v1/projects/{project_id}/outline-ai/context-preview")
    def outline_ai_context_preview(
        project_id: str, request: Request,
        chapter_id: str = Query(..., alias="chapterId"),
    ):
        """Show the planning snapshot for a detailed outline (no chapter body)."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.outline_ai_service.preview(context, chapter_id))

    @app.post("/api/v1/projects/{project_id}/outline-ai/generate")
    def outline_ai_generate(project_id: str, payload: OutlineGenerateRequest, request: Request):
        """Return an advisory scene plan; nothing is stored or rewritten."""

        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.outline_ai_service.generate(context, payload)
        logging.getLogger("writing_workbench").info(
            "audit operation=outline_ai_generate project_id=%s chapter_id=%s model=%s tokens=%d scenes=%d",
            context.project_id, payload.chapterId, result.model, result.totalTokens, len(result.scenes),
        )
        return success(result)

    @app.get("/api/v1/projects/{project_id}/deflavor/context-preview")
    def deflavor_context_preview(
        project_id: str, request: Request,
        chapter_id: str = Query(..., alias="chapterId"),
    ):
        """Show exactly what de-flavoring would send, including the chapter body."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.deflavor_service.preview(context, chapter_id))

    @app.post("/api/v1/projects/{project_id}/deflavor/generate")
    def deflavor_generate(project_id: str, payload: DeflavorGenerateRequest, request: Request):
        """Rewrite the chapter into an AI candidate; consent is mandatory per call."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.deflavor_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=deflavor_generate project_id=%s chapter_id=%s model=%s tokens=%d",
            context.project_id, payload.chapterId, result.model, result.totalTokens,
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/imports/txt", status_code=201)
    def import_txt(project_id: str, payload: TxtImportRequest, request: Request):
        """Split a plain-text book into chapters and persist them (TXT only)."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.txt_import_service.import_txt(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=import_txt project_id=%s chapters=%d words=%d",
            context.project_id, result.chapter_count, result.total_words,
        )
        return success(result, 201)

    @app.post("/api/v1/projects/{project_id}/exports", status_code=201)
    def export_chapters(project_id: str, payload: ExportRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.transfer_service.export_chapters(
            context,
            payload.chapter_ids,
            payload.destination,
            payload.one_time_grant,
            payload.format,
            payload.overwrite_confirmation,
            required_header(request, "Idempotency-Key"),
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=export project_id=%s format=%s chapter_count=%s",
            context.project_id, payload.format, len(result.chapter_ids),
        )
        return success(result, 201)

    @app.get("/api/v1/projects/{project_id}/backup-status")
    def get_backup_status(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.project_service.backup_status(context))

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
        logging.getLogger("writing_workbench").info(
            "audit operation=backup project_id=%s backup_id=%s kind=%s",
            context.project_id, result.backup_id, payload.kind,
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
        logging.getLogger("writing_workbench").info(
            "audit operation=restore project_id=%s backup_id=%s destination=%s",
            context.project_id, payload.backup_id, payload.destination,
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
        context = project_context(request, project_id, write=True)
        result = request.app.state.setting_service.create_entry(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result, 201)

    @app.patch("/api/v1/projects/{project_id}/bible/entries/{entry_id}")
    def update_bible_entry(
        project_id: str, entry_id: str, payload: SettingEntryUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.setting_service.update_entry(
            context, entry_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.delete("/api/v1/projects/{project_id}/bible/entries/{entry_id}")
    def delete_bible_entry(
        project_id: str, entry_id: str, payload: SettingEntryDeleteRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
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
        context = project_context(request, project_id, write=True)
        result = request.app.state.setting_service.regenerate_derivatives(
            context, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.get("/api/v1/projects/{project_id}/bible/cold-start")
    def scan_cold_start(
        project_id: str,
        request: Request,
        min_count: int = Query(default=2, ge=1, le=50),
        limit: int = Query(default=120, ge=1, le=500),
    ):
        require_startup_token(request)
        context = project_context(request, project_id)
        result = request.app.state.cold_start_service.scan(
            context, min_count=min_count, limit=limit
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/bible/cold-start")
    def apply_cold_start(
        project_id: str, payload: ColdStartApplyRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.cold_start_service.apply(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    # --- S1: materials, name dictionary, and rebuildable search (#11) ---

    @app.get("/api/v1/projects/{project_id}/materials")
    def list_materials(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.search_service.list_materials(context))

    @app.post("/api/v1/projects/{project_id}/materials", status_code=201)
    def create_material(project_id: str, payload: MaterialCreateRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.search_service.create_material(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result, 201)

    @app.get("/api/v1/projects/{project_id}/materials/{material_id}")
    def get_material(project_id: str, material_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.search_service.get_material(context, material_id))

    @app.patch("/api/v1/projects/{project_id}/materials/{material_id}")
    def update_material(
        project_id: str, material_id: str, payload: MaterialUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.search_service.update_material(
            context, material_id, payload, required_header(request, "If-Match"),
            required_header(request, "Idempotency-Key"),
        )
        return success(result)

    @app.delete("/api/v1/projects/{project_id}/materials/{material_id}")
    def delete_material(
        project_id: str, material_id: str, payload: ConfirmationRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.search_service.delete_material(
            context, material_id, required_header(request, "If-Match"), payload.confirmation,
            required_header(request, "Idempotency-Key"),
        )
        return success(result)

    @app.get("/api/v1/projects/{project_id}/search")
    def search_project(
        project_id: str,
        request: Request,
        query: str = Query(min_length=1, max_length=200),
        kind: Literal["chapter", "material", "setting"] | None = None,
        volume: str | None = Query(default=None, max_length=100),
        limit: int = Query(default=20, ge=1, le=50),
    ):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.search_service.search(context, query, kind, volume, limit))

    @app.post("/api/v1/projects/{project_id}/search/index-rebuilds")
    def rebuild_search_index(project_id: str, request: Request):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.search_service.rebuild_index(
            context, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/name-matches")
    def match_names(project_id: str, payload: NameMatchRequest, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.search_service.match_names(context, payload.text))

    # --- S1: local extractive summaries and review (#24) ---

    @app.get("/api/v1/projects/{project_id}/summaries")
    def list_summaries(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.summary_service.list_summaries(context))

    @app.post("/api/v1/projects/{project_id}/chapters/{chapter_id}/summary-generations")
    def generate_chapter_summary(
        project_id: str, chapter_id: str, payload: SummaryGenerateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.summary_service.generate(
            context, "chapter", chapter_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/volumes/{volume}/summary-generations")
    def generate_volume_summary(
        project_id: str, volume: str, payload: SummaryGenerateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.summary_service.generate(
            context, "volume", volume, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/book/summary-generations")
    def generate_book_summary(
        project_id: str, payload: SummaryGenerateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.summary_service.generate(
            context, "book", str(context.project_id), payload,
            required_header(request, "Idempotency-Key"),
        )
        return success(result)

    @app.patch("/api/v1/projects/{project_id}/summaries/{summary_id}")
    def update_manual_summary(
        project_id: str, summary_id: str, payload: SummaryManualUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.summary_service.update_manual(
            context, summary_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/summary-candidates/{candidate_id}/adoptions")
    def adopt_summary_candidate(
        project_id: str,
        candidate_id: str,
        payload: SummaryCandidateAdoptionRequest,
        request: Request,
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.summary_service.adopt_candidate(
            context, candidate_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    # --- S1: foreshadow ledger and resolution reminders (#16) ---

    @app.get("/api/v1/projects/{project_id}/foreshadows")
    def list_foreshadows(
        project_id: str,
        request: Request,
        current_chapter_id: str | None = Query(default=None, alias="currentChapterId"),
    ):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.foreshadow_service.list(context, current_chapter_id))

    @app.post("/api/v1/projects/{project_id}/foreshadows", status_code=201)
    def create_foreshadow(
        project_id: str, payload: ForeshadowCreateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.foreshadow_service.create(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result, 201)

    @app.get("/api/v1/projects/{project_id}/foreshadow-reminders/{chapter_id}")
    def foreshadow_reminders(project_id: str, chapter_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.foreshadow_service.due_reminders(context, chapter_id))

    @app.patch("/api/v1/projects/{project_id}/foreshadows/{foreshadow_id}")
    def update_foreshadow(
        project_id: str, foreshadow_id: str, payload: ForeshadowUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.foreshadow_service.update(
            context, foreshadow_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/foreshadows/{foreshadow_id}/resolution")
    def resolve_foreshadow(
        project_id: str,
        foreshadow_id: str,
        payload: ForeshadowResolutionRequest,
        request: Request,
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.foreshadow_service.resolve(
            context, foreshadow_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.delete("/api/v1/projects/{project_id}/foreshadows/{foreshadow_id}")
    def delete_foreshadow(
        project_id: str, foreshadow_id: str, payload: ConfirmationRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.foreshadow_service.delete(
            context, foreshadow_id, payload.confirmation, required_header(request, "Idempotency-Key")
        )
        return success(result)

    # --- S1: minimal deterministic consistency checks (#10-min) ---

    @app.post("/api/v1/projects/{project_id}/consistency-checks")
    def check_consistency(
        project_id: str, payload: ConsistencyCheckRequest, request: Request
    ):
        require_startup_token(request)
        context = project_context(request, project_id)
        result = request.app.state.consistency_service.check(context, payload.chapter_id)
        return success(result)

    @app.get("/api/v1/projects/{project_id}/health")
    def get_health(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        report = request.app.state.setting_service.health_check(context)
        extra = request.app.state.outline_service.health_issues(context)
        search = request.app.state.search_service.health_issues(context)
        summaries = request.app.state.summary_service.health_issues(context)
        foreshadows = request.app.state.foreshadow_service.health_issues(context)
        consistency = request.app.state.consistency_service.health_issues(context)
        conflicts = request.app.state.chapter_service.conflict_copies(context)
        conflict_warning = [HealthIssue(
            severity="warning",
            code="CONFLICT_COPIES_PENDING",
            message=f"存在 {len(conflicts)} 个待处置的冲突副本，建议导出后清理。",
        )] if conflicts else []
        return success(HealthReport(
            issues=[
                *report.issues, *extra, *search, *summaries, *foreshadows,
                *consistency, *conflict_warning,
            ]
        ))

    # --- S1: outline & chapter-card domain (#5) ---

    @app.get("/api/v1/projects/{project_id}/outline")
    def get_outline(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.outline_service.get_outline(context))

    @app.patch("/api/v1/projects/{project_id}/outline")
    def update_outline(project_id: str, payload: OutlineUpdateRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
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

    @app.patch("/api/v1/projects/{project_id}/chapters/{chapter_id}/card")
    def upsert_card(
        project_id: str, chapter_id: str, payload: ChapterCardUpsertRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.outline_service.upsert_card(
            context, chapter_id, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.delete("/api/v1/projects/{project_id}/chapters/{chapter_id}/card")
    def delete_card(
        project_id: str, chapter_id: str, payload: ConfirmationRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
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
        # Log the full traceback locally for diagnosis; the response stays
        # sanitized so no internal paths or stack details reach the client.
        logging.getLogger("writing_workbench").exception(
            "unexpected error on %s %s", request.method, request.url.path,
            exc_info=exc,
        )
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
