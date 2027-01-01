"""Shared idempotency for application writes and billable AI generations.

The process-local LRU returns the first result for an exact retry. When the
application mounts an ``IdempotencyStore`` (see ``app.bootstrap``) the same
result is also persisted under the app data directory, so replaying a key
after a restart returns the original answer instead of paying for the model a
second time. A key reused with a different payload is rejected either way.
"""

import json
import logging
import threading
from collections.abc import Callable
from typing import TypeVar
from uuid import UUID

from app.domain.text import hash_bytes
from app.models import ConflictError
from app.storage.idempotency import IdempotencyStore
from app.use_cases.bounded_cache import BoundedIdempotencyCache

IDEMPOTENCY_LOCK_STRIPES = 64

logger = logging.getLogger("writing_workbench")

ResultT = TypeVar("ResultT")

_default_store: IdempotencyStore | None = None
_default_store_lock = threading.RLock()


def request_fingerprint(operation: str, payload: dict) -> str:
    """Bind an idempotency result to the operation and complete request payload."""

    serialized = json.dumps(
        {"operation": operation, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hash_bytes(serialized.encode("utf-8"))


def configure_default_idempotency_store(store: IdempotencyStore | None) -> None:
    """Mount the durable store used by services constructed afterwards."""

    global _default_store
    with _default_store_lock:
        _default_store = store


def default_idempotency_store() -> IdempotencyStore | None:
    with _default_store_lock:
        return _default_store


class IdempotentExecutor:
    """Serialize check-execute-remember within one process-scoped service."""

    def __init__(self, store: IdempotencyStore | None = None):
        self._results = BoundedIdempotencyCache()
        # Stripe the lock instead of one global mutex: an in-flight generation
        # must not serialise unrelated projects (or unrelated operations on the
        # same project) while it waits on the model provider.
        self._locks = [threading.RLock() for _ in range(IDEMPOTENCY_LOCK_STRIPES)]
        self._store = store if store is not None else default_idempotency_store()

    def _lock_for(self, cache_key: tuple[str, str, str]) -> threading.RLock:
        """Pick the bounded stripe guarding one idempotency key."""

        return self._locks[hash(cache_key) % IDEMPOTENCY_LOCK_STRIPES]

    def execute(
        self,
        project_id: UUID,
        operation: str,
        key: str,
        fingerprint: str,
        callback: Callable[[], ResultT],
    ) -> ResultT:
        """Return the first result for an exact retry and reject changed requests."""

        cache_key = (str(project_id), operation, key)
        persist_key = json.dumps(list(cache_key), ensure_ascii=False, separators=(",", ":"))
        with self._lock_for(cache_key):
            cached = self._results.get(cache_key, fingerprint)
            if cached is not None:
                return cached  # type: ignore[return-value]
            if self._store is not None:
                persisted = self._store.get(persist_key, fingerprint)
                if persisted is not None:
                    self._results.remember(cache_key, fingerprint, persisted)
                    return persisted  # type: ignore[return-value]
            result = callback()
            self._results.remember(cache_key, fingerprint, result)
            if self._store is not None:
                try:
                    self._store.remember(persist_key, fingerprint, result)
                except Exception as exc:  # persistence is best-effort; billed result stands
                    logger.warning("idempotency persist failed error=%s", type(exc).__name__)
            return result


__all__ = [
    "ConflictError",
    "IdempotentExecutor",
    "configure_default_idempotency_store",
    "default_idempotency_store",
    "request_fingerprint",
]