"""Bounded idempotency cache preserves retry semantics under an LRU cap."""

import threading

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


def test_concurrent_unrelated_keys_do_not_corrupt_the_lru_map():
    """The executor only locks per idempotency key, so the cache must lock itself."""

    cache = BoundedIdempotencyCache(capacity=4)
    errors: list[BaseException] = []
    barrier = threading.Barrier(8)

    def writer(worker: int) -> None:
        barrier.wait()
        for index in range(3000):
            try:
                cache.remember((worker, index), "fp", index)
            except Exception as exc:  # noqa: BLE001 - recorded and asserted below
                errors.append(exc)
                return

    def reader(worker: int) -> None:
        barrier.wait()
        for index in range(3000):
            try:
                # Keys that are present most of the time; eviction by writers
                # must read as a miss, never as a KeyError.
                cache.get((worker % 4, index % 6), "fp")
            except Exception as exc:  # noqa: BLE001 - recorded and asserted below
                errors.append(exc)
                return

    threads = [
        *[threading.Thread(target=writer, args=(worker,)) for worker in range(4)],
        *[threading.Thread(target=reader, args=(worker,)) for worker in range(4)],
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert not errors
    assert all(not thread.is_alive() for thread in threads)
    assert len(cache) <= 4
