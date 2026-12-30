"""Book analysis, prompt/knowledge library, preferences and trash routes."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Query, Request
from fastapi.responses import Response

from app.api_common import (
    project_context,
    require_startup_token,
    require_write,
    required_header,
    success,
)
from app.models import *  # noqa: F401,F403
from app.streaming import sse_generation


def register_library_routes(app: FastAPI) -> None:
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

    @app.post("/api/v1/book-analyses/{analysis_id}/generate/stream")
    def generate_book_analysis_stream(
        analysis_id: str, payload: BookAnalysisGenerateRequest, request: Request
    ):
        """SSE variant of the book-analysis generator."""

        require_write(request)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.book_analysis_service

        def run():
            result = service.generate(analysis_id, payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=book_analysis_generate analysis_id=%s model=%s tokens=%d",
                analysis_id, result.model, result.total_tokens,
            )
            return result

        return sse_generation(run)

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

    # --- P2-20: structured book-analysis templates (app-level) ---

    @app.get("/api/v1/book-templates")
    def list_book_templates(request: Request):
        require_startup_token(request)
        return success(request.app.state.book_template_service.list())

    @app.post("/api/v1/book-analyses/{analysis_id}/templates", status_code=201)
    def create_book_template(
        analysis_id: str, payload: BookTemplateCreateRequest, request: Request
    ):
        require_write(request)
        template = request.app.state.book_template_service.create_from_analysis(
            analysis_id, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=book_template_create template_id=%s analysis_id=%s",
            template.id, analysis_id,
        )
        return success(template, 201)

    @app.patch("/api/v1/book-templates/{template_id}")
    def update_book_template(
        template_id: str, payload: BookTemplateUpdateRequest, request: Request
    ):
        require_write(request)
        return success(request.app.state.book_template_service.update(template_id, payload))

    @app.delete("/api/v1/book-templates/{template_id}", status_code=204)
    def delete_book_template(
        template_id: str, payload: ConfirmationRequest, request: Request
    ):
        require_write(request)
        request.app.state.book_template_service.delete(template_id, payload.confirmation)
        return Response(status_code=204)

    @app.post("/api/v1/projects/{project_id}/book-templates/{template_id}/apply")
    def apply_book_template(
        project_id: str, template_id: str, payload: BookTemplateApplyRequest, request: Request
    ):
        require_write(request)
        context = project_context(request, project_id, write=True)
        result = request.app.state.book_template_service.apply(
            context, template_id, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=book_template_apply project_id=%s template_id=%s "
            "settings=%d characters=%d outline=%s",
            context.project_id, template_id, len(result.settings_created),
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

    # --- P2-19: multi-book series / shared worldview ---

    @app.get("/api/v1/series")
    def list_series(request: Request):
        require_startup_token(request)
        return success(request.app.state.series_service.list_views())

    @app.post("/api/v1/series", status_code=201)
    def create_series(payload: SeriesCreateRequest, request: Request):
        require_write(request)
        view = request.app.state.series_service.create(payload)
        logging.getLogger("writing_workbench").info(
            "audit operation=series_create series_id=%s", view.id,
        )
        return success(view, 201)

    @app.patch("/api/v1/series/{series_id}")
    def update_series(series_id: str, payload: SeriesUpdateRequest, request: Request):
        require_write(request)
        return success(request.app.state.series_service.update(series_id, payload))

    @app.delete("/api/v1/series/{series_id}", status_code=204)
    def delete_series(series_id: str, payload: ConfirmationRequest, request: Request):
        require_write(request)
        request.app.state.series_service.delete(series_id, payload.confirmation)
        return Response(status_code=204)

    @app.post("/api/v1/series/{series_id}/shared-entries", status_code=201)
    def add_series_shared_entry(
        series_id: str, payload: SeriesSharedEntryCreateRequest, request: Request
    ):
        require_write(request)
        return success(request.app.state.series_service.add_shared_entry(series_id, payload), 201)

    @app.delete("/api/v1/series/{series_id}/shared-entries/{entry_id}")
    def delete_series_shared_entry(series_id: str, entry_id: str, request: Request):
        require_write(request)
        return success(request.app.state.series_service.delete_shared_entry(series_id, entry_id))

    @app.post("/api/v1/projects/{project_id}/series/sync")
    def sync_series_to_project(project_id: str, request: Request):
        require_write(request)
        context = project_context(request, project_id, write=True)
        summary = request.app.state.project_service.summary_for(context.project_id)
        if not summary.series_id:
            raise BusinessRuleError("当前作品尚未加入任何系列")
        result = request.app.state.series_service.sync_to_project(
            context, summary.series_id, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=series_sync project_id=%s series_id=%s created=%d",
            context.project_id, result.series_id, len(result.entries_created),
        )
        return success(result)

    # --- P3-28: local template / plugin marketplace ---

    @app.get("/api/v1/marketplace")
    def get_marketplace(request: Request):
        require_startup_token(request)
        return success(request.app.state.marketplace_service.list_view())

    @app.post("/api/v1/marketplace/plugins", status_code=201)
    def import_marketplace_plugin(payload: PluginPackage, request: Request):
        require_write(request)
        view = request.app.state.marketplace_service.import_package(payload)
        logging.getLogger("writing_workbench").info(
            "audit operation=marketplace_import pack_id=%s version=%s",
            payload.id, payload.version,
        )
        return success(view, 201)

    @app.post("/api/v1/marketplace/packs/{pack_id}/install")
    def install_marketplace_pack(pack_id: str, request: Request):
        require_write(request)
        result = request.app.state.marketplace_service.install(pack_id)
        logging.getLogger("writing_workbench").info(
            "audit operation=marketplace_install pack_id=%s prompts=%d cards=%d",
            pack_id, result.prompts_added, result.cards_added,
        )
        return success(result)

    @app.delete("/api/v1/marketplace/packs/{pack_id}")
    def uninstall_marketplace_pack(
        pack_id: str, payload: ConfirmationRequest, request: Request
    ):
        require_write(request)
        return success(request.app.state.marketplace_service.uninstall(pack_id, payload.confirmation))

    @app.delete("/api/v1/marketplace/plugins/{pack_id}")
    def delete_marketplace_plugin(
        pack_id: str, payload: ConfirmationRequest, request: Request
    ):
        require_write(request)
        return success(request.app.state.marketplace_service.delete_package(pack_id, payload.confirmation))

    @app.post("/api/v1/marketplace/skills/generate")
    def generate_skill_pack(payload: SkillGenerateRequest, request: Request):
        require_write(request)
        result = request.app.state.skill_studio_service.generate(
            payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=skill_pack_generate model=%s tokens=%d prompts=%d cards=%d",
            result.model, result.total_tokens,
            len(result.package.prompts), len(result.package.knowledge_cards),
        )
        return success(result)

    @app.post("/api/v1/marketplace/skills/generate/stream")
    def generate_skill_pack_stream(payload: SkillGenerateRequest, request: Request):
        """SSE variant of the skill-pack generator."""

        require_write(request)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.skill_studio_service

        def run():
            result = service.generate(payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=skill_pack_generate model=%s tokens=%d prompts=%d cards=%d",
                result.model, result.total_tokens,
                len(result.package.prompts), len(result.package.knowledge_cards),
            )
            return result

        return sse_generation(run)

    @app.get("/api/v1/marketplace/packs/{pack_id}/export")
    def export_marketplace_pack(pack_id: str, request: Request):
        require_startup_token(request)
        return success(request.app.state.marketplace_service.export_package(pack_id))

    # --- B4: online skill marketplace (proxied to the central service) ---

    @app.get("/api/v1/marketplace/online")
    def get_online_marketplace(
        request: Request,
        query: str = Query(default="", max_length=100),
        tag: str = Query(default="", max_length=30),
        sort: str = Query(default="hot", max_length=16),
    ):
        require_startup_token(request)
        return success(
            request.app.state.online_market_service.list(query=query, tag=tag, sort=sort)
        )

    @app.post("/api/v1/marketplace/online/publish")
    def publish_online_pack(payload: OnlinePackPublishLocalRequest, request: Request):
        require_write(request)
        result = request.app.state.online_market_service.publish(payload.pack_id)
        logging.getLogger("writing_workbench").info(
            "audit operation=online_market_publish pack_id=%s version=%s",
            result.pack.id, result.pack.version,
        )
        return success(result)

    @app.post("/api/v1/marketplace/online/packs/{pack_id}/install")
    def install_online_pack(pack_id: str, request: Request):
        require_write(request)
        result = request.app.state.online_market_service.install(pack_id)
        logging.getLogger("writing_workbench").info(
            "audit operation=online_market_install pack_id=%s prompts=%d cards=%d downloads=%d",
            result.pack_id, result.prompts_added, result.cards_added, result.downloads,
        )
        return success(result)

    @app.post("/api/v1/marketplace/online/packs/{pack_id}/ratings")
    def rate_online_pack(
        pack_id: str, payload: OnlinePackRatingRequest, request: Request
    ):
        require_write(request)
        result = request.app.state.online_market_service.rate(pack_id, payload)
        logging.getLogger("writing_workbench").info(
            "audit operation=online_market_rate pack_id=%s stars=%s average=%.2f count=%d",
            pack_id, payload.stars, result.rating_average, result.rating_count,
        )
        return success(result)

    @app.delete("/api/v1/marketplace/online/packs/{pack_id}")
    def unpublish_online_pack(
        pack_id: str, payload: OnlinePackUnpublishRequest, request: Request
    ):
        require_write(request)
        result = request.app.state.online_market_service.unpublish(
            pack_id, payload.confirmation
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=online_market_unpublish pack_id=%s", pack_id,
        )
        return success(result)
