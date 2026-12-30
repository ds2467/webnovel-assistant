"""HTTP routes for the central account service (phase 1)."""

from __future__ import annotations

import hmac
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from app.api_common import success
from app.central_proxy import (
    client_ip as _resolve_client_ip,
    has_forwarding_headers,
    is_https as _resolve_is_https,
    is_loopback_ip,
)
from app.contracts.central_models import (
    AiGenerateRequest,
    ModelChannelCreateRequest,
    ModelChannelUpdateRequest,
    ModelGrantApproveRequest,
    ModelGrantRejectRequest,
    ModelGrantUpdateRequest,
    ModelRequestCreateRequest,
)
from app.contracts.auth import (
    AdminResetPasswordRequest,
    AdminTicketExchangeRequest,
    AdminTicketView,
    AdminUserCreateRequest,
    AdminUserUpdateRequest,
    CentralHealthView,
    CentralLoginRequest,
    CentralRegisterRequest,
    CentralSetupRequest,
    ChangePasswordRequest,
    ClientStatsReport,
    InvitationCreateRequest,
    RegistrationSettingsUpdateRequest,
)
from app.models import AuthenticationError, WorkbenchError
from app.streaming import current_delta_sink, sse_generation
from app.use_cases.central_auth import ADMIN_TICKET_TTL_SECONDS
from app.versioning import APP_VERSION, QUOTA_TIMEZONE, get_min_client_version

SESSION_COOKIE = "shimo_session"
SESSION_MAX_AGE_SECONDS = 7 * 24 * 3600
PASSWORD_CHANGE_ALLOWED_PATHS = frozenset({
    "/api/central/auth/logout",
    "/api/central/auth/me",
    "/api/central/auth/password",
})


def _client_ip(request: Request) -> str:
    return _resolve_client_ip(request)


def _is_https(request: Request) -> bool:
    return _resolve_is_https(request)


def _user_agent(request: Request) -> str:
    return request.headers.get("User-Agent", "")


def _supplied_token(request: Request) -> str:
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        return authorization.removeprefix("Bearer ")
    return request.cookies.get(SESSION_COOKIE, "")


def _authenticate(request: Request, write: bool = False):
    service = request.app.state.central_auth_service
    token = _supplied_token(request)
    user, session = service.authenticate(token)
    if write:
        supplied = request.headers.get("X-CSRF-Token", "")
        if not supplied or not hmac.compare_digest(supplied, session["csrf_token"]):
            raise AuthenticationError("CSRF validation failed")
    if (
        user.must_change_password
        and request.url.path not in PASSWORD_CHANGE_ALLOWED_PATHS
    ):
        raise WorkbenchError(
            "PASSWORD_CHANGE_REQUIRED", "请先修改临时密码", 403
        )
    request.state.central_user = user
    request.state.central_session = session
    return user, session


def _require_admin(request: Request, write: bool = False):
    user, session = _authenticate(request, write=write)
    request.app.state.central_auth_service.verify_admin(user)
    return user, session


def _session_response(
    request: Request, data, status_code: int = 200
) -> JSONResponse:
    response = success(data, status_code)
    secure = _is_https(request)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=data.token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )
    if secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


