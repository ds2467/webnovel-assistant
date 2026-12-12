"""Serve the built workbench shell without exposing project data."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException


UI_ROOT = Path(__file__).resolve().parent / "static"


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
