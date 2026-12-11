"""Application composition root."""

import secrets

from fastapi import FastAPI

from app.api import register_error_handlers, register_routes
from app.use_cases.chapters import ChapterService
from app.use_cases.outlines import OutlineService
from app.use_cases.projects import ProjectService
from app.use_cases.settings import SettingService
from app.use_cases.transfers import TransferService
from app.use_cases.versions import VersionService
from app.use_cases.workspace import WorkspaceService
from app.ui import register_ui


def create_app(
    startup_token: str | None = None,
    csrf_token: str | None = None,
) -> FastAPI:
    """Build one local-only application with process-scoped services."""

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.startup_token = startup_token or secrets.token_urlsafe(32)
    app.state.csrf_token = csrf_token or secrets.token_urlsafe(32)
    app.state.project_service = ProjectService()
    app.state.chapter_service = ChapterService()
    app.state.setting_service = SettingService()
    app.state.outline_service = OutlineService()
    app.state.version_service = VersionService(app.state.chapter_service)
    app.state.transfer_service = TransferService(app.state.project_service)
    app.state.workspace_service = WorkspaceService(
        app.state.project_service, app.state.chapter_service
    )
    register_error_handlers(app)
    register_routes(app)
    register_ui(app)
    return app


app = create_app()