def register_central_routes(app: FastAPI) -> None:
    @app.get("/api/central/health")
    def central_health(request: Request):
        service = request.app.state.central_auth_service
        return success(CentralHealthView(
            status="ok",
            initialized=service.has_admin(),
            service_version=APP_VERSION,
            min_client_version=get_min_client_version(),
            quota_timezone=QUOTA_TIMEZONE,
            server_time=datetime.now(timezone.utc),
        ))

    @app.get("/api/central/auth/config")
    def auth_config(request: Request):
        return success(request.app.state.central_auth_service.config())

    @app.post("/api/central/auth/setup", status_code=201)
    def auth_setup(payload: CentralSetupRequest, request: Request):
        service = request.app.state.central_auth_service
        if not service.setup_allowed:
            raise WorkbenchError(
                "AUTH_SETUP_FORBIDDEN",
                "独立版不支持创建管理员账号，请直接注册普通用户",
                403,
            )
        ip = _client_ip(request)
        service.check_setup_rate_limit(ip)
        setup_token = getattr(request.app.state, "setup_token", "")
        if setup_token:
            supplied = request.headers.get("X-Setup-Token", "")
            if not supplied or not hmac.compare_digest(supplied, setup_token):
                service.record_setup_failure(ip)
                raise WorkbenchError("AUTH_SETUP_FORBIDDEN", "初始管理员创建令牌无效", 403)
        elif not is_loopback_ip(ip) or (
            not bool(getattr(request.app.state, "proxy_headers", False))
            and has_forwarding_headers(request)
        ):
            service.record_setup_failure(ip)
            raise WorkbenchError(
                "AUTH_SETUP_FORBIDDEN",
                "初始管理员仅允许从本机回环地址创建，或配置 SHIMO_SETUP_TOKEN 后携带令牌创建",
                403,
            )
        session = service.setup(payload, ip=ip, user_agent=_user_agent(request))
        return _session_response(request, session, 201)

    @app.post("/api/central/auth/login")
    def auth_login(payload: CentralLoginRequest, request: Request):
        session = request.app.state.central_auth_service.login(
            payload, ip=_client_ip(request), user_agent=_user_agent(request)
        )
        return _session_response(request, session)

    @app.post("/api/central/auth/register", status_code=201)
    def auth_register(payload: CentralRegisterRequest, request: Request):
        session = request.app.state.central_auth_service.register(
            payload, ip=_client_ip(request), user_agent=_user_agent(request)
        )
        return _session_response(request, session, 201)

    @app.post("/api/central/auth/admin-ticket")
    def create_admin_ticket(request: Request):
        """Issue a one-time ticket so an admin client can open /admin directly."""

        _require_admin(request, write=True)
        ticket = request.app.state.central_auth_service.create_admin_ticket(
            _supplied_token(request)
        )
        return success(AdminTicketView(ticket=ticket, expires_in=ADMIN_TICKET_TTL_SECONDS))

    @app.post("/api/central/auth/admin-ticket/exchange")
    def exchange_admin_ticket(payload: AdminTicketExchangeRequest, request: Request):
        session = request.app.state.central_auth_service.exchange_admin_ticket(
            payload.ticket, ip=_client_ip(request), user_agent=_user_agent(request)
        )
        return _session_response(request, session)

    @app.post("/api/central/auth/logout")
    def auth_logout(request: Request):
        _, session = _authenticate(request, write=True)
        request.app.state.central_auth_service.logout(session["token_hash"])
        response = success({"loggedOut": True})
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    @app.get("/api/central/auth/me")
    def auth_me(request: Request):
        user, _ = _authenticate(request)
        return success(user)

    @app.post("/api/central/auth/password")
    def auth_change_password(payload: ChangePasswordRequest, request: Request):
        _, session = _authenticate(request, write=True)
        user = request.app.state.central_auth_service.change_password(session, payload)
        return success(user)

    @app.post("/api/central/client/stats")
    def report_client_stats(payload: ClientStatsReport, request: Request):
        user, _ = _authenticate(request, write=True)
        stats = request.app.state.central_auth_service.report_client_stats(
            user.id, payload
        )
        return success(stats)

    # --- user: AI service -------------------------------------------------

    @app.get("/api/central/models/mine")
    def models_mine(request: Request):
        user, _ = _authenticate(request)
        return success(request.app.state.central_model_service.list_mine(user.id))

    @app.post("/api/central/models/requests")
    def models_request(payload: ModelRequestCreateRequest, request: Request):
        user, _ = _authenticate(request, write=True)
        return success(
            request.app.state.central_model_service.request_model(
                user.id, payload.channel_id
            )
        )

    @app.post("/api/central/ai/generate")
    def ai_generate(payload: AiGenerateRequest, request: Request):
        user, _ = _authenticate(request, write=True)
        return success(
            request.app.state.central_model_service.generate(
                user.id,
                payload,
                idempotency_key=request.headers.get("Idempotency-Key", ""),
            )
        )

    @app.post("/api/central/ai/generate/stream")
    def ai_generate_stream(payload: AiGenerateRequest, request: Request):
        """SSE passthrough of the metered gateway: delta frames, then the result.

        Auth, quota and the final usage booking are identical to the blocking
        endpoint; the stream only changes how the answer travels back.  When
        the client disconnects the worker cancels at the next upstream delta
        and the consumed tokens are still billed to the user's quota.
        """

        user, _ = _authenticate(request, write=True)
        service = request.app.state.central_model_service
        key = request.headers.get("Idempotency-Key", "")

        def run():
            sink = current_delta_sink()
            if sink is None:  # pragma: no cover - the SSE worker always binds one
                raise WorkbenchError("INTERNAL_ERROR", "流式通道未初始化", 500)
            return service.generate(user.id, payload, idempotency_key=key, sink=sink)

        return sse_generation(run)

    # --- admin: model channels, grants & usage ---------------------------

    @app.get("/api/central/admin/models")
    def admin_list_models(request: Request):
        _require_admin(request)
        return success(request.app.state.central_model_service.list_channels())

    @app.post("/api/central/admin/models", status_code=201)
    def admin_create_model(payload: ModelChannelCreateRequest, request: Request):
        actor, _ = _require_admin(request, write=True)
        channel = request.app.state.central_model_service.create_channel(
            payload, actor.id
        )
        return success(channel, 201)

    @app.patch("/api/central/admin/models/{channel_id}")
    def admin_update_model(
        channel_id: str, payload: ModelChannelUpdateRequest, request: Request
    ):
        actor, _ = _require_admin(request, write=True)
        channel = request.app.state.central_model_service.update_channel(
            channel_id, payload, actor.id
        )
        return success(channel)

    @app.delete("/api/central/admin/models/{channel_id}")
    def admin_disable_model(channel_id: str, request: Request):
        actor, _ = _require_admin(request, write=True)
        channel = request.app.state.central_model_service.disable_channel(
            channel_id, actor.id
        )
        return success(channel)

    @app.post("/api/central/admin/models/{channel_id}/test")
    def admin_test_model(channel_id: str, request: Request):
        _require_admin(request, write=True)
        result = request.app.state.central_model_service.test_channel(channel_id)
        return success(result)

    @app.get("/api/central/admin/model-requests")
    def admin_list_model_grants(request: Request):
        _require_admin(request)
        status = request.query_params.get("status") or None
        user_id = request.query_params.get("userId") or None
        return success(
            request.app.state.central_model_service.list_grants(
                status=status, user_id=user_id
            )
        )

    @app.post("/api/central/admin/model-requests/{user_id}/{channel_id}/approve")
    def admin_approve_model_grant(
        user_id: str,
        channel_id: str,
        payload: ModelGrantApproveRequest,
        request: Request,
    ):
        actor, _ = _require_admin(request, write=True)
        grant = request.app.state.central_model_service.approve_grant(
            user_id, channel_id, payload, actor.id
        )
        return success(grant)

    @app.post("/api/central/admin/model-requests/{user_id}/{channel_id}/reject")
    def admin_reject_model_grant(
        user_id: str,
        channel_id: str,
        payload: ModelGrantRejectRequest,
        request: Request,
    ):
        actor, _ = _require_admin(request, write=True)
        grant = request.app.state.central_model_service.reject_grant(
            user_id, channel_id, actor.id, payload.reason
        )
        return success(grant)

    @app.put("/api/central/admin/users/{user_id}/model-grants/{channel_id}")
    def admin_update_model_grant(
        user_id: str,
        channel_id: str,
        payload: ModelGrantUpdateRequest,
        request: Request,
    ):
        actor, _ = _require_admin(request, write=True)
        grant = request.app.state.central_model_service.update_grant(
            user_id, channel_id, payload, actor.id
        )
        return success(grant)

    @app.get("/api/central/admin/stats/usage")
    def admin_usage_report(request: Request):
        _require_admin(request)
        params = request.query_params
        try:
            limit = int(params.get("limit", "200"))
        except ValueError:
            limit = 200
        report = request.app.state.central_model_service.usage_report(
            user_id=params.get("userId") or None,
            channel_id=params.get("channelId") or None,
            start=params.get("start") or None,
            end=params.get("end") or None,
            limit=limit,
        )
        return success(report)

    @app.get("/api/central/admin/stats/usage/export")
    def admin_usage_export(request: Request):
        _require_admin(request)
        params = request.query_params
        content = request.app.state.central_model_service.usage_csv(
            user_id=params.get("userId") or None,
            channel_id=params.get("channelId") or None,
            start=params.get("start") or None,
            end=params.get("end") or None,
        )
        return Response(
            content=content.encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="model-usage.csv"'},
        )

    # --- admin: accounts -------------------------------------------------

    @app.get("/api/central/admin/users")
    def admin_list_users(request: Request):
        _require_admin(request)
        return success(request.app.state.central_auth_service.list_admin_users())

    @app.post("/api/central/admin/users", status_code=201)
    def admin_create_user(payload: AdminUserCreateRequest, request: Request):
        actor, _ = _require_admin(request, write=True)
        user = request.app.state.central_auth_service.create_user(
            payload, actor_id=actor.id, ip=_client_ip(request)
        )
        return success(user, 201)

    @app.patch("/api/central/admin/users/{user_id}")
    def admin_update_user(user_id: str, payload: AdminUserUpdateRequest, request: Request):
        actor, _ = _require_admin(request, write=True)
        user = request.app.state.central_auth_service.update_user(
            user_id, payload, actor_id=actor.id
        )
        return success(user)

    @app.post("/api/central/admin/users/{user_id}/reset-password")
    def admin_reset_password(
        user_id: str, payload: AdminResetPasswordRequest, request: Request
    ):
        actor, _ = _require_admin(request, write=True)
        result = request.app.state.central_auth_service.reset_password(
            user_id, payload.new_password, actor_id=actor.id
        )
        return success(result)

    # --- admin: invitations & registration settings ----------------------

    @app.get("/api/central/admin/invitations")
    def admin_list_invitations(request: Request):
        _require_admin(request)
        return success(request.app.state.central_auth_service.list_invitations())

    @app.post("/api/central/admin/invitations", status_code=201)
    def admin_create_invitation(payload: InvitationCreateRequest, request: Request):
        actor, _ = _require_admin(request, write=True)
        invitation = request.app.state.central_auth_service.create_invitation(
            actor.id, payload
        )
        return success(invitation, 201)

    @app.post("/api/central/admin/invitations/{invitation_id}/revoke")
    def admin_revoke_invitation(invitation_id: str, request: Request):
        actor, _ = _require_admin(request, write=True)
        request.app.state.central_auth_service.revoke_invitation(
            invitation_id, actor_id=actor.id
        )
        return success({"id": invitation_id, "status": "revoked"})

    @app.get("/api/central/admin/settings/registration")
    def admin_get_registration(request: Request):
        _require_admin(request)
        return success(request.app.state.central_auth_service.get_registration_settings())

    @app.put("/api/central/admin/settings/registration")
    def admin_set_registration(
        payload: RegistrationSettingsUpdateRequest, request: Request
    ):
        actor, _ = _require_admin(request, write=True)
        result = request.app.state.central_auth_service.set_registration_settings(
            payload, actor.id
        )
        return success(result)

    # --- admin: client stats overview & audit ----------------------------

    @app.get("/api/central/admin/stats/overview")
    def admin_stats_overview(request: Request):
        _require_admin(request)
        return success(request.app.state.central_auth_service.stats_overview())

    @app.get("/api/central/admin/audit")
    def admin_list_audit(request: Request):
        _require_admin(request)
        params = request.query_params
        try:
            limit = int(params.get("limit", "100"))
        except ValueError:
            limit = 100
        try:
            offset = int(params.get("offset", "0"))
        except ValueError:
            offset = 0
        return success(request.app.state.central_auth_service.list_admin_audit(
            limit=limit, offset=offset, action=params.get("action", "")
        ))

    @app.get("/api/central/admin/login-audit")
    def admin_list_login_audit(request: Request):
        _require_admin(request)
        params = request.query_params
        try:
            limit = int(params.get("limit", "50"))
        except ValueError:
            limit = 50
        try:
            offset = int(params.get("offset", "0"))
        except ValueError:
            offset = 0
        return success(request.app.state.central_auth_service.list_login_audit(
            username=params.get("username", ""),
            ok=params.get("ok"),
            start=params.get("start"),
            end=params.get("end"),
            limit=limit,
            offset=offset,
        ))


__all__ = ["register_central_routes", "SESSION_COOKIE"]