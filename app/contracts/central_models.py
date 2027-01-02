"""Contracts for central model channels, grants, usage and the AI gateway."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.contracts.base import ContractModel

ModelProvider = Literal["deepseek", "compatible"]
ModelGrantStatus = Literal["pending", "active", "rejected", "disabled"]


# --- model channels ------------------------------------------------------


class ModelChannelView(ContractModel):
    id: str
    name: str
    provider: ModelProvider
    base_url: str
    model: str
    key_configured: bool = True
    key_hint: str = ""
    active: bool = True
    price_in: float | None = None
    price_out: float | None = None
    disable_thinking: bool = False
    description: str = ""
    updated_by: str = ""
    updated_at: datetime


class ModelChannelCreateRequest(ContractModel):
    name: str = Field(min_length=1, max_length=60)
    provider: ModelProvider = "deepseek"
    base_url: str = Field(min_length=1, max_length=300)
    model: str = Field(min_length=1, max_length=120)
    api_key: str = Field(min_length=1, max_length=500)
    active: bool = True
    price_in: float | None = Field(default=None, ge=0)
    price_out: float | None = Field(default=None, ge=0)
    disable_thinking: bool = False
    description: str = Field(default="", max_length=240)


class ModelChannelUpdateRequest(ContractModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    provider: ModelProvider | None = None
    base_url: str | None = Field(default=None, min_length=1, max_length=300)
    model: str | None = Field(default=None, min_length=1, max_length=120)
    # Write-only: omitted or empty keeps the stored key.
    api_key: str | None = Field(default=None, max_length=500)
    active: bool | None = None
    price_in: float | None = Field(default=None, ge=0)
    price_out: float | None = Field(default=None, ge=0)
    disable_thinking: bool | None = None
    description: str | None = Field(default=None, max_length=240)


class ModelChannelTestResult(ContractModel):
    ok: bool
    latency_ms: int = 0
    model: str = ""
    code: str = ""
    message: str = ""


# --- user-facing service view -------------------------------------------


class UserModelChannelView(ContractModel):
    channel_id: str
    channel_name: str
    provider: ModelProvider
    model: str
    description: str = ""
    # 渠道单价（元 / 百万 token）；为空表示使用默认估算单价（输入 1 / 输出 2）。
    price_in: float | None = None
    price_out: float | None = None
    channel_active: bool = True
    status: ModelGrantStatus | None = None
    monthly_quota: float | None = None
    balance: float | None = None
    month_calls: int = 0
    month_prompt_tokens: int = 0
    month_completion_tokens: int = 0
    month_tokens: int = 0
    month_cost: float = 0.0
    remaining_quota: float | None = None
    updated_at: datetime | None = None


class ModelMineView(ContractModel):
    channels: list[UserModelChannelView] = Field(default_factory=list)
    total_month_calls: int = 0
    total_month_tokens: int = 0
    total_month_cost: float = 0.0
    active_count: int = 0
    pending_count: int = 0
    quota_timezone: str = "Asia/Shanghai"
    quota_month_start: datetime | None = None
    quota_reset_at: datetime | None = None


class ModelRequestCreateRequest(ContractModel):
    channel_id: str = Field(min_length=1, max_length=64)


# --- admin grant management ---------------------------------------------


class AdminModelGrantView(ContractModel):
    user_id: str
    username: str
    display_name: str
    channel_id: str
    channel_name: str
    channel_model: str = ""
    status: ModelGrantStatus
    monthly_quota: float | None = None
    balance: float | None = None
    approved_by: str | None = None
    approved_by_username: str = ""
    note: str = ""
    updated_at: datetime
    month_calls: int = 0
    month_tokens: int = 0
    month_cost: float = 0.0


class ModelGrantApproveRequest(ContractModel):
    monthly_quota: float | None = Field(default=None, ge=0)
    balance: float | None = Field(default=None, ge=0)


class ModelGrantRejectRequest(ContractModel):
    reason: str = Field(default="", max_length=200)


class ModelGrantUpdateRequest(ContractModel):
    status: ModelGrantStatus | None = None
    monthly_quota: float | None = Field(default=None, ge=0)
    balance: float | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=200)


# --- central AI gateway --------------------------------------------------


class AiChatMessage(ContractModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=100_000)


class AiGenerateRequest(ContractModel):
    messages: list[AiChatMessage] = Field(min_length=1, max_length=100)
    temperature: float = Field(default=0.8, ge=0, le=2)
    max_tokens: int = Field(default=2048, ge=1, le=16_000)
    channel_id: str | None = Field(default=None, max_length=64)
    operation: str = Field(default="", max_length=50)


class AiChannelSelectRequest(ContractModel):
    channel_id: str = Field(default="", max_length=64)


class AiChannelSelectView(ContractModel):
    channel_id: str


class AiGenerateResult(ContractModel):
    text: str
    model: str
    channel_id: str
    channel_name: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: int
    attempts: int
    estimated_cost_cny: float
    usage_reported: bool = True
    truncated: bool = False
    finish_reason: str = ""
    monthly_quota: float | None = None
    remaining_quota: float | None = None


# --- usage report --------------------------------------------------------


class AdminUsageSummary(ContractModel):
    calls: int = 0
    failed_calls: int = 0
    success_rate: float = 1.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost: float = 0.0


class AdminUsageBucket(ContractModel):
    key: str
    label: str
    calls: int = 0
    failed_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost: float = 0.0


class AdminUsageRecordView(ContractModel):
    id: int
    user_id: str
    username: str = ""
    display_name: str = ""
    channel_id: str
    channel_name: str = ""
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost: float = 0.0
    ok: bool = True
    error_code: str = ""
    operation: str = ""
    latency_ms: int = 0
    created_at: datetime


class AdminUsageReport(ContractModel):
    summary: AdminUsageSummary = Field(default_factory=AdminUsageSummary)
    by_user: list[AdminUsageBucket] = Field(default_factory=list)
    by_channel: list[AdminUsageBucket] = Field(default_factory=list)
    records: list[AdminUsageRecordView] = Field(default_factory=list)
    start: str | None = None
    end: str | None = None


__all__ = [
    "ModelProvider",
    "ModelGrantStatus",
    "ModelChannelView",
    "ModelChannelCreateRequest",
    "ModelChannelUpdateRequest",
    "ModelChannelTestResult",
    "UserModelChannelView",
    "ModelMineView",
    "ModelRequestCreateRequest",
    "AdminModelGrantView",
    "ModelGrantApproveRequest",
    "ModelGrantRejectRequest",
    "ModelGrantUpdateRequest",
    "AiChatMessage",
    "AiGenerateRequest",
    "AiGenerateResult",
    "AiChannelSelectRequest",
    "AiChannelSelectView",
    "AdminUsageSummary",
    "AdminUsageBucket",
    "AdminUsageRecordView",
    "AdminUsageReport",
]