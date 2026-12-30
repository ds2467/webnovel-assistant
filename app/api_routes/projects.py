"""Project, volume, chapter, recovery, snapshot and candidate routes."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Query, Request
from fastapi.responses import Response

from app.api_common import (
    EmptyRequest,
    _chapter_view,
    _serialize,
    parse_project_id,
    project_context,
    require_startup_token,
    require_write,
    required_header,
    success,
)
from app.models import *  # noqa: F401,F403
from app.api_routes.memory import schedule_auto_memory


def register_project_routes(app: FastAPI) -> None:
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
        parsed = parse_project_id(project_id)
        if "series_id" in payload.model_fields_set and payload.series_id:
            request.app.state.series_service.require_exists(payload.series_id)
        summary = request.app.state.project_service.update_metadata(parsed, payload)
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
    def save_chapter(
        project_id: str,
        chapter_id: str,
        payload: EmptyRequest,
        request: Request,
        background_tasks: BackgroundTasks,
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.chapter_service.save_chapter(
            context,
            chapter_id,
            required_header(request, "If-Match"),
            required_header(request, "Idempotency-Key"),
        )
        schedule_auto_memory(background_tasks, request, context, chapter_id, "save")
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
        background_tasks: BackgroundTasks,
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
        schedule_auto_memory(background_tasks, request, context, chapter_id, "adopt")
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
