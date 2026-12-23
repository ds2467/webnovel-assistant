"""AI budget caps: period spend accumulators, warning/exceeded levels, blocking."""

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import LLMCallContext, LLMRequest, ModelGateway
from app.models import (
    AIBudgetExceededError,
    BusinessRuleError,
    CostBudgetUpdateRequest,
    CostLedgerDocument,
    CostLedgerEntry,
    CostPeriodSpend,
    GrantKind,
    Platform,
    ProjectContext,
    WriteGrant,
)
from app.storage.cost_ledger import COST_LEDGER_PATH, CostLedgerRepository
from app.storage.journal import JournalStore
from app.use_cases.cost_ledger import CostLedgerService


def make_context(root: Path) -> ProjectContext:
    return ProjectContext(
        project_id=uuid4(), root=root, page_session_id=uuid4(), schema_version=1,
        platform=Platform.NONE,
        grant=WriteGrant(
            token="t", kind=GrantKind.PROJECT, root=root,
            created_at=datetime.now(timezone.utc),
        ),
    )


def record(service: CostLedgerService, root: Path, cost: float = 0.0002, **overrides):
    values = dict(
        root=root, operation="draft", chapter_id="c-1", model="deepseek-chat",
        ok=True, latency_ms=120, prompt_tokens=100, completion_tokens=50,
        total_tokens=150, estimated_cost_cny=cost,
    )
    values.update(overrides)
    return service.record(**values)


