"""B4: HTTP routes for the central online skill marketplace."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request

from app.api_common import success
from app.api_routes.central import _authenticate, _supplied_token
from app.contracts.marketplace import (
    OnlinePackPublishRequest,
    OnlinePackRatingRequest,
)
from app.models import WorkbenchError

logger = logging.getLogger("writing_workbench")


def _optional_user(request: Request):
    """Return the signed-in user when a valid token is supplied, else None."""

    token = _supplied_token(request)
    if not token:
        return None
    try:
        user, _ = request.app.state.central_auth_service.authenticate(token)
    except WorkbenchError:
        return None
    return user


def register_central_market_routes(app: FastAPI) -> None:
    @app.get("/api/central/market/packs")
    def central_market_list(request: Request):
        params = request.query_params
        user = _optional_user(request)
        result = request.app.state.central_market_service.list_packs(
            query=params.get("query", ""),
            tag=params.get("tag", ""),
            sort=params.get("sort", "hot"),
            user_id=user.id if user else None,
        )
        return success(result)

    @app.get("/api/central/market/packs/{pack_id}")
    def central_market_detail(pack_id: str, request: Request):
        user = _optional_user(request)
        return success(
            request.app.state.central_market_service.get_pack(
                pack_id, user_id=user.id if user else None
            )
        )

    @app.post("/api/central/market/packs", status_code=201)
    def central_market_publish(payload: OnlinePackPublishRequest, request: Request):
        user, _ = _authenticate(request, write=True)
        view = request.app.state.central_market_service.publish(
            user_id=user.id, display_name=user.display_name, package=payload.package,
        )
        logger.info(
            "audit operation=central_market_publish user_id=%s pack_id=%s version=%s",
            user.id, view.id, view.version,
        )
        return success(view, 201)

    @app.post("/api/central/market/packs/{pack_id}/downloads")
    def central_market_download(pack_id: str, request: Request):
        user, _ = _authenticate(request, write=True)
        result = request.app.state.central_market_service.download(
            pack_id, user_id=user.id
        )
        logger.info(
            "audit operation=central_market_download user_id=%s pack_id=%s downloads=%d",
            user.id, pack_id, result.pack.downloads,
        )
        return success(result)

    @app.post("/api/central/market/packs/{pack_id}/ratings")
    def central_market_rate(
        pack_id: str, payload: OnlinePackRatingRequest, request: Request
    ):
        user, _ = _authenticate(request, write=True)
        result = request.app.state.central_market_service.rate(
            pack_id, user_id=user.id, payload=payload
        )
        logger.info(
            "audit operation=central_market_rate user_id=%s pack_id=%s stars=%d",
            user.id, pack_id, payload.stars,
        )
        return success(result)

    @app.delete("/api/central/market/packs/{pack_id}")
    def central_market_unpublish(pack_id: str, request: Request):
        user, _ = _authenticate(request, write=True)
        result = request.app.state.central_market_service.unpublish(
            pack_id, user_id=user.id, is_admin=user.role == "admin"
        )
        logger.info(
            "audit operation=central_market_unpublish user_id=%s pack_id=%s",
            user.id, pack_id,
        )
        return success(result)


__all__ = ["register_central_market_routes"]
