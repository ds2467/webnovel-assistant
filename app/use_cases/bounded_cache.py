"""Bounded process-local idempotency caches.

Front-end writes use a fresh UUID key for every save/rename/snapshot, so an
unbounded dict grows for the lifetime of the process. These caches keep the
exact retry semantics (same key + same fingerprint returns the original
result; same key + different fingerprint is rejected) while capping memory.

Durable, on-disk recovery idempotency (RecoveryStore checkpoints) is NOT
replaced: that is a data-safety contract and must survive restarts.
"""

import threading
from collections import OrderedDict
from typing import TypeVar

from app.models import ConflictError

KeyT = TypeVar("KeyT")
ValueT = TypeVar("ValueT")

DEFAULT_CAPACITY = 1024


class BoundedIdempotencyCache:
    """LRU map of key -> (fingerprint, result) with a fixed capacity.

    Thread-safe on its own: ``IdempotentExecutor`` only serialises callers that
    share an idempotency key (striped locks), so unrelated keys reach the same
    ``OrderedDict`` concurrently. Without this lock ``get`` could lose an entry
    to another thread's eviction between its membership check and its ``pop``.
    """

    def __init__(self, capacity: int = DEFAULT_CAPACITY):
        if capacity < 1:
            raise ValueError("Cache capacity must be positive")
        self._capacity = capacity
        self._items: OrderedDict = OrderedDict()
        self._lock = threading.RLock()

    def get(self, key, fingerprint: str):
        """Return the cached result, None on miss, or raise on key reuse."""

        with self._lock:
            if key not in self._items:
                return None
            stored_fingerprint, result = self._items.pop(key)
            self._items[key] = (stored_fingerprint, result)  # refresh LRU order
        if stored_fingerprint != fingerprint:
            raise ConflictError("Idempotency key was already used for another request")
        return result

    def remember(self, key, fingerprint: str, result) -> None:
        """Store a result, evicting the least-recently-used entry if full."""

        with self._lock:
            if key in self._items:
                del self._items[key]
            self._items[key] = (fingerprint, result)
            while len(self._items) > self._capacity:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)
