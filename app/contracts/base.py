"""Core error types, base contract model and shared enums."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

"""Strict API and domain contracts shared by S0 services."""

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


CURRENT_SCHEMA_VERSION = 2

# Recovery-data failure codes. All are surfaced with HTTP 409 but carry a
# distinct machine code so a client can route them to the quarantine/dispose
# workflow rather than treating them as an ordinary stale-file conflict.
RECOVERY_LOG_INVALID = "RECOVERY_LOG_INVALID"
RECOVERY_CHAIN_BROKEN = "RECOVERY_CHAIN_BROKEN"
RECOVERY_CHECKSUM_MISMATCH = "RECOVERY_CHECKSUM_MISMATCH"
RECOVERY_CHECKPOINT_INVALID = "RECOVERY_CHECKPOINT_INVALID"
RECOVERY_BASE_HASH_MISMATCH = "RECOVERY_BASE_HASH_MISMATCH"
RECOVERY_CONTENT_HASH_MISMATCH = "RECOVERY_CONTENT_HASH_MISMATCH"
RECOVERY_RESULT_HASH_MISMATCH = "RECOVERY_RESULT_HASH_MISMATCH"
RECOVERY_SEQUENCE_MISMATCH = "RECOVERY_SEQUENCE_MISMATCH"
RECOVERY_NO_CANDIDATE = "RECOVERY_NO_CANDIDATE"


class WorkbenchError(Exception):
    """Safe application error exposed without internal stack details."""

    def __init__(self, code: str, message: str, status_code: int):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class AuthenticationError(WorkbenchError):
    def __init__(self, message: str = "Authentication required"):
        super().__init__("SESSION_UNAUTHENTICATED", message, 401)


class AuthorizationError(WorkbenchError):
    def __init__(self, message: str = "Write operation is not authorized"):
        super().__init__("WRITE_NOT_AUTHORIZED", message, 403)


class NotFoundError(WorkbenchError):
    def __init__(self, message: str = "Resource not found"):
        super().__init__("RESOURCE_NOT_FOUND", message, 404)


class ConflictError(WorkbenchError):
    def __init__(self, message: str = "Resource has changed"):
        super().__init__("STALE_FILE", message, 409)


class RecoveryDataError(ConflictError):
    """Recovery artifacts are damaged or cannot be safely replayed.

    It stays a ConflictError subclass so existing ``except ConflictError``
    guards keep working, while exposing a distinct machine-readable code that
    lets clients offer an explicit quarantine/dispose action instead of
    mislabelling every 409 as an ordinary version conflict.
    """

    def __init__(self, code: str, message: str):
        WorkbenchError.__init__(self, code, message, 409)


class BusinessRuleError(WorkbenchError):
    def __init__(self, message: str):
        super().__init__("BUSINESS_RULE_FAILED", message, 422)


class AIBudgetExceededError(WorkbenchError):
    """Today's or this month's configured AI budget has been used up."""

    def __init__(self, message: str):
        super().__init__("AI_BUDGET_EXCEEDED", message, 422)


class ContractModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        alias_generator=to_camel,
    )


class Platform(str, Enum):
    TOMATO = "番茄"
    NONE = "无"


class GrantKind(str, Enum):
    PROJECT = "project"
    BACKUP = "backup"
    EXPORT = "export"
    RESTORE = "restore"


class WriteGrant(ContractModel):
    """Server-issued grant bound to one operation and canonical root."""

    token: str
    kind: GrantKind
    root: Path
    created_at: datetime
    expires_at: datetime | None = None
    one_time: bool = False
    revoked: bool = False
    used: bool = False

    def assert_valid(self) -> None:
        """Reject revoked, expired, or already consumed grants."""

        if self.revoked or (self.one_time and self.used):
            raise AuthorizationError("Write grant is revoked or already consumed")
        if self.expires_at and datetime.now(timezone.utc) >= self.expires_at:
            raise AuthorizationError("Write grant has expired")

    def consume(self) -> None:
        """Consume a one-time grant only after its operation succeeds."""

        self.assert_valid()
        if self.one_time:
            self.used = True


BackupFaultDomain = Literal["same-volume", "same-disk", "independent-disk", "unverified"]

__all__ = [
    "CURRENT_SCHEMA_VERSION",
    "RECOVERY_LOG_INVALID",
    "RECOVERY_CHAIN_BROKEN",
    "RECOVERY_CHECKSUM_MISMATCH",
    "RECOVERY_CHECKPOINT_INVALID",
    "RECOVERY_BASE_HASH_MISMATCH",
    "RECOVERY_CONTENT_HASH_MISMATCH",
    "RECOVERY_RESULT_HASH_MISMATCH",
    "RECOVERY_SEQUENCE_MISMATCH",
    "RECOVERY_NO_CANDIDATE",
    "WorkbenchError",
    "AuthenticationError",
    "AuthorizationError",
    "NotFoundError",
    "ConflictError",
    "RecoveryDataError",
    "BusinessRuleError",
    "AIBudgetExceededError",
    "ContractModel",
    "Platform",
    "GrantKind",
    "WriteGrant",
    "BackupFaultDomain",
]
