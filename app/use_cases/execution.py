"""Shared process-local idempotency for ordinary S1 application writes."""

import json
import threading
from collections.abc import Callable
from typing import TypeVar
from uuid import UUID

from app.domain.text import hash_bytes
from app.models import ConflictError


ResultT = TypeVar("ResultT")


def request_fingerprint(operation: str, payload: dict) -> str:
    """Bind an idempotency result to the operation and complete request payload."""

    serialized = json.dumps(
        {"operation": operation, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hash_bytes(serialized.encode("utf-8"))


class IdempotentExecutor:
    """Serialize check-execute-remember within one process-scoped service."""

    def __init__(self):
        self._results: dict[tuple[str, str, str], tuple[str, object]] = {}
        self._lock = threading.RLock()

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
        with self._lock:
            cached = self._results.get(cache_key)
            if cached:
                if cached[0] != fingerprint:
                    raise ConflictError("Idempotency key was already used for another request")
                return cached[1]  # type: ignore[return-value]
            result = callback()
            self._results[cache_key] = (fingerprint, result)
            return result
