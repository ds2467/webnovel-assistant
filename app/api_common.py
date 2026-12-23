"""Shared authentication, response and serialization helpers for HTTP routes."""

from __future__ import annotations

import hmac
from uuid import UUID

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from starlette import status

from app.models import AuthenticationError, ChapterRecord, WorkbenchError


class EmptyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", alias_generator=to_camel)


def success(data, status_code: int = 200) -> JSONResponse:
    """Wrap non-streaming responses in the shared API envelope."""

    return JSONResponse(
        status_code=status_code,
        content={"code": 0, "message": "success", "data": _serialize(data)},
    )


def _serialize(data):
    if hasattr(data, "model_dump"):
        return data.model_dump(mode="json", by_alias=True)
    if isinstance(data, list):
        return [_serialize(item) for item in data]
    if isinstance(data, dict):
        return {key: _serialize(value) for key, value in data.items()}
    return data


def _require_loopback_origin(request: Request) -> None:
    from urllib.parse import urlsplit

    host = request.headers.get("host", "")
    hostname = urlsplit(f"//{host}").hostname
    if hostname != "127.0.0.1":
        raise AuthenticationError("Only the loopback Host is accepted")
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).hostname != "127.0.0.1":
        raise AuthenticationError("Origin is not allowed")


def require_bootstrap_token(request: Request) -> None:
    """Require the loopback host and process startup token, without a login."""

    _require_loopback_origin(request)
    expected = request.app.state.startup_token
    authorization = request.headers.get("Authorization", "")
    supplied = authorization.removeprefix("Bearer ")
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise AuthenticationError()


def require_bootstrap_write(request: Request) -> None:
    """Require startup and CSRF credentials before a local login is established."""

    require_bootstrap_token(request)
    expected = request.app.state.csrf_token
    supplied = request.headers.get("X-CSRF-Token", "")
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise AuthenticationError("CSRF validation failed")


def require_client_user(request: Request) -> dict | None:
    """Return the authenticated local account in client mode, else None."""

    if getattr(request.app.state, "app_mode", "personal") != "client":
        return None
    user = getattr(request.state, "client_user", None)
    if not user:
        raise AuthenticationError("请先登录")
    return user


def require_startup_token(request: Request) -> None:
    """Require an unauthenticated bearer token, loopback Host/Origin and client login."""

    require_bootstrap_token(request)
    require_client_user(request)


def require_write(request: Request) -> None:
    """Require startup and CSRF credentials for every write operation."""

    require_startup_token(request)
    expected = request.app.state.csrf_token
    supplied = request.headers.get("X-CSRF-Token", "")
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise AuthenticationError("CSRF validation failed")


def parse_project_id(value: str) -> UUID:
    """Parse a path project ID without leaking parser details."""

    try:
        return UUID(value)
    except ValueError as exc:
        raise WorkbenchError("VALIDATION_FAILED", "Invalid project ID", 400) from exc


def project_context(request: Request, project_id: str, write: bool = False):
    """Bind project credentials and enforce the server-side read-only gate."""

    token = request.headers.get("X-Page-Token", "")
    return request.app.state.project_service.context_for(
        parse_project_id(project_id), token, write=write
    )


def required_header(request: Request, name: str) -> str:
    """Require a non-empty protocol header without logging its value."""

    value = request.headers.get(name, "")
    if not value:
        raise WorkbenchError("VALIDATION_FAILED", f"Missing required header: {name}", 400)
    return value


def _chapter_view(record: ChapterRecord) -> dict:
    return {
        "id": record.metadata.id,
        "title": record.metadata.title,
        "volume": record.metadata.volume,
        "body": record.body,
        "relativePath": record.relative_path,
        "fileHash": record.file_hash,
        "metadata": record.metadata.model_dump(mode="json", by_alias=True),
    }


__all__ = [
    "EmptyRequest",
    "success",
    "require_bootstrap_token",
    "require_bootstrap_write",
    "require_client_user",
    "require_startup_token",
    "require_write",
    "parse_project_id",
    "project_context",
    "required_header",
    "_chapter_view",
]
