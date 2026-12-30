"""B4: deterministic chapter checkup (style quant rules -> pass / warn / fail)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.contracts.base import ContractModel

CheckupStatus = Literal["pass", "warn", "fail"]
CheckupVerdict = Literal["pass", "warn", "fail"]


class CheckupRequest(ContractModel):
    chapter_id: str = Field(pattern=r"^c-[0-9]+$")


class CheckupItem(ContractModel):
    """One deterministic quant rule result; ``veto`` marks the rules the
    methodology treats as having veto power (shown as 否决项 in the UI)."""

    code: str
    name: str
    status: CheckupStatus
    value: str
    target: str
    advice: str = ""
    veto: bool = False


class CheckupCounts(ContractModel):
    pass_count: int = Field(default=0, ge=0)
    warn_count: int = Field(default=0, ge=0)
    fail_count: int = Field(default=0, ge=0)


class CheckupReport(ContractModel):
    """One-click checkup report for a saved chapter; advisory, never blocking."""

    chapter_id: str
    chapter_title: str
    word_count: int = Field(default=0, ge=0)
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    generated_at: datetime
    verdict: CheckupVerdict
    counts: CheckupCounts
    items: list[CheckupItem] = Field(default_factory=list)
    applied_targets: list[str] = Field(default_factory=list)
    note: str = ""


__all__ = [
    "CheckupStatus",
    "CheckupVerdict",
    "CheckupRequest",
    "CheckupItem",
    "CheckupCounts",
    "CheckupReport",
]
