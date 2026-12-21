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
    BackupSettingsUpdateRequest,
    BackupLookupRequest,
    BackupRequest,
    BackupRestoreRequest,
    BannedTermCreateRequest,
    BookAnalysisGenerateRequest,
    BookAnalysisImportRequest,
    BookAnalysisConvertRequest,
    BookMetaGenerateRequest,
    CreativeGenerateRequest,
    CreativeStudioDraft,
    CreativeStudioGenerateRequest,
    CreativeStudioPreviewRequest,
    FormatRequest,
    ProjectMetadataUpdate,
    RewriteGenerateRequest,
    RewritePreviewRequest,
    TextAuditRequest,
    CandidateAdoptRequest,
    CandidateCreateRequest,
    CandidateRollbackRequest,
    ConnectionCheckResult,
    ContinueGenerateRequest,
    CostBudgetUpdateRequest,
    DeflavorGenerateRequest,
    DocumentImportRequest,
    DraftGenerateRequest,
    ModelConfigSaveRequest,
    ModelConfigView,
    OutlineGenerateRequest,
    ReviewGenerateRequest,
    ChapterCardUpsertRequest,
    ChapterCreateRequest,
    ChapterDeleteRequest,
    ChapterMoveRequest,
    ChapterRecord,
    ChapterUpdateRequest,
    VolumeCreateRequest,
    VolumeRenameRequest,
    VolumeReorderRequest,
    ColdStartApplyRequest,
    ConfirmationRequest,
    ConflictDisposeRequest,
    ConflictDisposeResult,
    ConflictResolutionRequest,
    ConsistencyCheckRequest,
    EditBatch,
    EmergenceAdoptRequest,
    EmergenceDiscardRequest,
    EmergenceGenerateRequest,
    EmergenceStateUpdateRequest,
    EmergenceSyncRequest,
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
    KnowledgeCardInput,
    MaterialCreateRequest,
    MaterialUpdateRequest,
    MemoUpdateRequest,
    NameMatchRequest,
    OutlineUpdateRequest,
    ProjectCreateRequest,
    ProjectDeleteRequest,
    ProjectRenameRequest,
    PromptCardInput,
    ShelfStateUpdate,
    QuarantineDisposeRequest,
    RecoveryDisposeRequest,
    RecoveryDisposeResult,
    RollbackRequest,
    SettingEntryCreateRequest,
    SettingEntryDeleteRequest,
    SettingEntryUpdateRequest,
    SnapshotRenameRequest,
    SnapshotRequest,
    StyleImitationDraft,
    StyleImitationExtractRequest,
    StyleSampleCreateRequest,
    StyleTargetsUpdateRequest,
    SummaryCandidateAdoptionRequest,
    SummaryGenerateRequest,
    SummaryManualUpdateRequest,
    TxtImportRequest,
    UiPreferencesUpdate,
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
        projects = request.app.state.project_service.list_projects()
        return success(request.app.state.local_library_service.annotate_projects(projects))

    @app.post("/api/v1/projects", status_code=201)
    def create_project(payload: ProjectCreateRequest, request: Request):
        require_write(request)
        project = request.app.state.project_service.create_or_open(
            payload.root,
            payload.name,
            payload.platform,
        )
        return success(project, 201)

    @app.get("/api/v1/projects/{project_id}/overview")
    def project_overview(project_id: str, request: Request):
        require_startup_token(request)
        overview = request.app.state.project_service.overview(parse_project_id(project_id))
        return success(overview)

    @app.get("/api/v1/projects/{project_id}/stats")
    def project_stats(project_id: str, request: Request):
        require_startup_token(request)
        stats = request.app.state.project_service.writing_stats(parse_project_id(project_id))
        return success(stats)

    @app.patch("/api/v1/projects/{project_id}")
    def rename_project(project_id: str, payload: ProjectMetadataUpdate, request: Request):
        require_write(request)
        summary = request.app.state.project_service.update_metadata(
            parse_project_id(project_id), payload
        )
        return success(request.app.state.local_library_service.annotate_projects([summary])[0])

    @app.put("/api/v1/projects/{project_id}/shelf")
    def update_shelf_state(project_id: str, payload: ShelfStateUpdate, request: Request):
        require_write(request)
        parsed = parse_project_id(project_id)
        summary = request.app.state.project_service.summary_for(parsed)
        entry = request.app.state.local_library_service.set_shelf_state(str(parsed), payload)
        return success(summary.model_copy(update={
            "pinned": entry.pinned, "archived": entry.archived,
        }))

    @app.delete("/api/v1/projects/{project_id}", status_code=204)
    def delete_project(project_id: str, payload: ProjectDeleteRequest, request: Request):
        require_write(request)
        parsed = parse_project_id(project_id)
        request.app.state.project_service.remove(
            parsed, payload.confirmation, payload.delete_files, payload.confirm_name
        )
        request.app.state.local_library_service.forget_shelf(str(parsed))
        logging.getLogger("writing_workbench").info(
            "audit operation=remove_project project_id=%s delete_files=%s",
            parsed, payload.delete_files,
        )
        return Response(status_code=204)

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

    @app.post("/api/v1/projects/{project_id}/chapters/{chapter_id}/moves")
    def move_chapter(
        project_id: str, chapter_id: str, payload: ChapterMoveRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        record = request.app.state.chapter_service.move_chapter(
            context, chapter_id, payload.volume, payload.position
        )
        return success(_chapter_view(record))

    @app.get("/api/v1/projects/{project_id}/volumes")
    def list_volumes(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.chapter_service.list_volumes(context))

    @app.post("/api/v1/projects/{project_id}/volumes", status_code=201)
    def add_volume(project_id: str, payload: VolumeCreateRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(
            request.app.state.chapter_service.add_volume(context, payload.name), 201
        )

    @app.put("/api/v1/projects/{project_id}/volumes/order")
    def reorder_volumes(
        project_id: str, payload: VolumeReorderRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(
            request.app.state.chapter_service.reorder_volumes(context, payload.names)
        )

    @app.patch("/api/v1/projects/{project_id}/volumes/{volume}")
    def rename_volume(
        project_id: str, volume: str, payload: VolumeRenameRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(
            request.app.state.chapter_service.rename_volume(context, volume, payload.name)
        )

    @app.delete("/api/v1/projects/{project_id}/volumes/{volume}")
    def delete_volume(project_id: str, volume: str, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.chapter_service.delete_volume(context, volume))

    @app.post("/api/v1/projects/{project_id}/chapters/path-repairs")
    def repair_chapter_paths(project_id: str, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.chapter_service.repair_chapter_paths(context))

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
            payload.status,
        )
        return success(_chapter_view(record))

    @app.delete("/api/v1/projects/{project_id}/chapters/{chapter_id}")
    def delete_chapter(
        project_id: str, chapter_id: str, payload: ChapterDeleteRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        entry = request.app.state.chapter_service.delete_chapter(
            context,
            chapter_id,
            required_header(request, "If-Match"),
            payload.confirmation,
            required_header(request, "Idempotency-Key"),
        )
        return success(entry)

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

    @app.patch(
        "/api/v1/projects/{project_id}/chapters/{chapter_id}/snapshots/{snapshot_id}"
    )
    def rename_snapshot(
        project_id: str,
        chapter_id: str,
        snapshot_id: str,
        payload: SnapshotRenameRequest,
        request: Request,
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        snapshot = request.app.state.version_service.rename_snapshot(
            context,
            chapter_id,
            snapshot_id,
            payload.name,
            required_header(request, "Idempotency-Key"),
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=snapshot_rename project_id=%s chapter_id=%s snapshot_id=%s",
            context.project_id, chapter_id, snapshot_id,
        )
        return success(snapshot)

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

    @app.post("/api/v1/projects/{project_id}/style-profile/imitations/extract")
    def extract_style_imitation(
        project_id: str, payload: StyleImitationExtractRequest, request: Request
    ):
        """Extract a reference-style guide with the model; saves nothing."""

        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.style_profile_service.extract_imitation(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=style_imitation_extract project_id=%s model=%s tokens=%d",
            context.project_id, result.model, result.totalTokens,
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/style-profile/imitations", status_code=201)
    def save_style_imitation(
        project_id: str, payload: StyleImitationDraft, request: Request
    ):
        """Persist a reviewed reference-style guide into the local style profile."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.style_profile_service.save_imitation(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result, 201)

    @app.delete("/api/v1/projects/{project_id}/style-profile/imitations/{imitation_id}")
    def delete_style_imitation(
        project_id: str,
        imitation_id: str,
        payload: ConfirmationRequest,
        request: Request,
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.style_profile_service.delete_imitation(
            context,
            imitation_id,
            payload.confirmation,
            required_header(request, "Idempotency-Key"),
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
        context = project_context(request, project_id, write=True)
        result = request.app.state.review_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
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

    @app.put("/api/v1/projects/{project_id}/cost-ledger/budget")
    def update_cost_ledger_budget(
        project_id: str, payload: CostBudgetUpdateRequest, request: Request
    ):
        """Set or clear daily/monthly AI budget caps (CNY) for this project."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.cost_ledger_service.set_budget(context, payload))

    def _card_ids(raw: str | None) -> list[str]:
        return [item.strip() for item in (raw or "").split(",") if item.strip()][:20]

    def _optional_entry_ids(raw: str | None) -> list[str] | None:
        if raw is None:
            return None
        return [item.strip() for item in raw.split(",") if item.strip()][:100]

    @app.get("/api/v1/projects/{project_id}/outline-ai/context-preview")
    def outline_ai_context_preview(
        project_id: str, request: Request,
        chapter_id: str = Query(..., alias="chapterId"),
        cards: str = Query(default=""),
        include_memo: bool | None = Query(default=None, alias="includeMemo"),
        entries: str | None = Query(default=None),
    ):
        """Show the planning snapshot for a detailed outline (no chapter body)."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.outline_ai_service.preview(
            context, chapter_id, _card_ids(cards),
            include_memo=include_memo,
            reference_entry_ids=_optional_entry_ids(entries),
        ))

    @app.post("/api/v1/projects/{project_id}/outline-ai/generate")
    def outline_ai_generate(project_id: str, payload: OutlineGenerateRequest, request: Request):
        """Return an advisory scene plan; nothing is stored or rewritten."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.outline_ai_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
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

    # ---- P0-1: selection-scoped AI rewrite (advisory, nothing persisted) ----

    @app.post("/api/v1/projects/{project_id}/rewrite/context-preview")
    def rewrite_context_preview(
        project_id: str, payload: RewritePreviewRequest, request: Request
    ):
        """Show exactly what a selection rewrite would send (no full chapter)."""

        require_startup_token(request)
        context = project_context(request, project_id)
        preview = request.app.state.rewrite_service.preview(
            context, payload.chapterId, payload.selection
        )
        return success(preview)

    @app.post("/api/v1/projects/{project_id}/rewrite/generate")
    def rewrite_generate(project_id: str, payload: RewriteGenerateRequest, request: Request):
        """Rewrite one selected excerpt; consent required, result never auto-applied."""

        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.rewrite_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=rewrite_generate project_id=%s chapter_id=%s action=%s model=%s tokens=%d",
            context.project_id, payload.chapterId, payload.action, result.model, result.totalTokens,
        )
        return success(result)

    # ---- P0-2: local compliance check + one-click formatting (no model) ----

    @app.post("/api/v1/projects/{project_id}/compliance/check")
    def compliance_check(project_id: str, payload: TextAuditRequest, request: Request):
        """Run deterministic local text checks; nothing is uploaded or stored."""

        require_startup_token(request)
        project_context(request, project_id)
        return success(request.app.state.compliance_service.check(payload))

    @app.post("/api/v1/projects/{project_id}/compliance/format")
    def compliance_format(project_id: str, payload: FormatRequest, request: Request):
        """Preview deterministic formatting; applying is done locally by the editor."""

        require_startup_token(request)
        project_context(request, project_id)
        return success(request.app.state.compliance_service.format(payload))

    # ---- P0-3: book metadata generators (title / synopsis candidates) ----

    @app.get("/api/v1/projects/{project_id}/book-meta/context-preview")
    def book_meta_context_preview(
        project_id: str, request: Request,
        cards: str = Query(default=""),
        include_memo: bool | None = Query(default=None, alias="includeMemo"),
        entries: str | None = Query(default=None),
    ):
        """Show what title / synopsis generation would send (outline + settings only)."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.book_meta_service.preview(
            context, _card_ids(cards),
            include_memo=include_memo,
            reference_entry_ids=_optional_entry_ids(entries),
        ))

    @app.post("/api/v1/projects/{project_id}/book-meta/generate")
    def book_meta_generate(
        project_id: str, payload: BookMetaGenerateRequest, request: Request
    ):
        """Return title / synopsis suggestions; adopting writes metadata explicitly."""

        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.book_meta_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=book_meta_generate project_id=%s kind=%s model=%s tokens=%d items=%d",
            context.project_id, payload.kind, result.model, result.totalTokens, len(result.items),
        )
        return success(result)

    # ---- P1-5: creative toolbox (golden opening / golden finger / names) ----

    @app.get("/api/v1/projects/{project_id}/creative/context-preview")
    def creative_context_preview(
        project_id: str, request: Request,
        cards: str = Query(default=""),
        include_memo: bool | None = Query(default=None, alias="includeMemo"),
        entries: str | None = Query(default=None),
    ):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.creative_service.preview(
            context, _card_ids(cards),
            include_memo=include_memo,
            reference_entry_ids=_optional_entry_ids(entries),
        ))

    @app.post("/api/v1/projects/{project_id}/creative/generate")
    def creative_generate(
        project_id: str, payload: CreativeGenerateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id)
        result = request.app.state.creative_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=creative_generate project_id=%s kind=%s model=%s tokens=%d items=%d",
            context.project_id, payload.kind, result.model, result.total_tokens, len(result.items),
        )
        return success(result)

    # ---- Standalone creative studio (app-level idea scratchpad, outside any project) ----

    @app.get("/api/v1/creative/studio")
    def get_creative_studio(request: Request):
        require_startup_token(request)
        return success(request.app.state.creative_studio_service.get_document())

    @app.put("/api/v1/creative/studio")
    def save_creative_studio(payload: CreativeStudioDraft, request: Request):
        require_write(request)
        return success(request.app.state.creative_studio_service.save_draft(payload))

    @app.post("/api/v1/creative/studio/context-preview")
    def preview_creative_studio(payload: CreativeStudioPreviewRequest, request: Request):
        require_startup_token(request)
        return success(request.app.state.creative_studio_service.preview(payload))

    @app.post("/api/v1/creative/studio/generate")
    def generate_creative_studio(
        payload: CreativeStudioGenerateRequest, request: Request
    ):
        require_write(request)
        result = request.app.state.creative_studio_service.generate(
            payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=creative_studio_generate kind=%s model=%s tokens=%d items=%d",
            payload.kind, result.model, result.total_tokens, len(result.items),
        )
        return success(result)

    @app.post("/api/v1/imports/preview")
    def preview_import(payload: DocumentImportRequest, request: Request):
        """Parse TXT / Markdown / DOCX in memory and return the chapter split."""

        require_write(request)
        return success(request.app.state.txt_import_service.preview_document(payload))

    @app.post("/api/v1/projects/{project_id}/imports/document", status_code=201)
    def import_document(project_id: str, payload: DocumentImportRequest, request: Request):
        """Split an uploaded TXT / Markdown / DOCX manuscript into chapters."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.txt_import_service.import_document(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=import_document project_id=%s filename_ext=%s chapters=%d words=%d",
            context.project_id, Path(payload.filename).suffix.lower() or "txt",
            result.chapter_count, result.total_words,
        )
        return success(result, 201)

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
            payload.include_outline,
            payload.include_settings,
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

    @app.put("/api/v1/projects/{project_id}/backup-settings")
    def update_backup_settings(
        project_id: str, payload: BackupSettingsUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.project_service.update_backup_settings(context, payload))

    @app.post("/api/v1/projects/{project_id}/auto-backups")
    def run_auto_backup(project_id: str, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.transfer_service.run_auto_backup(context)
        if result.ran:
            logging.getLogger("writing_workbench").info(
                "audit operation=auto_backup project_id=%s backup_id=%s",
                context.project_id, result.backup.backup_id if result.backup else "",
            )
        return success(result)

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

    @app.get("/api/v1/projects/{project_id}/memo")
    def get_memo(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.memo_service.get(context))

    @app.put("/api/v1/projects/{project_id}/memo")
    def update_memo(project_id: str, payload: MemoUpdateRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.memo_service.update(context, payload)
        return success(result)

    @app.get("/api/v1/projects/{project_id}/emergence")
    def get_emergence(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.emergence_service.get(context))

    @app.put("/api/v1/projects/{project_id}/emergence/state")
    def update_emergence_state(
        project_id: str, payload: EmergenceStateUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.emergence_service.update_state(context, payload))

    @app.post("/api/v1/projects/{project_id}/emergence/sync-characters")
    def sync_emergence_characters(
        project_id: str, payload: EmergenceSyncRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(
            request.app.state.emergence_service.sync_characters(context, payload)
        )

    @app.post("/api/v1/projects/{project_id}/emergence/preview")
    def generate_emergence_preview(
        project_id: str, payload: EmergenceGenerateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.emergence_service.generate_preview(
            context, payload, required_header(request, "Idempotency-Key")
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/emergence/preview/discard")
    def discard_emergence_preview(
        project_id: str, payload: EmergenceDiscardRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(
            request.app.state.emergence_service.discard_preview(context, payload)
        )

    @app.post("/api/v1/projects/{project_id}/emergence/adopt")
    def adopt_emergence_preview(
        project_id: str, payload: EmergenceAdoptRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.emergence_service.adopt(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=emergence_adopt project_id=%s chapter_id=%s candidate_id=%s",
            context.project_id, result.candidate.chapter_id, result.candidate.candidate_id,
        )
        return success(result)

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
        chapter_paths = request.app.state.chapter_service.path_issues(context)
        conflicts = request.app.state.chapter_service.conflict_copies(context)
        conflict_warning = [HealthIssue(
            severity="warning",
            code="CONFLICT_COPIES_PENDING",
            message=f"存在 {len(conflicts)} 个待处置的冲突副本，建议导出后清理。",
        )] if conflicts else []
        return success(HealthReport(
            issues=[
                *report.issues, *extra, *search, *summaries, *foreshadows,
                *consistency, *chapter_paths, *conflict_warning,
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

    # --- P1-4: AI 拆书 (app-level, outside every project and the shelf) ---

    @app.get("/api/v1/book-analyses")
    def list_book_analyses(request: Request):
        require_startup_token(request)
        return success(request.app.state.book_analysis_service.list())

    @app.post("/api/v1/book-analyses", status_code=201)
    def import_book_analysis(payload: BookAnalysisImportRequest, request: Request):
        require_write(request)
        result = request.app.state.book_analysis_service.import_reference(
            payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=book_analysis_import analysis_id=%s chars=%d chapters=%d",
            result.id, result.char_count, result.chapter_count,
        )
        return success(result, 201)

    @app.get("/api/v1/book-analyses/{analysis_id}")
    def get_book_analysis(analysis_id: str, request: Request):
        require_startup_token(request)
        return success(request.app.state.book_analysis_service.get(analysis_id))

    @app.get("/api/v1/book-analyses/{analysis_id}/context-preview")
    def book_analysis_context_preview(
        analysis_id: str,
        request: Request,
        instruction: str = Query(default="", max_length=500),
    ):
        require_startup_token(request)
        return success(
            request.app.state.book_analysis_service.context_preview(
                analysis_id, instruction
            )
        )

    @app.post("/api/v1/book-analyses/{analysis_id}/generate")
    def generate_book_analysis(
        analysis_id: str, payload: BookAnalysisGenerateRequest, request: Request
    ):
        require_write(request)
        result = request.app.state.book_analysis_service.generate(
            analysis_id, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=book_analysis_generate analysis_id=%s model=%s tokens=%d",
            analysis_id, result.model, result.total_tokens,
        )
        return success(result)

    @app.delete("/api/v1/book-analyses/{analysis_id}", status_code=204)
    def delete_book_analysis(
        analysis_id: str, payload: ConfirmationRequest, request: Request
    ):
        require_write(request)
        request.app.state.book_analysis_service.delete(
            analysis_id, payload.confirmation
        )
        return Response(status_code=204)

    @app.post("/api/v1/projects/{project_id}/book-analyses/{analysis_id}/convert")
    def convert_book_analysis(
        project_id: str,
        analysis_id: str,
        payload: BookAnalysisConvertRequest,
        request: Request,
    ):
        """Copy a saved analysis report into the project's bible and outline."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.book_analysis_convert_service.convert(
            context,
            analysis_id,
            payload,
            required_header(request, "Idempotency-Key"),
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=book_analysis_convert project_id=%s analysis_id=%s "
            "settings=%d characters=%d outline=%s",
            context.project_id, analysis_id, len(result.settings_created),
            len(result.characters_created), result.outline_created,
        )
        return success(result)

    # --- Studio local library: prompts, knowledge cards, UI preferences ---
    # App-level data under %LOCALAPPDATA%\\ShimoWritingWorkbench (not project data).

    @app.get("/api/v1/library/prompts")
    def list_prompts(request: Request):
        require_startup_token(request)
        return success(request.app.state.local_library_service.list_prompts())

    @app.post("/api/v1/library/prompts", status_code=201)
    def create_prompt(payload: PromptCardInput, request: Request):
        require_write(request)
        return success(request.app.state.local_library_service.create_prompt(payload), 201)

    @app.post("/api/v1/library/prompts/builtin")
    def restore_builtin_prompts(request: Request):
        require_write(request)
        return success(request.app.state.local_library_service.restore_builtin_prompts())

    @app.put("/api/v1/library/prompts/{prompt_id}")
    def update_prompt(prompt_id: str, payload: PromptCardInput, request: Request):
        require_write(request)
        return success(request.app.state.local_library_service.update_prompt(prompt_id, payload))

    @app.delete("/api/v1/library/prompts/{prompt_id}", status_code=204)
    def delete_prompt(prompt_id: str, payload: ConfirmationRequest, request: Request):
        require_write(request)
        request.app.state.local_library_service.delete_prompt(prompt_id, payload.confirmation)
        return Response(status_code=204)

    @app.get("/api/v1/library/knowledge-cards")
    def list_knowledge_cards(request: Request):
        require_startup_token(request)
        return success(request.app.state.local_library_service.list_knowledge_cards())

    @app.post("/api/v1/library/knowledge-cards", status_code=201)
    def create_knowledge_card(payload: KnowledgeCardInput, request: Request):
        require_write(request)
        return success(
            request.app.state.local_library_service.create_knowledge_card(payload), 201
        )

    @app.put("/api/v1/library/knowledge-cards/{card_id}")
    def update_knowledge_card(card_id: str, payload: KnowledgeCardInput, request: Request):
        require_write(request)
        return success(
            request.app.state.local_library_service.update_knowledge_card(card_id, payload)
        )

    @app.delete("/api/v1/library/knowledge-cards/{card_id}", status_code=204)
    def delete_knowledge_card(card_id: str, payload: ConfirmationRequest, request: Request):
        require_write(request)
        request.app.state.local_library_service.delete_knowledge_card(card_id, payload.confirmation)
        return Response(status_code=204)

    @app.get("/api/v1/preferences")
    def get_preferences(request: Request):
        require_startup_token(request)
        return success(request.app.state.local_library_service.get_preferences())

    @app.put("/api/v1/preferences")
    def update_preferences(payload: UiPreferencesUpdate, request: Request):
        require_write(request)
        return success(request.app.state.local_library_service.update_preferences(payload))

    # --- P2-9: recoverable trash (app-level, outside every project root) ---

    @app.get("/api/v1/trash")
    def list_trash(request: Request):
        require_startup_token(request)
        return success(request.app.state.trash_service.list_entries())

    @app.post("/api/v1/trash/{trash_id}/restore")
    def restore_trash(trash_id: str, request: Request):
        require_write(request)
        result = request.app.state.trash_service.restore(trash_id)
        logging.getLogger("writing_workbench").info(
            "audit operation=restore_trash trash_id=%s kind=%s", trash_id, result.kind,
        )
        return success(result)

    @app.delete("/api/v1/trash/{trash_id}", status_code=204)
    def delete_trash_permanent(trash_id: str, payload: ConfirmationRequest, request: Request):
        require_write(request)
        request.app.state.trash_service.delete_permanent(trash_id, payload.confirmation)
        return Response(status_code=204)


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
