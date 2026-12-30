"""Style profile, model gateway, AI generation, compliance and creative studio routes."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Query, Request

from app.api_common import (
    project_context,
    require_startup_token,
    require_write,
    required_header,
    success,
)
from app.models import *  # noqa: F401,F403
from app.streaming import sse_generation


def register_writing_routes(app: FastAPI) -> None:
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
        # The model call records usage in the project's cost ledger, so this
        # endpoint writes inside the project root and must honor the read-only gate.
        context = project_context(request, project_id, write=True)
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

    def _reject_client_model_config(request: Request) -> None:
        if getattr(request.app.state, "app_mode", "personal") == "client":
            raise BusinessRuleError(
                "客户端模式由中心统一管理 AI 模型，请在账号菜单的「AI 服务」中申请开通"
            )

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
        _reject_client_model_config(request)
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

    @app.put("/api/v1/model/profiles/{profile_id}")
    def save_model_profile(
        profile_id: str, payload: ModelProfileSaveRequest, request: Request
    ):
        require_write(request)
        _reject_client_model_config(request)
        from app.llm_credentials import ModelConfig

        config = ModelConfig.normalize(payload.provider, payload.baseUrl, payload.model)
        request.app.state.credential_store.save_profile(
            profile_id, payload.name, config, payload.apiKey
        )
        return success(ModelConfigView(**request.app.state.model_gateway.config_view()))

    @app.post("/api/v1/model/profiles/{profile_id}/activate")
    def activate_model_profile(profile_id: str, request: Request):
        require_write(request)
        _reject_client_model_config(request)
        request.app.state.credential_store.activate_profile(profile_id)
        return success(ModelConfigView(**request.app.state.model_gateway.config_view()))

    @app.delete("/api/v1/model/profiles/{profile_id}")
    def delete_model_profile(profile_id: str, request: Request):
        require_write(request)
        _reject_client_model_config(request)
        request.app.state.credential_store.delete_profile(profile_id)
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

    @app.post("/api/v1/projects/{project_id}/draft/generate/stream")
    def draft_generate_stream(project_id: str, payload: DraftGenerateRequest, request: Request):
        """SSE variant: delta frames while the model writes, then the candidate.

        Consent, idempotency, filtering and the cost ledger are identical to
        the blocking endpoint; only the transport differs.
        """

        require_write(request)
        context = project_context(request, project_id, write=True)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.draft_service

        def run():
            result = service.generate(context, payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=draft_generate project_id=%s chapter_id=%s model=%s tokens=%d",
                context.project_id, payload.chapterId, result.model, result.totalTokens,
            )
            return result

        return sse_generation(run)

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

    @app.post("/api/v1/projects/{project_id}/continue/generate/stream")
    def continue_generate_stream(project_id: str, payload: ContinueGenerateRequest, request: Request):
        """SSE variant of continuation generation."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.continue_service

        def run():
            result = service.generate(context, payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=continue_generate project_id=%s chapter_id=%s model=%s tokens=%d",
                context.project_id, payload.chapterId, result.model, result.totalTokens,
            )
            return result

        return sse_generation(run)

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

    @app.post("/api/v1/projects/{project_id}/review/generate/stream")
    def review_generate_stream(project_id: str, payload: ReviewGenerateRequest, request: Request):
        """SSE variant of AI review generation (raw model progress, final findings)."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.review_service

        def run():
            result = service.generate(context, payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=review_generate project_id=%s chapter_id=%s model=%s tokens=%d findings=%d",
                context.project_id, payload.chapterId, result.model, result.totalTokens, len(result.findings),
            )
            return result

        return sse_generation(run)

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

    @app.post("/api/v1/projects/{project_id}/outline-ai/generate/stream")
    def outline_ai_generate_stream(project_id: str, payload: OutlineGenerateRequest, request: Request):
        """SSE variant of the AI detailed-outline generator."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.outline_ai_service

        def run():
            result = service.generate(context, payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=outline_ai_generate project_id=%s chapter_id=%s model=%s tokens=%d scenes=%d",
                context.project_id, payload.chapterId, result.model, result.totalTokens, len(result.scenes),
            )
            return result

        return sse_generation(run)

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

    @app.post("/api/v1/projects/{project_id}/deflavor/generate/stream")
    def deflavor_generate_stream(project_id: str, payload: DeflavorGenerateRequest, request: Request):
        """SSE variant of de-flavoring (AI candidate rewrite)."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.deflavor_service

        def run():
            result = service.generate(context, payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=deflavor_generate project_id=%s chapter_id=%s model=%s tokens=%d",
                context.project_id, payload.chapterId, result.model, result.totalTokens,
            )
            return result

        return sse_generation(run)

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
        context = project_context(request, project_id, write=True)
        result = request.app.state.rewrite_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=rewrite_generate project_id=%s chapter_id=%s action=%s model=%s tokens=%d",
            context.project_id, payload.chapterId, payload.action, result.model, result.totalTokens,
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/rewrite/generate/stream")
    def rewrite_generate_stream(project_id: str, payload: RewriteGenerateRequest, request: Request):
        """SSE variant of selection-scoped rewrite (still never auto-applied)."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.rewrite_service

        def run():
            result = service.generate(context, payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=rewrite_generate project_id=%s chapter_id=%s action=%s model=%s tokens=%d",
                context.project_id, payload.chapterId, payload.action, result.model, result.totalTokens,
            )
            return result

        return sse_generation(run)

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
        context = project_context(request, project_id, write=True)
        result = request.app.state.book_meta_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=book_meta_generate project_id=%s kind=%s model=%s tokens=%d items=%d",
            context.project_id, payload.kind, result.model, result.totalTokens, len(result.items),
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/book-meta/generate/stream")
    def book_meta_generate_stream(
        project_id: str, payload: BookMetaGenerateRequest, request: Request
    ):
        """SSE variant of the title / synopsis generator."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.book_meta_service

        def run():
            result = service.generate(context, payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=book_meta_generate project_id=%s kind=%s model=%s tokens=%d items=%d",
                context.project_id, payload.kind, result.model, result.totalTokens, len(result.items),
            )
            return result

        return sse_generation(run)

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
        context = project_context(request, project_id, write=True)
        result = request.app.state.creative_service.generate(
            context, payload, required_header(request, "Idempotency-Key")
        )
        logging.getLogger("writing_workbench").info(
            "audit operation=creative_generate project_id=%s kind=%s model=%s tokens=%d items=%d",
            context.project_id, payload.kind, result.model, result.total_tokens, len(result.items),
        )
        return success(result)

    @app.post("/api/v1/projects/{project_id}/creative/generate/stream")
    def creative_generate_stream(
        project_id: str, payload: CreativeGenerateRequest, request: Request
    ):
        """SSE variant of the creative toolbox generator."""

        require_write(request)
        context = project_context(request, project_id, write=True)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.creative_service

        def run():
            result = service.generate(context, payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=creative_generate project_id=%s kind=%s model=%s tokens=%d items=%d",
                context.project_id, payload.kind, result.model, result.total_tokens, len(result.items),
            )
            return result

        return sse_generation(run)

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

    def _studio_ledger_context(request: Request):
        from types import SimpleNamespace

        return SimpleNamespace(root=request.app.state.creative_studio_service.root)

    @app.get("/api/v1/creative/studio/cost-ledger")
    def get_creative_studio_cost_ledger(request: Request):
        require_startup_token(request)
        return success(request.app.state.cost_ledger_service.view(
            _studio_ledger_context(request)
        ))

    @app.put("/api/v1/creative/studio/cost-ledger/budget")
    def update_creative_studio_budget(
        payload: CostBudgetUpdateRequest, request: Request
    ):
        require_write(request)
        return success(request.app.state.cost_ledger_service.set_budget(
            _studio_ledger_context(request), payload
        ))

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

    @app.post("/api/v1/creative/studio/generate/stream")
    def generate_creative_studio_stream(
        payload: CreativeStudioGenerateRequest, request: Request
    ):
        """SSE variant of the standalone creative-studio generator."""

        require_write(request)
        key = required_header(request, "Idempotency-Key")
        service = request.app.state.creative_studio_service

        def run():
            result = service.generate(payload, key)
            logging.getLogger("writing_workbench").info(
                "audit operation=creative_studio_generate kind=%s model=%s tokens=%d items=%d",
                payload.kind, result.model, result.total_tokens, len(result.items),
            )
            return result

        return sse_generation(run)
