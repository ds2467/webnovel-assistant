"""Application composition root."""

from contextlib import asynccontextmanager
import os
from pathlib import Path
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api import register_error_handlers, register_routes
from app.api_routes.ai_service import register_ai_service_routes
from app.api_routes.central import register_central_routes
from app.api_routes.central_market import register_central_market_routes
from app.api_routes.checkup import register_checkup_routes
from app.api_routes.local_auth import register_local_auth_routes
from app.api_routes.update import register_update_routes
from app.updater import UpdateService
from app.llm_credentials import CredentialStore
from app.llm_gateway import ModelGateway
from app.logging_config import configure_logging
from app.storage.central_db import CentralDB
from app.use_cases.book_analysis import BookAnalysisService
from app.use_cases.book_analysis_convert import BookAnalysisConvertService
from app.use_cases.book_templates import BookTemplateService
from app.use_cases.central_auth import CentralAuthService
from app.use_cases.central_gateway import CentralGatewayClient
from app.use_cases.central_market import CentralMarketService
from app.use_cases.central_models import CentralModelService
from app.use_cases.checkup import CheckupService
from app.use_cases.client_auth import ClientSessionService, LOCAL_SESSION_COOKIE
from app.use_cases.online_market import OnlineMarketService
from app.use_cases.client_stats import ClientStatsService, DEFAULT_REPORT_INTERVAL_SECONDS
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
from app.use_cases.chapter_sync import ChapterSyncService
from app.use_cases.cloud_sync import CloudSyncService
from app.use_cases.cold_start import ColdStartService
from app.use_cases.consistency import ConsistencyService
from app.use_cases.consistency_review import ConsistencyReviewService
from app.storage.local_library import LocalLibraryStore, default_app_data_dir
from app.storage.book_analysis import BookAnalysisStore
from app.storage.creative_studio import CreativeStudioStore
from app.storage.idempotency import IdempotencyStore
from app.storage.trash import TrashStore
from app.use_cases.execution import configure_default_idempotency_store
from app.use_cases.foreshadows import ForeshadowService
from app.use_cases.local_library import LocalLibraryService
from app.use_cases.marketplace import MarketplaceService
from app.use_cases.memory import MemoryService
from app.use_cases.skill_studio import SkillStudioService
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
from app.ui import register_admin_ui, register_ui
from app.user_context import reset_current_user_id, set_current_user_id

APP_MODES = ("personal", "client", "central")


def default_project_registry_path() -> Path:
    """Locate the rebuildable project discovery cache in user application data."""

    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    return base / "ShimoWritingWorkbench" / "projects.json"


def get_app_mode() -> str:
    mode = os.environ.get("APP_MODE", "personal").strip().lower()
    if mode not in APP_MODES:
        raise ValueError(
            f"无效的 APP_MODE：{mode!r}；可选值：{', '.join(APP_MODES)}"
        )
    return mode


def _register_client_auth_middleware(app: FastAPI) -> None:
    """Resolve the local login cookie and bind per-request account scope."""

    @app.middleware("http")
    async def client_auth_scope(request: Request, call_next):
        token = request.cookies.get(LOCAL_SESSION_COOKIE, "")
        path = request.url.path
        # Static assets and login/status endpoints only need the local session;
        # avoid a central round trip on every asset request when central is down.
        needs_remote_check = path.startswith("/api/v1/") or path == "/api/auth/me"
        resolver = (
            app.state.client_session_service.resolve_checked
            if needs_remote_check
            else app.state.client_session_service.resolve
        )
        record = await run_in_threadpool(resolver, token) if token else None
        user = record.get("user") if isinstance(record, dict) else None
        request.state.client_user = user
        request.state.client_record = record
        context_token = set_current_user_id(user.get("id") if user else None)
        try:
            if path.startswith("/api/v1/") and not user:
                return JSONResponse(
                    status_code=401,
                    content={
                        "code": "SESSION_UNAUTHENTICATED",
                        "message": "请先登录",
                        "data": None,
                    },
                )
            if (
                path.startswith("/api/v1/")
                and isinstance(user, dict)
                and (user.get("must_change_password") or user.get("mustChangePassword"))
            ):
                return JSONResponse(
                    status_code=403,
                    content={
                        "code": "PASSWORD_CHANGE_REQUIRED",
                        "message": "请先修改临时密码",
                        "data": None,
                    },
                )
            response = await call_next(request)
            stats_service = getattr(app.state, "client_stats_service", None)
            if (
                stats_service is not None
                and record
                and request.method in ("POST", "PUT", "PATCH", "DELETE")
                and path.startswith("/api/v1/")
                and response.status_code < 400
            ):
                # Debounced and non-blocking: saving never waits on stats.
                stats_service.notify(record, path)
            return response
        finally:
            reset_current_user_id(context_token)


