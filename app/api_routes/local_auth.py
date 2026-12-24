"""Local client login/register proxy routes (client mode only)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api_common import (
    require_bootstrap_write,
    require_startup_token,
    require_write,
    success,
)
from app.contracts.auth import (
    CentralLoginRequest,
    CentralRegisterRequest,
    CentralSetupRequest,
    ChangePasswordRequest,
    LocalAuthStatus,
)
from app.models import BusinessRuleError, WorkbenchError
from app.use_cases.client_auth import LOCAL_SESSION_COOKIE
from app.use_cases.client_migration import ensure_legacy_migration
from app.versioning import APP_VERSION

LOCAL_SESSION_MAX_AGE_SECONDS = 7 * 24 * 3600


def _service(request: Request):
    service = getattr(request.app.state, "client_session_service", None)
    if service is None:
        raise BusinessRuleError("当前为个人单机模式，无需登录")
    return service


def _cookie_token(request: Request) -> str:
    return request.cookies.get(LOCAL_SESSION_COOKIE, "")


def _set_session_cookie(response: JSONResponse, request: Request, token: str) -> None:
    response.set_cookie(
        key=LOCAL_SESSION_COOKIE,
        value=token,
        max_age=LOCAL_SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )


def _migrate_if_needed(request: Request, user: dict) -> None:
    base_dir = getattr(request.app.state, "client_base_dir", None)
    if base_dir is None:
        return
    ensure_legacy_migration(base_dir, user, request.app.state.project_service)


def _report_stats(request: Request, record: dict | None) -> None:
    service = getattr(request.app.state, "client_stats_service", None)
    if service is None or not isinstance(record, dict):
        return
    try:
        service.report_now(record)
    except Exception:  # noqa: BLE001 - stats never block login/logout
        pass


def _notify_stats(request: Request, record: dict | None) -> None:
    """Queue a best-effort report so sign-out stays fast even if central is down."""

    service = getattr(request.app.state, "client_stats_service", None)
    if service is None or not isinstance(record, dict):
        return
    try:
        service.notify(record, "logout")
    except Exception:  # noqa: BLE001 - stats never block login/logout
        pass


def _central_status(service) -> tuple[bool, bool, str, bool, str, str, bool]:
    """Return (available, initialized, mode, supported, min_version, upgrade_msg, setup_allowed)."""

    # Probe config and health/compatibility in parallel: one timeout instead of two.
    with ThreadPoolExecutor(max_workers=2) as pool:
        config_future = pool.submit(service.central_config)
        compat_future = pool.submit(service.compatibility)
        try:
            config = config_future.result()
        except WorkbenchError:
            return False, True, "invite", True, "", "", False
        supported, min_version, message = compat_future.result()
    return (
        True,
        bool(config.get("initialized", True)),
        str(config.get("registrationMode", "invite")),
        supported,
        min_version,
        message,
        bool(config.get("setupAllowed", False)),
    )


def register_local_auth_routes(app: FastAPI) -> None:
    @app.get("/api/auth/status")
    def auth_status(request: Request):
        if getattr(request.app.state, "app_mode", "personal") != "client":
            return success(LocalAuthStatus(
                app_mode="personal",
                authenticated=True,
                user=None,
                initialized=True,
                registration_mode="invite",
                setup_allowed=True,
                central_url="",
                central_available=True,
                client_version=APP_VERSION,
                min_client_version="",
                client_supported=True,
                upgrade_message="",
            ))
        service = _service(request)
        user = getattr(request.state, "client_user", None)
        if user and user.get("role") == "admin":
            _migrate_if_needed(request, user)
        available, initialized, mode, supported, min_version, message, setup_allowed = _central_status(service)
        return success(LocalAuthStatus(
            app_mode="client",
            authenticated=bool(user),
            user=user,
            initialized=initialized,
            registration_mode=mode,
            setup_allowed=setup_allowed,
            central_url=service.central_url,
            central_available=available,
            client_version=APP_VERSION,
            min_client_version=min_version,
            client_supported=supported,
            upgrade_message=message,
        ))

    @app.get("/api/auth/me")
    def auth_me(request: Request):
        require_startup_token(request)
        if getattr(request.app.state, "app_mode", "personal") != "client":
            return success(None)
        user = getattr(request.state, "client_user", None)
        return success(user)

    @app.post("/api/auth/setup", status_code=201)
    def auth_setup(payload: CentralSetupRequest, request: Request):
        require_bootstrap_write(request)
        service = _service(request)
        token, record = service.setup(
            payload.username, payload.display_name, payload.password
        )
        _migrate_if_needed(request, record["user"])
        _report_stats(request, record)
        response = success(record["user"], 201)
        _set_session_cookie(response, request, token)
        return response

    @app.post("/api/auth/login")
    def auth_login(payload: CentralLoginRequest, request: Request):
        require_bootstrap_write(request)
        service = _service(request)
        token, record = service.login(payload.username, payload.password)
        _migrate_if_needed(request, record["user"])
        _report_stats(request, record)
        response = success(record["user"])
        _set_session_cookie(response, request, token)
        return response

    @app.post("/api/auth/register", status_code=201)
    def auth_register(payload: CentralRegisterRequest, request: Request):
        require_bootstrap_write(request)
        service = _service(request)
        token, record = service.register(
            payload.username,
            payload.display_name,
            payload.password,
            payload.invite_code,
        )
        _report_stats(request, record)
        response = success(record["user"], 201)
        _set_session_cookie(response, request, token)
        return response

    @app.post("/api/auth/logout")
    def auth_logout(request: Request):
        require_bootstrap_write(request)
        service = _service(request)
        token = _cookie_token(request)
        record = service.record_for_token(token)
        _notify_stats(request, record)
        service.logout(token)
        response = success({"loggedOut": True})
        response.delete_cookie(LOCAL_SESSION_COOKIE, path="/")
        return response

    @app.post("/api/auth/admin-ticket")
    def auth_admin_ticket(request: Request):
        """Obtain a one-time ticket to open the central admin UI without re-login."""

        require_write(request)
        return success(_service(request).admin_ticket())

    @app.post("/api/auth/password")
    def auth_change_password(payload: ChangePasswordRequest, request: Request):
        require_write(request)
        service = _service(request)
        user = service.change_password(
            _cookie_token(request), payload.old_password, payload.new_password
        )
        return success(user)


__all__ = ["register_local_auth_routes"]