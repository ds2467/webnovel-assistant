"""Contracts for the central account service and local client login proxy."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import Field, field_validator

from app.contracts.base import ContractModel

UserRole = Literal["admin", "user"]
UserStatus = Literal["active", "disabled"]
RegistrationMode = Literal["invite", "open", "closed"]
SignupSource = Literal["admin", "invite", "open"]


class CentralAuthConfig(ContractModel):
    initialized: bool
    registration_mode: RegistrationMode = "invite"
    setup_allowed: bool = True


class CentralHealthView(ContractModel):
    status: str = "ok"
    initialized: bool
    service_version: str = ""
    min_client_version: str = ""
    quota_timezone: str = "Asia/Shanghai"
    server_time: datetime | None = None


class CentralUserView(ContractModel):
    id: str
    username: str
    display_name: str
    role: UserRole
    status: UserStatus
    must_change_password: bool = False
    signup_source: SignupSource = "admin"
    created_at: datetime
    last_login_at: datetime | None = None


class CentralSetupRequest(ContractModel):
    username: str = Field(min_length=3, max_length=32)
    display_name: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=8, max_length=128)


class CentralLoginRequest(ContractModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class CentralRegisterRequest(ContractModel):
    username: str = Field(min_length=3, max_length=32)
    display_name: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=8, max_length=128)
    invite_code: str | None = Field(default=None, max_length=64)


class CentralSessionView(ContractModel):
    token: str
    csrf_token: str
    expires_at: datetime
    user: CentralUserView


class ChangePasswordRequest(ContractModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class AdminUserCreateRequest(ContractModel):
    username: str = Field(min_length=3, max_length=32)
    display_name: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = "user"
    must_change_password: bool = False


class AdminUserUpdateRequest(ContractModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=50)
    role: UserRole | None = None
    status: UserStatus | None = None


class AdminResetPasswordRequest(ContractModel):
    new_password: str | None = Field(default=None, min_length=8, max_length=128)


class AdminResetPasswordResult(ContractModel):
    user_id: str
    temporary_password: str


class InvitationCreateRequest(ContractModel):
    note: str = Field(default="", max_length=100)
    expires_at: datetime | None = None
    max_uses: int = Field(default=1, ge=1, le=100)

    @field_validator("expires_at")
    @classmethod
    def normalize_expiry_timezone(cls, value: datetime | None) -> datetime | None:
        """Interpret timezone-less expiry values as UTC, matching stored timestamps."""

        if value is not None and value.utcoffset() is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class InvitationView(ContractModel):
    id: str
    code: str
    created_by: str
    expires_at: datetime | None = None
    max_uses: int
    used_count: int
    status: Literal["active", "used", "revoked", "expired"]
    note: str = ""
    created_at: datetime


class RegistrationSettingsView(ContractModel):
    registration_mode: RegistrationMode


class RegistrationSettingsUpdateRequest(ContractModel):
    registration_mode: RegistrationMode


class ClientStatsReport(ContractModel):
    work_count: int = Field(default=0, ge=0)
    chapter_count: int = Field(default=0, ge=0)
    total_words: int = Field(default=0, ge=0)
    today_words: int = Field(default=0, ge=0)
    client_version: str = Field(default="", max_length=50)


class ClientStatsView(ContractModel):
    user_id: str
    work_count: int = 0
    chapter_count: int = 0
    total_words: int = 0
    today_words: int = 0
    client_version: str = ""
    reported_at: datetime


class AdminUserView(ContractModel):
    user: CentralUserView
    stats: ClientStatsView | None = None
    active_model_count: int = 0


class AdminOverview(ContractModel):
    account_total: int = 0
    account_active: int = 0
    account_new_today: int = 0
    active_today: int = 0
    active_last_7_days: int = 0
    work_total: int = 0
    chapter_total: int = 0
    word_total: int = 0
    today_word_total: int = 0
    reported_account_count: int = 0
    stale_account_count: int = 0
    last_reported_at: datetime | None = None
    server_time: datetime
    ai_calls_today: int = 0
    ai_calls_month: int = 0
    ai_failed_month: int = 0
    ai_tokens_month: int = 0
    ai_cost_today: float = 0.0
    ai_cost_month: float = 0.0
    ai_cost_7_days: float = 0.0


class AdminAuditView(ContractModel):
    id: int
    actor_id: str
    actor_username: str = ""
    action: str
    target_type: str = ""
    target_id: str = ""
    detail: str = ""
    created_at: datetime


class LoginAuditView(ContractModel):
    id: int
    username: str
    user_id: str | None = None
    ok: bool
    reason: str = ""
    ip: str = ""
    created_at: datetime


class LoginAuditPage(ContractModel):
    items: list[LoginAuditView] = Field(default_factory=list)
    total: int = 0
    limit: int = 50
    offset: int = 0


class AdminTicketExchangeRequest(ContractModel):
    ticket: str = Field(min_length=1, max_length=256)


class AdminTicketView(ContractModel):
    ticket: str
    expires_in: int


class LocalAuthStatus(ContractModel):
    app_mode: Literal["personal", "client"]
    authenticated: bool
    user: CentralUserView | None = None
    initialized: bool = True
    registration_mode: RegistrationMode = "invite"
    setup_allowed: bool = True
    central_url: str = ""
    central_available: bool = True
    client_version: str = ""
    min_client_version: str = ""
    client_supported: bool = True
    upgrade_message: str = ""
    auto_login_available: bool = False


__all__ = [
    "UserRole",
    "UserStatus",
    "RegistrationMode",
    "SignupSource",
    "CentralAuthConfig",
    "CentralHealthView",
    "CentralUserView",
    "CentralSetupRequest",
    "CentralLoginRequest",
    "CentralRegisterRequest",
    "CentralSessionView",
    "ChangePasswordRequest",
    "AdminUserCreateRequest",
    "AdminUserUpdateRequest",
    "AdminResetPasswordRequest",
    "AdminResetPasswordResult",
    "InvitationCreateRequest",
    "InvitationView",
    "RegistrationSettingsView",
    "RegistrationSettingsUpdateRequest",
    "ClientStatsReport",
    "ClientStatsView",
    "AdminUserView",
    "AdminOverview",
    "AdminAuditView",
    "LoginAuditView",
    "LoginAuditPage",
    "AdminTicketExchangeRequest",
    "AdminTicketView",
    "LocalAuthStatus",
]