"""P3-27: per-project submission tracking contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.contracts.base import ContractModel

SubmissionStatus = Literal[
    "preparing", "submitted", "reviewing", "signed", "rejected", "withdrawn"
]


class SubmissionRecord(ContractModel):
    id: str = Field(pattern=r"^sub-[0-9a-f]{12}$")
    platform: str = Field(min_length=1, max_length=80)
    channel: str = Field(default="", max_length=120)
    target: str = Field(default="", max_length=120)
    status: SubmissionStatus = "preparing"
    submitted_at: datetime | None = None
    response_at: datetime | None = None
    word_count: int | None = Field(default=None, ge=0, le=100_000_000)
    materials: list[str] = Field(default_factory=list, max_length=30)
    notes: str = Field(default="", max_length=4000)
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def validate_dates(self):
        if self.submitted_at and self.response_at and self.response_at < self.submitted_at:
            raise ValueError("回复时间不能早于投稿时间")
        return self


class SubmissionCreateRequest(ContractModel):
    platform: str = Field(min_length=1, max_length=80)
    channel: str = Field(default="", max_length=120)
    target: str = Field(default="", max_length=120)
    status: SubmissionStatus = "preparing"
    submitted_at: datetime | None = None
    response_at: datetime | None = None
    word_count: int | None = Field(default=None, ge=0, le=100_000_000)
    materials: list[str] = Field(default_factory=list, max_length=30)
    notes: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.submitted_at and self.response_at and self.response_at < self.submitted_at:
            raise ValueError("回复时间不能早于投稿时间")
        return self


class SubmissionUpdateRequest(ContractModel):
    platform: str | None = Field(default=None, min_length=1, max_length=80)
    channel: str | None = Field(default=None, max_length=120)
    target: str | None = Field(default=None, max_length=120)
    status: SubmissionStatus | None = None
    submitted_at: datetime | None = None
    response_at: datetime | None = None
    word_count: int | None = Field(default=None, ge=0, le=100_000_000)
    materials: list[str] | None = Field(default=None, max_length=30)
    notes: str | None = Field(default=None, max_length=4000)


class SubmissionDocument(ContractModel):
    schema_version: int = 1
    items: list[SubmissionRecord] = Field(default_factory=list)
    updated_at: datetime | None = None


__all__ = [
    "SubmissionStatus",
    "SubmissionRecord",
    "SubmissionCreateRequest",
    "SubmissionUpdateRequest",
    "SubmissionDocument",
]