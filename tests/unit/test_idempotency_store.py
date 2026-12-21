"""Durable idempotency store + executor restart semantics."""

from pathlib import Path
from uuid import uuid4

import pytest

from app.models import ConflictError, CostBudgetStatus
from app.storage.idempotency import IDEMPOTENCY_FILE_NAME, IdempotencyStore
from app.use_cases.execution import IdempotentExecutor


def sample_status() -> CostBudgetStatus:
    return CostBudgetStatus(
        daily_limit_cny=1.5,
        today_cost_cny=1.2,
        daily_ratio=0.8,
        level="warning",
        message="今日 AI 预算已用 80%",
    )


def test_store_persists_pydantic_result_across_instances(tmp_path: Path):
    store = IdempotencyStore(tmp_path)
    assert store.path == tmp_path / "library" / IDEMPOTENCY_FILE_NAME
    assert store.remember("k1", "fp1", sample_status()) is True

    fresh = IdempotencyStore(tmp_path)
    restored = fresh.get("k1", "fp1")
    assert isinstance(restored, CostBudgetStatus)
    assert restored == sample_status()
    assert len(fresh) == 1
    assert fresh.path.is_file()
    raw = fresh.path.read_text("utf-8")
    assert "fp1" in raw and "今日 AI 预算已用 80%" in raw


def test_store_roundtrips_plain_json_and_skips_unsupported(tmp_path: Path):
    store = IdempotencyStore(tmp_path)
    assert store.remember("dict", "fp", {"ok": True, "n": 2}) is True
    assert store.get("dict", "fp") == {"ok": True, "n": 2}
    assert store.remember("none", "fp", None) is False
    assert store.remember("obj", "fp", object()) is False


def test_store_rejects_reused_key_with_different_fingerprint(tmp_path: Path):
    store = IdempotencyStore(tmp_path)
    store.remember("k1", "fp1", sample_status())
    with pytest.raises(ConflictError):
        store.get("k1", "fp2")


def test_store_corrupt_file_degrades_to_miss_and_recovers(tmp_path: Path):
    store = IdempotencyStore(tmp_path)
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text("{not json", "utf-8")
    assert store.get("k1", "fp1") is None
    assert store.remember("k1", "fp1", sample_status()) is True
    assert IdempotencyStore(tmp_path).get("k1", "fp1") == sample_status()


def test_store_bounds_entries_and_skips_oversized_results(tmp_path: Path):
    store = IdempotencyStore(tmp_path, max_entries=2)
    for key in ("a", "b", "c"):
        assert store.remember(key, "fp", {"key": key}) is True
    assert len(store) == 2
    assert store.get("a", "fp") is None  # oldest evicted
    assert store.get("b", "fp") == {"key": "b"}
    assert store.get("c", "fp") == {"key": "c"}

    tiny = IdempotencyStore(tmp_path / "tiny", max_result_chars=10)
    assert tiny.remember("big", "fp", {"text": "x" * 64}) is False


def test_executor_replays_persisted_result_after_restart(tmp_path: Path):
    project_id = uuid4()
    calls = {"n": 0}

    def callback():
        calls["n"] += 1
        return sample_status()

    first = IdempotentExecutor(store=IdempotencyStore(tmp_path))
    assert first.execute(project_id, "draft-generate", "key-1", "fp-1", callback) == sample_status()
    assert calls["n"] == 1

    # A brand-new executor with a fresh store instance models an app restart.
    restarted = IdempotentExecutor(store=IdempotencyStore(tmp_path))
    replayed = restarted.execute(project_id, "draft-generate", "key-1", "fp-1", callback)
    assert replayed == sample_status()
    assert calls["n"] == 1

    with pytest.raises(ConflictError):
        restarted.execute(project_id, "draft-generate", "key-1", "fp-2", callback)
    assert calls["n"] == 1


def test_executor_persist_failure_still_returns_billed_result(tmp_path: Path):
    class BrokenStore(IdempotencyStore):
        def remember(self, cache_key, fingerprint, result):
            raise ConflictError("disk full")

    project_id = uuid4()
    executor = IdempotentExecutor(store=BrokenStore(tmp_path))
    result = executor.execute(project_id, "draft-generate", "key-2", "fp", sample_status)
    assert result == sample_status()
    # The in-process cache still serves the exact retry.
    replay = executor.execute(project_id, "draft-generate", "key-2", "fp", lambda: None)
    assert replay == sample_status()


def test_store_decodes_legacy_app_models_type_path(tmp_path: Path):
    store = IdempotencyStore(tmp_path)
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text(
        '{"version":1,"entries":{"legacy":{"fingerprint":"fp","result":'
        '{"kind":"model","type":"app.models:CostBudgetStatus","payload":'
        '{"dailyLimitCny":1.5,"todayCostCny":1.2,"dailyRatio":0.8,'
        '"level":"warning","message":"legacy"}}}}}',
        "utf-8",
    )
    restored = IdempotencyStore(tmp_path).get("legacy", "fp")
    assert isinstance(restored, CostBudgetStatus)
    assert restored.message == "legacy"