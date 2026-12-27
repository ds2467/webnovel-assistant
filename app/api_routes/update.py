"""In-app update routes for the desktop workbench (personal / client modes)."""

from __future__ import annotations

from fastapi import FastAPI, Query, Request

from app.api_common import require_bootstrap_token, require_bootstrap_write, success
from app.models import WorkbenchError


def _service(request: Request):
    service = getattr(request.app.state, "update_service", None)
    if service is None:
        raise WorkbenchError("UPDATE_NOT_SUPPORTED", "当前模式不支持应用内更新", 400)
    return service


def register_update_routes(app: FastAPI) -> None:
    @app.get("/api/update/check")
    def update_check(request: Request, refresh: bool = Query(False)):
        """Return the cached check result, or contact the release server again."""

        require_bootstrap_token(request)
        return success(_service(request).check(force=refresh))

    @app.post("/api/update/download")
    def update_download(request: Request):
        """Download and verify the latest ShiMo.exe into the local updates cache."""

        require_bootstrap_write(request)
        return success(_service(request).download())

    @app.post("/api/update/apply")
    def update_apply(request: Request):
        """Launch the detached updater that swaps the exe after this window closes."""

        require_bootstrap_write(request)
        return success(_service(request).apply())


__all__ = ["register_update_routes"]