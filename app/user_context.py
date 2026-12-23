"""Request-scoped current account for local multi-account client mode."""

from __future__ import annotations

from contextvars import ContextVar

_current_user_id: ContextVar[str | None] = ContextVar("shimo_current_user_id", default=None)


def get_current_user_id() -> str | None:
    """Return the account id bound to the current request, or None in personal mode."""

    return _current_user_id.get()


def set_current_user_id(user_id: str | None):
    """Bind an account id for the current request context; returns a reset token."""

    return _current_user_id.set(user_id)


def reset_current_user_id(token) -> None:
    _current_user_id.reset(token)