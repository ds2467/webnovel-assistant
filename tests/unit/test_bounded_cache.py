"""Bounded idempotency cache preserves retry semantics under an LRU cap."""

import pytest

from app.models import ConflictError
from app.use_cases.bounded_cache import BoundedIdempotencyCache


def test_exact_retry_returns_original_result():
    cache = BoundedIdempotencyCache(capacity=4)
    cache.remember(("p", "save", "k"), "fp-1", {"fileHash": "abc"})

    assert cache.get(("p", "save", "k"), "fp-1") == {"fileHash": "abc"}


def test_same_key_different_fingerprint_is_rejected():
    cache = BoundedIdempotencyCache(capacity=4)
    cache.remember(("p", "save", "k"), "fp-1", "first")

    with pytest.raises(ConflictError):
        cache.get(("p", "save", "k"), "fp-2")


def test_miss_returns_none():
    cache = BoundedIdempotencyCache(capacity=4)
    assert cache.get(("p", "save", "missing"), "fp") is None


def test_capacity_is_bounded_and_evicts_least_recently_used():
    cache = BoundedIdempotencyCache(capacity=2)
    cache.remember("a", "fp-a", 1)
    cache.remember("b", "fp-b", 2)
    # Refresh "a" so "b" becomes least-recently-used.
    assert cache.get("a", "fp-a") == 1
    cache.remember("c", "fp-c", 3)

    assert len(cache) == 2
    assert cache.get("b", "fp-b") is None
    assert cache.get("a", "fp-a") == 1
    assert cache.get("c", "fp-c") == 3


def test_clear_removes_all_entries():
    cache = BoundedIdempotencyCache(capacity=4)
    cache.remember("a", "fp", 1)
    cache.clear()
    assert len(cache) == 0
