"""Model family compatibility quirks shared by personal and central gateways."""

from __future__ import annotations

KIMI_K3_MODEL_PREFIX = "kimi-k3-"


def is_kimi_k3_model(model: str) -> bool:
    """Return True for Kimi K3 series model ids (case-insensitive, trimmed).

    Kimi K3 only accepts fixed temperatures (e.g. 0.6 / 1.0) and rejects other
    values with InvalidParameter, so callers omit the temperature field instead.
    """

    return str(model or "").strip().lower().startswith(KIMI_K3_MODEL_PREFIX)
