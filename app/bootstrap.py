"""Application composition root."""

import os
from pathlib import Path
import secrets

from fastapi import FastAPI

from app.api import register_error_handlers, register_routes
from app.llm_credentials import CredentialStore
from app.llm_gateway import ModelGateway
from app.logging_config import configure_logging
from app.use_cases.book_analysis import BookAnalysisService
from app.use_cases.book_analysis_convert import BookAnalysisConvertService
from app.use_cases.book_templates import BookTemplateService
from app.use_cases.series import SeriesService
from app.use_cases.book_meta import BookMetaService
from app.use_cases.candidates import CandidateService
from app.use_cases.compliance import ComplianceService
from app.use_cases.creative import CreativeService
from app.use_cases.creative_studio import CreativeStudioService
from app.use_cases.continuation import ContinueService
from app.use_cases.cost_ledger import CostLedgerService
from app.use_cases.deflavor import DeflavorService
from app.use_cases.rewrite import RewriteService
from app.use_cases.draft import DraftService
from app.use_cases.emergence import EmergenceService
from app.use_cases.review import ReviewService
from app.use_cases.review_notes import ReviewNoteService
from app.use_cases.chapters import ChapterService
from app.use_cases.cloud_sync import CloudSyncService
from app.use_cases.cold_start import ColdStartService
from app.use_cases.consistency import ConsistencyService
from app.use_cases.consistency_review import ConsistencyReviewService
from app.storage.local_library import LocalLibraryStore
from app.storage.book_analysis import BookAnalysisStore
from app.storage.creative_studio import CreativeStudioStore
from app.storage.idempotency import IdempotencyStore
from app.storage.trash import TrashStore
from app.use_cases.execution import configure_default_idempotency_store
from app.use_cases.foreshadows import ForeshadowService
from app.use_cases.local_library import LocalLibraryService
from app.use_cases.marketplace import MarketplaceService
from app.use_cases.submissions import SubmissionService
from app.use_cases.memo import MemoService
from app.use_cases.outline_ai import OutlineAiService
from app.use_cases.outlines import OutlineService
from app.use_cases.projects import ProjectService
from app.use_cases.search import SearchService
from app.use_cases.settings import SettingService
from app.use_cases.style_profile import StyleProfileService
from app.use_cases.trash import TrashService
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
    app_data_dir: Path | None = None,
) -> FastAPI:
    """Build one local-only application with process-scoped services.

    ``app_data_dir`` overrides where app-level studio data (prompts, knowledge
    cards, UI preferences) is stored; defaults to %LOCALAPPDATA%\\ShimoWritingWorkbench.
    """

    configure_logging()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.startup_token = startup_token or secrets.token_urlsafe(32)
    app.state.csrf_token = csrf_token or secrets.token_urlsafe(32)
    # 2.0 model path: credentials live in LOCALAPPDATA, never in a project root.
    app.state.credential_store = CredentialStore()
    # Durable idempotency results for billable AI calls: mounted before any
    # service is built so every IdempotentExecutor() shares this app data store.
    app.state.idempotency_store = IdempotencyStore(app_data_dir)
    configure_default_idempotency_store(app.state.idempotency_store)
    app.state.cost_ledger_service = CostLedgerService()
    app.state.model_gateway = ModelGateway(
        app.state.credential_store, ledger=app.state.cost_ledger_service
    )
    app.state.trash_store = TrashStore(app_data_dir)
    app.state.trash_service = TrashService(app.state.trash_store)
    app.state.project_service = ProjectService(
        registry_path=project_registry_path, trash=app.state.trash_service
    )
    app.state.trash_service.bind_project_service(app.state.project_service)
    app.state.local_library_service = LocalLibraryService(LocalLibraryStore(app_data_dir))
    app.state.marketplace_service = MarketplaceService(LocalLibraryStore(app_data_dir))
    app.state.submission_service = SubmissionService()
    app.state.chapter_service = ChapterService(
        trash=app.state.trash_service, project_service=app.state.project_service
    )
    app.state.search_service = SearchService()
    app.state.setting_service = SettingService()
    app.state.memo_service = MemoService()
    app.state.cold_start_service = ColdStartService(app.state.setting_service)
    app.state.summary_service = SummaryService()
    app.state.foreshadow_service = ForeshadowService()
    app.state.consistency_service = ConsistencyService()
    app.state.consistency_ai_service = ConsistencyReviewService(
        app.state.model_gateway, app.state.consistency_service
    )
    app.state.outline_service = OutlineService()
    app.state.version_service = VersionService(app.state.chapter_service)
    app.state.candidate_service = CandidateService(
        app.state.chapter_service, app.state.version_service
    )
    app.state.style_profile_service = StyleProfileService(app.state.model_gateway)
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
    app.state.review_note_service = ReviewNoteService()
    app.state.outline_ai_service = OutlineAiService(
        app.state.model_gateway, app.state.local_library_service
    )
    app.state.deflavor_service = DeflavorService(
        app.state.model_gateway,
        app.state.candidate_service,
        app.state.style_profile_service,
    )
    app.state.rewrite_service = RewriteService(
        app.state.model_gateway,
        app.state.style_profile_service,
    )
    app.state.book_meta_service = BookMetaService(
        app.state.model_gateway,
        app.state.project_service,
        library=app.state.local_library_service,
    )
    app.state.emergence_service = EmergenceService(app.state.model_gateway)
    app.state.creative_service = CreativeService(
        app.state.model_gateway, app.state.project_service,
        library=app.state.local_library_service,
    )
    app.state.creative_studio_service = CreativeStudioService(
        CreativeStudioStore(app_data_dir), app.state.model_gateway,
        library=app.state.local_library_service,
    )
    app.state.book_analysis_service = BookAnalysisService(
        BookAnalysisStore(app_data_dir), app.state.model_gateway
    )
    app.state.book_analysis_convert_service = BookAnalysisConvertService(
        app.state.book_analysis_service,
        app.state.setting_service,
        app.state.outline_service,
    )
    app.state.book_template_service = BookTemplateService(
        LocalLibraryStore(app_data_dir),
        app.state.book_analysis_service,
        app.state.setting_service,
        app.state.outline_service,
    )
    app.state.series_service = SeriesService(
        LocalLibraryStore(app_data_dir),
        app.state.project_service,
        app.state.setting_service,
    )
    app.state.compliance_service = ComplianceService()
    app.state.transfer_service = TransferService(app.state.project_service)
    app.state.cloud_sync_service = CloudSyncService(app.state.project_service)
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
