"""Serve the built workbench shell without exposing project data."""

import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException


def _resolve_ui_root() -> Path:
    """Locate bundled static assets both from source and from a frozen build."""

    bundle_dir = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle_dir:
        return Path(bundle_dir) / "app" / "static"
    return Path(__file__).resolve().parent / "static"


UI_ROOT = _resolve_ui_root()


def register_ui(app: FastAPI) -> None:
    """Register public static assets and the token-free application shell."""

    assets = UI_ROOT / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="workbench-assets")

    @app.get("/", include_in_schema=False)
    @app.get("/workbench.html", include_in_schema=False)
    def workbench_page():
        page = UI_ROOT / "workbench.html"
        if not page.is_file():
            raise HTTPException(status_code=404, detail="Workbench UI is not built")
        return FileResponse(page)


def register_admin_ui(app: FastAPI) -> None:
    """Serve the central admin shell and shared static assets."""

    assets = UI_ROOT / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="central-assets")

    @app.get("/admin", include_in_schema=False)
    @app.get("/admin/", include_in_schema=False)
    @app.get("/admin.html", include_in_schema=False)
    def admin_page():
        page = UI_ROOT / "admin.html"
        if not page.is_file():
            raise HTTPException(status_code=404, detail="Admin UI is not built")
        return FileResponse(page)