def ok_payload() -> tuple[int, str]:
    return 200, json.dumps({
        "choices": [{"message": {"content": "正文"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    })


def make_gateway(tmp_path: Path, calls: dict):
    store = CredentialStore(tmp_path / "llm.json")
    store.save("sk-secret-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))

    def transport(url, headers, body, timeout):
        calls["n"] += 1
        return ok_payload()

    return ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=CostLedgerService(),
    )


def test_budget_unconfigured_then_tracks_period_spend(tmp_path: Path):
    root = tmp_path / "作品"
    root.mkdir()
    service = CostLedgerService()
    fresh = service.view(make_context(root))
    assert fresh.budget.level == "unconfigured"
    assert fresh.budget.today_cost_cny == 0 and fresh.budget.month_cost_cny == 0

    record(service, root, cost=0.0002)
    record(service, root, cost=0.0003)
    view = service.view(make_context(root))
    assert view.budget.today_cost_cny == pytest.approx(0.0005)
    assert view.budget.month_cost_cny == pytest.approx(0.0005)
    assert view.budget.daily_limit_cny is None and view.budget.monthly_limit_cny is None


def test_budget_warns_at_80_percent_then_blocks_and_persists(tmp_path: Path):
    root = tmp_path / "作品"
    root.mkdir()
    service = CostLedgerService()
    context = make_context(root)
    saved = service.set_budget(
        context, CostBudgetUpdateRequest(daily_limit_cny=0.0005, monthly_limit_cny=10)
    )
    assert saved.budget.level == "ok"
    assert saved.budget.daily_limit_cny == pytest.approx(0.0005)
    assert saved.budget.monthly_limit_cny == pytest.approx(10)

    record(service, root, cost=0.0002)
    record(service, root, cost=0.0002)
    warning = service.view(context).budget
    assert warning.level == "warning"
    assert warning.daily_ratio == pytest.approx(0.8)
    assert "80%" in warning.message

    record(service, root, cost=0.0002)
    exceeded = service.view(context).budget
    assert exceeded.level == "exceeded"
    assert "今日 AI 预算已用完" in exceeded.message
    with pytest.raises(AIBudgetExceededError) as exc:
        service.check_budget(root)
    assert exc.value.code == "AI_BUDGET_EXCEEDED" and exc.value.status_code == 422

    # Clears once the cap is raised, and the settings survive a fresh instance.
    service.set_budget(context, CostBudgetUpdateRequest(daily_limit_cny=1, monthly_limit_cny=None))
    persisted = CostLedgerService().budget_status(root)
    assert persisted.level == "ok" and persisted.monthly_limit_cny is None


def test_budget_monthly_cap_validation_and_clearing(tmp_path: Path):
    root = tmp_path / "作品"
    root.mkdir()
    service = CostLedgerService()
    context = make_context(root)
    service.set_budget(context, CostBudgetUpdateRequest(daily_limit_cny=None, monthly_limit_cny=0.0002))
    record(service, root, cost=0.0002)
    status = service.budget_status(root)
    assert status.level == "exceeded"
    assert "本月 AI 预算已用完" in status.message

    for bad in (0, -1, float("inf"), 10_000_000):
        with pytest.raises(BusinessRuleError):
            service.set_budget(context, CostBudgetUpdateRequest(daily_limit_cny=bad))

    cleared = service.set_budget(context, CostBudgetUpdateRequest())
    assert cleared.budget.level == "unconfigured"
    assert cleared.budget.daily_limit_cny is None and cleared.budget.monthly_limit_cny is None


def test_previous_day_and_month_spend_do_not_count(tmp_path: Path):
    root = tmp_path / "作品"
    root.mkdir()
    yesterday = datetime.now(timezone.utc) - timedelta(days=40)
    entry = CostLedgerEntry(
        entry_id="ce-000000000001", timestamp=yesterday, operation="draft",
        chapter_id="c-1", model="deepseek-chat", ok=True, prompt_tokens=10,
        completion_tokens=5, total_tokens=15, estimated_cost_cny=5.0,
    )
    document = CostLedgerDocument(
        entries=[entry],
        budget={"daily_limit_cny": 1, "monthly_limit_cny": 1},
        spend=CostPeriodSpend(
            daily_key=yesterday.astimezone().strftime("%Y-%m-%d"), daily_cost_cny=5.0,
            monthly_key=yesterday.astimezone().strftime("%Y-%m"), monthly_cost_cny=5.0,
        ),
    )
    repository = CostLedgerRepository()
    JournalStore(root, "cost-ledger").execute([repository.operation_for(root, document)])

    status = CostLedgerService().budget_status(root)
    assert status.today_cost_cny == 0 and status.month_cost_cny == 0
    assert status.level == "ok"


def test_legacy_ledger_without_accumulators_is_backfilled(tmp_path: Path):
    root = tmp_path / "作品"
    root.mkdir()
    now = datetime.now(timezone.utc)
    entry = CostLedgerEntry(
        entry_id="ce-000000000002", timestamp=now, operation="draft",
        chapter_id="c-1", model="deepseek-chat", ok=True, prompt_tokens=10,
        completion_tokens=5, total_tokens=15, estimated_cost_cny=0.0004,
    )
    legacy = CostLedgerDocument(entries=[entry]).model_dump(mode="json", by_alias=True)
    legacy.pop("spend", None)
    legacy.pop("budget", None)
    path = root / COST_LEDGER_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(legacy, ensure_ascii=False), "utf-8")

    service = CostLedgerService()
    record(service, root, cost=0.0002)
    status = service.budget_status(root)
    assert status.today_cost_cny == pytest.approx(0.0006)
    assert status.month_cost_cny == pytest.approx(0.0006)


def test_gateway_blocks_paid_call_once_budget_reached(tmp_path: Path):
    root = tmp_path / "作品"
    root.mkdir()
    service = CostLedgerService()
    service.set_budget(make_context(root), CostBudgetUpdateRequest(daily_limit_cny=0.00002))
    calls = {"n": 0}
    gateway = make_gateway(tmp_path, calls)
    call = LLMCallContext(root=root, project_id="p1", operation="draft", chapter_id="c-1")

    first = gateway.generate(LLMRequest(messages=[{"role": "user", "content": "hi"}], call=call))
    assert first.estimated_cost_cny == pytest.approx(0.00002)
    assert calls["n"] == 1

    with pytest.raises(AIBudgetExceededError) as exc:
        gateway.generate(LLMRequest(messages=[{"role": "user", "content": "hi"}], call=call))
    assert exc.value.code == "AI_BUDGET_EXCEEDED"
    assert calls["n"] == 1  # transport never called again
    assert service.view(make_context(root)).totals.calls == 1  # blocked call not recorded
    assert gateway.stats.calls == 1


def test_concurrent_gateway_calls_serialize_budget_check_and_spend(tmp_path: Path):
    """Two simultaneous paid calls must not both pass the same budget check."""

    root = tmp_path / "作品"
    root.mkdir()
    service = CostLedgerService()
    service.set_budget(make_context(root), CostBudgetUpdateRequest(daily_limit_cny=0.00001))
    store = CredentialStore(tmp_path / "llm-race.json")
    store.save("sk-secret-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))
    counter = {"n": 0}
    counter_lock = threading.Lock()

    def transport(url, headers, body, timeout):
        with counter_lock:
            counter["n"] += 1
        time.sleep(0.15)
        return ok_payload()

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None, ledger=service,
    )
    call = LLMCallContext(root=root, project_id="p1", operation="draft", chapter_id="c-1")
    outcomes: list[str] = []
    outcomes_lock = threading.Lock()
    barrier = threading.Barrier(3)

    def worker():
        barrier.wait()
        try:
            gateway.generate(LLMRequest(messages=[{"role": "user", "content": "hi"}], call=call))
            result = "ok"
        except AIBudgetExceededError:
            result = "blocked"
        with outcomes_lock:
            outcomes.append(result)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    barrier.wait()
    for thread in threads:
        thread.join(timeout=10)

    assert counter["n"] == 1
    assert sorted(outcomes) == ["blocked", "ok"]
    assert service.view(make_context(root)).totals.calls == 1


def test_gateway_ignores_unreadable_ledger_for_budget_guard(tmp_path: Path):
    root = tmp_path / "作品"
    (root / "12-索引").mkdir(parents=True)
    (root / COST_LEDGER_PATH).write_text("corrupt", "utf-8")
    calls = {"n": 0}
    gateway = make_gateway(tmp_path, calls)
    call = LLMCallContext(root=root, project_id="p1", operation="draft", chapter_id="c-1")
    response = gateway.generate(LLMRequest(messages=[{"role": "user", "content": "hi"}], call=call))
    assert response.text == "正文"
    assert calls["n"] == 1