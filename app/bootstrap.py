"""Application composition root."""

import os
from pathlib import Path
import secrets

from fastapi import FastAPI

from app.api import register_error_handlers, register_routes
from app.llm_credentials import CredentialStore
from app.llm_gateway import ModelGateway
from app.logging_config import configure_logging
from app.use_cases.candidates import CandidateService
from app.use_cases.continuation import ContinueService
from app.use_cases.cost_ledger import CostLedgerService
from app.use_cases.deflavor import DeflavorService
from app.use_cases.draft import DraftService
from app.use_cases.review import ReviewService
from app.use_cases.chapters import ChapterService
from app.use_cases.cold_start import ColdStartService
from app.use_cases.consistency import ConsistencyService
from app.use_cases.foreshadows import ForeshadowService
from app.use_cases.outline_ai import OutlineAiService
from app.use_cases.outlines import OutlineService
from app.use_cases.projects import ProjectService
from app.use_cases.search import SearchService
from app.use_cases.settings import SettingService
from app.use_cases.style_profile import StyleProfileService
from app.use_cases.summaries import SummaryService
from app.use_cases.transfers import TransferService
from app.use_cases.txt_import import TxtImportService
from app.use_cases.versions import VersionService
from app.use_cases.workspace import WorkspaceService
from app.ui import register_ui


def default_project_registry_path() -> Path:
    """Locate the rebuildable project discovery cache in user application data."""

    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    return base / "ShimoWritingWorkbench" / "projects.json"


def create_app(
    startup_token: str | None = None,
    csrf_token: str | None = None,
    project_registry_path: Path | None = None,
) -> FastAPI:
    """Build one local-only application with process-scoped services."""

    configure_logging()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.startup_token = startup_token or secrets.token_urlsafe(32)
    app.state.csrf_token = csrf_token or secrets.token_urlsafe(32)
    app.state.project_service = ProjectService(registry_path=project_registry_path)
    app.state.chapter_service = ChapterService()
    app.state.search_service = SearchService()
    app.state.setting_service = SettingService()
    app.state.cold_start_service = ColdStartService(app.state.setting_service)
    app.state.summary_service = SummaryService()
    app.state.foreshadow_service = ForeshadowService()
    app.state.consistency_service = ConsistencyService()
    app.state.outline_service = OutlineService()
    app.state.version_service = VersionService(app.state.chapter_service)
    app.state.candidate_service = CandidateService(
        app.state.chapter_service, app.state.version_service
    )
    app.state.style_profile_service = StyleProfileService()
    # 2.0 model path: credentials live in LOCALAPPDATA, never in a project root.
    app.state.credential_store = CredentialStore()
    app.state.cost_ledger_service = CostLedgerService()
    app.state.model_gateway = ModelGateway(
        app.state.credential_store, ledger=app.state.cost_ledger_service
    )
    app.state.draft_service = DraftService(
        app.state.model_gateway,
        app.state.candidate_service,
        app.state.style_profile_service,
    )
    app.state.continue_service = ContinueService(
        app.state.model_gateway,
        app.state.candidate_service,
        app.state.style_profile_service,
    )
    app.state.review_service = ReviewService(app.state.model_gateway)
    app.state.outline_ai_service = OutlineAiService(app.state.model_gateway)
    app.state.deflavor_service = DeflavorService(
        app.state.model_gateway,
        app.state.candidate_service,
        app.state.style_profile_service,
    )
    app.state.transfer_service = TransferService(app.state.project_service)
    app.state.txt_import_service = TxtImportService()
    app.state.workspace_service = WorkspaceService(
        app.state.project_service,
        app.state.chapter_service,
        app.state.setting_service,
        app.state.outline_service,
        app.state.summary_service,
        app.state.foreshadow_service,
        app.state.consistency_service,
    )
    register_error_handlers(app)
    register_routes(app)
    register_ui(app)
    return app


app = create_app()
