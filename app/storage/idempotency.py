"""Durable idempotency results for billable AI generation.

Process-local caches (``BoundedIdempotencyCache``) disappear on restart: a
client retrying the same ``Idempotency-Key`` after the desktop shell restarts
would pay for the same model call a second time. This store keeps the small
set of recent positive results in ``<app_data>/library/idempotency.json`` — an
app-level file beside prompts/shelf data, never inside a project root, backup
or export — so an exact retry returns the original result without calling the
model again.

The cache is best-effort: an unreadable or oversized entry degrades to a miss
(and a normal, billed regeneration), and a fingerprint mismatch still raises
the same 409 conflict as the in-memory cache.
"""

from __future__ import annotations

import importlib
import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.models import AuthenticationError, ConflictError
from app.storage.atomic import atomic_write_text
from app.storage.local_library import LIBRARY_DIR_NAME, default_app_data_dir
from app.user_context import get_current_user_id

logger = logging.getLogger("writing_workbench")

IDEMPOTENCY_FILE_NAME = "idempotency.json"
IDEMPOTENCY_MAX_ENTRIES = 256
# One entry holds a generation result (candidate text, outline, report...).
# Larger payloads are simply not persisted instead of growing the file forever.
IDEMPOTENCY_MAX_RESULT_CHARS = 512_000


class IdempotencyStore:
    """Bounded durable map of cache key -> (fingerprint, encoded result)."""

    def __init__(
        self,
        app_data_dir: Path | None = None,
        max_entries: int = IDEMPOTENCY_MAX_ENTRIES,
        max_result_chars: int = IDEMPOTENCY_MAX_RESULT_CHARS,
        per_user: bool = False,
    ):
        base = Path(app_data_dir) if app_data_dir is not None else default_app_data_dir()
        self._base_root = base
        self._per_user = per_user
        self._max_entries = max(1, max_entries)
        self._max_result_chars = max(1, max_result_chars)
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        root = self._base_root
        if self._per_user:
            user_id = get_current_user_id()
            if not user_id:
                raise AuthenticationError("请先登录")
            root = root / "users" / user_id
        return root / LIBRARY_DIR_NAME / IDEMPOTENCY_FILE_NAME

    def get(self, cache_key: str, fingerprint: str) -> Any | None:
        """Return the decoded result, ``None`` on miss, 409 on key reuse."""

        with self._lock:
            entry = self._read_entries().get(cache_key)
            if not isinstance(entry, dict) or not isinstance(entry.get("fingerprint"), str):
                return None
            if entry["fingerprint"] != fingerprint:
                raise ConflictError("Idempotency key was already used for another request")
            return self._decode(entry.get("result"))

    def remember(self, cache_key: str, fingerprint: str, result: Any) -> bool:
        """Persist one result; returns False when the value cannot be stored."""

        if result is None:
            return False
        encoded = self._encode(result)
        if encoded is None:
            return False
        with self._lock:
            entries = self._read_entries()
            entries.pop(cache_key, None)
            entries[cache_key] = {
                "fingerprint": fingerprint,
                "storedAt": datetime.now(timezone.utc).isoformat(),
                "result": encoded,
            }
            while len(entries) > self._max_entries:
                oldest = next(iter(entries))
                entries.pop(oldest, None)
            self._write_entries(entries)
            return True

    def clear(self) -> None:
        """Drop every persisted entry (used by tests and explicit resets)."""

        with self._lock:
            self._write_entries({})

    def __len__(self) -> int:
        with self._lock:
            return len(self._read_entries())

    # -- private -----------------------------------------------------------

    def _read_entries(self) -> dict[str, dict]:
        path = self.path
        if not path.is_file():
            return {}
        try:
            raw = json.loads(path.read_text("utf-8"))
            entries = raw.get("entries") if isinstance(raw, dict) else None
            if not isinstance(entries, dict):
                raise ValueError("entries must be an object")
        except (OSError, UnicodeError, ValueError) as exc:
            # A damaged cache is only a lost optimization: treat as empty and
            # let the next remember() rewrite a clean file.
            logger.warning("idempotency store unreadable error=%s", type(exc).__name__)
            return {}
        return {key: value for key, value in entries.items() if isinstance(value, dict)}

    def _write_entries(self, entries: dict[str, dict]) -> None:
        payload = json.dumps(
            {"version": 1, "entries": entries},
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        atomic_write_text(
            self.path, payload, "Idempotency cache could not be written"
        )

    def _encode(self, result: Any) -> dict | None:
        if isinstance(result, BaseModel):
            try:
                payload = result.model_dump(mode="json", by_alias=True)
                value = {
                    "kind": "model",
                    "type": f"{type(result).__module__}:{type(result).__qualname__}",
                    "payload": payload,
                }
                serialized = json.dumps(value, ensure_ascii=False)
            except Exception as exc:  # best-effort persistence boundary
                logger.warning("idempotency encode failed error=%s", type(exc).__name__)
                return None
        elif isinstance(result, (dict, list, str, int, float, bool)):
            value = {"kind": "json", "payload": result}
            try:
                serialized = json.dumps(value, ensure_ascii=False)
            except (TypeError, ValueError) as exc:
                logger.warning("idempotency encode failed error=%s", type(exc).__name__)
                return None
        else:
            return None
        if len(serialized) > self._max_result_chars:
            logger.info(
                "idempotency result skipped persistence reason=oversize chars=%d",
                len(serialized),
            )
            return None
        return value

    def _decode(self, result: Any) -> Any | None:
        if not isinstance(result, dict):
            return None
        kind = result.get("kind")
        if kind == "json":
            return result.get("payload")
        if kind != "model":
            return None
        type_path = result.get("type")
        if not isinstance(type_path, str) or ":" not in type_path:
            return None
        module_name, _, class_name = type_path.partition(":")
        cls = None
        last_error: Exception | None = None
        # Entries written before the domain split stored ``app.models:<Class>``;
        # newer entries carry ``app.contracts.<domain>:<Class>``. Try both so
        # upgrades never lose a paid idempotent result.
        for candidate in dict.fromkeys((module_name, "app.models")):
            try:
                module = importlib.import_module(candidate)
                cls = getattr(module, class_name)
                break
            except (ImportError, AttributeError, ValueError) as exc:
                last_error = exc
        if cls is None:
            logger.warning(
                "idempotency result type unavailable error=%s",
                type(last_error).__name__ if last_error else "ValueError",
            )
            return None
        if not (isinstance(cls, type) and issubclass(cls, BaseModel)):
            return None
        try:
            return cls.model_validate(result.get("payload"))
        except Exception as exc:  # stale/incompatible payload -> treat as miss
            logger.warning("idempotency result decode failed error=%s", type(exc).__name__)
            return None


__all__ = [
    "IDEMPOTENCY_FILE_NAME",
    "IDEMPOTENCY_MAX_ENTRIES",
    "IDEMPOTENCY_MAX_RESULT_CHARS",
    "IdempotencyStore",
]