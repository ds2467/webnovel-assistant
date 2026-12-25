"""Import/export, backup, memo, emergence, bible, materials, search, summaries, foreshadow, health, outline and card routes."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query, Request

from app.api_common import (
    project_context,
    require_startup_token,
    require_write,
    required_header,
    success,
)
from app.models import *  # noqa: F401,F403


def register_settings_routes(app: FastAPI) -> None:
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

    @app.get("/api/v1/projects/{project_id}/memos")
    def list_memos(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.memo_service.list_items(context))

    @app.post("/api/v1/projects/{project_id}/memos", status_code=201)
    def create_memo(project_id: str, payload: MemoCreateRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.memo_service.create(context, payload))

    @app.put("/api/v1/projects/{project_id}/memos/{memo_id}")
    def update_memo_item(project_id: str, memo_id: str, payload: MemoItemUpdateRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.memo_service.update_item(context, memo_id, payload))

    @app.delete("/api/v1/projects/{project_id}/memos/{memo_id}")
    def delete_memo_item(project_id: str, memo_id: str, payload: MemoDeleteRequest, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.memo_service.delete_item(context, memo_id, payload))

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
        # Rebuilding replaces the project's disposable index file, which is a
        # write inside the project root and must honor the read-only gate.
        context = project_context(request, project_id, write=True)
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

    # --- P2-17: server-assisted semantic consistency review (rules + AI) ---

    @app.get("/api/v1/projects/{project_id}/consistency-checks/ai/context-preview")
    def consistency_ai_context_preview(
        project_id: str, request: Request,
        chapter_id: str | None = Query(default=None, alias="chapterId", pattern=r"^c-[0-9]+$"),
    ):
        """Show exactly what an AI consistency review would send."""

        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.consistency_ai_service.preview(context, chapter_id))

    @app.post("/api/v1/projects/{project_id}/consistency-checks/ai")
    def check_consistency_with_ai(
        project_id: str, payload: ConsistencyAiCheckRequest, request: Request
    ):
        """Return rule findings plus advisory model suspicious points; persists nothing."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.consistency_ai_service.check(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=consistency_ai_check project_id=%s chapter_id=%s model=%s "
            "tokens=%d findings=%d rules=%d",
            context.project_id, payload.chapter_id or "book", result.model,
            result.total_tokens, len(result.findings), len(result.rule_report.issues),
        )
        return success(result)

    # --- P3-23: cloud sync through a user-authorized sync folder ---

    @app.get("/api/v1/projects/{project_id}/cloud-sync")
    def get_cloud_sync_status(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.cloud_sync_service.status(context))

    @app.put("/api/v1/projects/{project_id}/cloud-sync/config")
    def configure_cloud_sync(
        project_id: str, payload: CloudSyncConfigRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.cloud_sync_service.configure(context, payload))

    @app.post("/api/v1/projects/{project_id}/cloud-sync/push", status_code=201)
    def push_cloud_sync(project_id: str, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.cloud_sync_service.push(context)
        logging.getLogger("writing_workbench").info(
            "audit operation=cloud_sync_push project_id=%s backup_id=%s",
            context.project_id, result.backup_id,
        )
        return success(result, 201)

    @app.post("/api/v1/projects/{project_id}/cloud-sync/pull", status_code=201)
    def pull_cloud_sync(
        project_id: str, payload: CloudSyncPullRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.cloud_sync_service.pull(context, payload)
        logging.getLogger("writing_workbench").info(
            "audit operation=cloud_sync_pull project_id=%s backup_id=%s destination=%s",
            context.project_id, result.backup_id, payload.destination,
        )
        return success(result, 201)

    # --- P3-26: collaborative review notes and shareable review packages ---

    @app.get("/api/v1/projects/{project_id}/review-notes")
    def list_review_notes(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.review_note_service.get(context))

    @app.post("/api/v1/projects/{project_id}/review-notes", status_code=201)
    def create_review_note(
        project_id: str, payload: ReviewNoteCreateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.review_note_service.add(context, payload)
        logging.getLogger("writing_workbench").info(
            "audit operation=review_note_add project_id=%s chapter_id=%s",
            context.project_id, payload.chapter_id,
        )
        return success(result, 201)

    @app.get("/api/v1/projects/{project_id}/review-notes/package")
    def export_review_notes_package(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        name = request.app.state.project_service.config_for(context.project_id).name
        return success(request.app.state.review_note_service.export_package(context, name))

    @app.post("/api/v1/projects/{project_id}/review-notes/import")
    def import_review_notes(
        project_id: str, payload: ReviewNotesImportRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.review_note_service.import_notes(context, payload)
        logging.getLogger("writing_workbench").info(
            "audit operation=review_note_import project_id=%s imported=%d skipped=%d",
            context.project_id, result.imported, result.skipped,
        )
        return success(result)

    @app.patch("/api/v1/projects/{project_id}/review-notes/{note_id}")
    def update_review_note(
        project_id: str, note_id: str, payload: ReviewNoteUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.review_note_service.update(context, note_id, payload))

    @app.delete("/api/v1/projects/{project_id}/review-notes/{note_id}")
    def delete_review_note(project_id: str, note_id: str, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.review_note_service.delete(context, note_id))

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

    # --- P3-27: per-project submission ledger ---

    @app.get("/api/v1/projects/{project_id}/submissions")
    def list_submissions(project_id: str, request: Request):
        require_startup_token(request)
        context = project_context(request, project_id)
        return success(request.app.state.submission_service.get(context))

    @app.post("/api/v1/projects/{project_id}/submissions", status_code=201)
    def create_submission(
        project_id: str, payload: SubmissionCreateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.submission_service.create(context, payload)
        logging.getLogger("writing_workbench").info(
            "audit operation=submission_create project_id=%s platform=%s status=%s",
            context.project_id, payload.platform.strip(), payload.status,
        )
        return success(result, 201)

    @app.patch("/api/v1/projects/{project_id}/submissions/{submission_id}")
    def update_submission(
        project_id: str, submission_id: str, payload: SubmissionUpdateRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.submission_service.update(context, submission_id, payload))

    @app.delete("/api/v1/projects/{project_id}/submissions/{submission_id}")
    def delete_submission(project_id: str, submission_id: str, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        return success(request.app.state.submission_service.delete(context, submission_id))