def create_app(
    startup_token: str | None = None,
    csrf_token: str | None = None,
    project_registry_path: Path | None = None,
    app_data_dir: Path | None = None,
    app_mode: str | None = None,
    server_data_dir: Path | None = None,
    central_url: str | None = None,
    central_model_transport=None,
    central_model_stream_transport=None,
    proxy_headers: bool | None = None,
    trusted_proxies: list[str] | None = None,
    setup_token: str | None = None,
    central_standalone: bool = False,
) -> FastAPI:
    """Build one application in personal, client or central mode.

    ``app_data_dir`` overrides where local app-level data is stored; defaults
    to %LOCALAPPDATA%\\ShimoWritingWorkbench. ``server_data_dir`` stores the
    central SQLite database in central mode.
    """

    configure_logging()
    mode = (app_mode or get_app_mode()).strip().lower()
    if mode not in APP_MODES:
        raise ValueError(
            f"无效的 app_mode：{mode!r}；可选值：{', '.join(APP_MODES)}"
        )
    base_dir = Path(app_data_dir) if app_data_dir is not None else default_app_data_dir()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            service = getattr(_app.state, "client_stats_service", None)
            if service is not None:
                try:
                    await run_in_threadpool(service.report_active_sessions)
                except Exception:  # noqa: BLE001 - shutdown must stay best effort
                    pass
                service.stop()

    app = FastAPI(
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan if mode == "client" else None,
    )
    app.state.app_mode = mode

    if mode == "central":
        from app.central_proxy import parse_trusted_proxies, proxy_headers_enabled

        data_dir = Path(server_data_dir) if server_data_dir is not None else base_dir / "central"
        app.state.central_data_dir = data_dir
        central_db = CentralDB(data_dir / "central.db")
        app.state.central_db = central_db
        app.state.central_standalone = bool(central_standalone)
        app.state.central_auth_service = CentralAuthService(
            central_db, standalone=central_standalone
        )
        app.state.central_model_service = CentralModelService(
            central_db,
            transport=central_model_transport,
            stream_transport=central_model_stream_transport,
        )
        app.state.central_market_service = CentralMarketService(central_db)
        app.state.proxy_headers = (
            proxy_headers_enabled() if proxy_headers is None else bool(proxy_headers)
        )
        app.state.trusted_proxies = parse_trusted_proxies(trusted_proxies)
        app.state.setup_token = (
            setup_token
            if setup_token is not None
            else os.environ.get("SHIMO_SETUP_TOKEN", "")
        )
        register_error_handlers(app)
        register_central_routes(app)
        register_central_market_routes(app)
        register_admin_ui(app)
        return app

    per_user = mode == "client"
    app.state.startup_token = startup_token or secrets.token_urlsafe(32)
    app.state.csrf_token = csrf_token or secrets.token_urlsafe(32)
    app.state.client_base_dir = base_dir
    app.state.update_service = UpdateService(base_dir)
    # 2.0 model path: credentials live in LOCALAPPDATA, never in a project root.
    # In client mode they are further isolated per user account.
    app.state.credential_store = CredentialStore(base_dir=base_dir, per_user=per_user)
    # Durable idempotency results for billable AI calls: mounted before any
    # service is built so every IdempotentExecutor() shares this app data store.
    app.state.idempotency_store = IdempotencyStore(base_dir, per_user=per_user)
    configure_default_idempotency_store(app.state.idempotency_store)
    app.state.cost_ledger_service = CostLedgerService()
    app.state.model_gateway = ModelGateway(
        app.state.credential_store, ledger=app.state.cost_ledger_service
    )
    app.state.trash_store = TrashStore(base_dir, per_user=per_user)
    app.state.trash_service = TrashService(app.state.trash_store)
    app.state.project_service = ProjectService(
        registry_path=project_registry_path, trash=app.state.trash_service
    )
    app.state.trash_service.bind_project_service(app.state.project_service)
    local_library_store = LocalLibraryStore(base_dir, per_user=per_user)
    app.state.local_library_service = LocalLibraryService(local_library_store)
    app.state.marketplace_service = MarketplaceService(local_library_store)
    app.state.skill_studio_service = SkillStudioService(
        local_library_store,
        app.state.marketplace_service,
        app.state.model_gateway,
    )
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
    app.state.memory_service = MemoryService(
        app.state.model_gateway,
        app.state.setting_service,
        app.state.foreshadow_service,
        app.state.search_service,
    )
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
        CreativeStudioStore(base_dir, per_user=per_user), app.state.model_gateway,
        library=app.state.local_library_service,
    )
    app.state.book_analysis_service = BookAnalysisService(
        BookAnalysisStore(base_dir, per_user=per_user), app.state.model_gateway
    )
    app.state.book_analysis_convert_service = BookAnalysisConvertService(
        app.state.book_analysis_service,
        app.state.setting_service,
        app.state.outline_service,
    )
    app.state.book_template_service = BookTemplateService(
        LocalLibraryStore(base_dir, per_user=per_user),
        app.state.book_analysis_service,
        app.state.setting_service,
        app.state.outline_service,
    )
    app.state.series_service = SeriesService(
        LocalLibraryStore(base_dir, per_user=per_user),
        app.state.project_service,
        app.state.setting_service,
    )
    app.state.compliance_service = ComplianceService()
    app.state.transfer_service = TransferService(app.state.project_service)
    app.state.cloud_sync_service = CloudSyncService(app.state.project_service)
    app.state.chapter_sync_service = ChapterSyncService(
        app.state.project_service, app.state.chapter_service
    )
    app.state.checkup_service = CheckupService()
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
    if mode == "client":
        resolved_central_url = (
            central_url
            if central_url is not None
            else os.environ.get("SHIMO_CENTRAL_URL", "")
        )
        app.state.central_url = resolved_central_url
        app.state.client_session_service = ClientSessionService(
            base_dir, resolved_central_url
        )
        try:
            stats_interval = float(
                os.environ.get(
                    "SHIMO_STATS_INTERVAL_SECONDS",
                    str(DEFAULT_REPORT_INTERVAL_SECONDS),
                )
            )
        except ValueError:
            stats_interval = DEFAULT_REPORT_INTERVAL_SECONDS
        app.state.client_stats_service = ClientStatsService(
            base_dir,
            app.state.project_service,
            app.state.client_session_service,
            interval_seconds=stats_interval,
        )
        app.state.central_gateway_client = CentralGatewayClient(
            app.state.client_session_service
        )
        app.state.model_gateway.set_remote(app.state.central_gateway_client)
        app.state.client_stats_service.start()
        _register_client_auth_middleware(app)
    app.state.online_market_service = OnlineMarketService(
        app.state.marketplace_service,
        getattr(app.state, "client_session_service", None),
    )
    register_error_handlers(app)
    register_routes(app)
    register_local_auth_routes(app)
    register_update_routes(app)
    register_ai_service_routes(app)
    register_ui(app)
    return app


def __getattr__(name: str):
    """Create the legacy default ASGI app only when explicitly requested.

    ``import app.bootstrap`` / ``from app.bootstrap import create_app`` no
    longer constructs the full service graph or starts the client stats thread
    as an import side effect; ``uvicorn app.bootstrap:app`` still works.
    """

    if name == "app":
        return create_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
