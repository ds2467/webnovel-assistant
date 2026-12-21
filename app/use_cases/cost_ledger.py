"""A15 persistent cost ledger: append call metadata, keep bounded history.

Every gateway outcome is written to ``12-索引/成本台账.json`` through the
journal so totals survive application restarts. Only accounting metadata is
stored — never prompt text, generated prose, or credentials. Recording is
best-effort from the caller's perspective: a ledger failure must not discard a
generation the provider already billed.

The same document also holds optional daily/monthly AI budget caps and the
local-day/local-month spend accumulators used to warn before the cap and to
block further paid calls once the cap is reached.
"""

from __future__ import annotations

import math
import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.models import (
    AI_BUDGET_MAX_CNY,
    AI_BUDGET_WARNING_RATIO,
    COST_LEDGER_MAX_ENTRIES,
    AIBudgetExceededError,
    BusinessRuleError,
    ConflictError,
    CostBudgetSettings,
    CostBudgetStatus,
    CostBudgetUpdateRequest,
    CostLedgerDocument,
    CostLedgerEntry,
    CostLedgerOperation,
    CostLedgerTotals,
    CostLedgerView,
    CostOperationTotals,
    ProjectContext,
)
from app.storage.cost_ledger import COST_LEDGER_PATH, CostLedgerRepository
from app.storage.journal import JournalStore


def _money(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


class CostLedgerService:
    """Serialize ledger read-modify-write and expose a read-only view."""

    def __init__(self, max_entries: int = COST_LEDGER_MAX_ENTRIES):
        self._repository = CostLedgerRepository()
        self._lock = threading.RLock()
        self._max_entries = max_entries

    def view(self, context: ProjectContext) -> CostLedgerView:
        document = self._repository.get(context.root)
        return CostLedgerView(
            totals=document.totals,
            entries=list(reversed(document.entries)),
            dropped_entries=document.dropped_entries,
            max_entries=self._max_entries,
            updated_at=document.updated_at,
            budget=self._budget_status(document, datetime.now().astimezone()),
        )

    def budget_status(self, root: Path) -> CostBudgetStatus:
        """Return the configured caps and current local-day/local-month spend."""

        with self._lock:
            document = self._repository.get(root)
        return self._budget_status(document, datetime.now().astimezone())

    def check_budget(self, root: Path) -> CostBudgetStatus:
        """Raise ``AIBudgetExceededError`` once today's/month's cap is reached."""

        status = self.budget_status(root)
        if status.level == "exceeded":
            raise AIBudgetExceededError(status.message or "AI 预算已用完")
        return status

    def set_budget(
        self, context: ProjectContext, payload: CostBudgetUpdateRequest
    ) -> CostLedgerView:
        """Replace both caps (``None`` clears one) inside the ledger document."""

        settings = CostBudgetSettings(
            daily_limit_cny=self._validated_limit(payload.daily_limit_cny, "日预算"),
            monthly_limit_cny=self._validated_limit(payload.monthly_limit_cny, "月预算"),
        )
        with self._lock:
            last_error: ConflictError | None = None
            for _ in range(2):
                try:
                    document = self._repository.get(context.root)
                    document.budget = settings
                    document.updated_at = datetime.now(timezone.utc)
                    JournalStore(context.root, "cost-ledger").execute(
                        [self._repository.operation_for(context.root, document)]
                    )
                    return self.view(context)
                except ConflictError as exc:
                    last_error = exc
            raise last_error or ConflictError("Cost ledger could not be written")

    def _validated_limit(self, value: float | None, label: str) -> float | None:
        if value is None:
            return None
        if not math.isfinite(value) or value <= 0 or value > AI_BUDGET_MAX_CNY:
            raise BusinessRuleError(
                f"{label}上限必须大于 0 且不超过 {_money(AI_BUDGET_MAX_CNY)} 元"
            )
        return round(float(value), 6)

    def _budget_status(
        self, document: CostLedgerDocument, now_local: datetime
    ) -> CostBudgetStatus:
        day_key = now_local.strftime("%Y-%m-%d")
        month_key = now_local.strftime("%Y-%m")
        spend = document.spend
        today = round(spend.daily_cost_cny, 6) if spend.daily_key == day_key else 0.0
        month = round(spend.monthly_cost_cny, 6) if spend.monthly_key == month_key else 0.0
        settings = document.budget
        daily_limit = settings.daily_limit_cny if (settings.daily_limit_cny or 0) > 0 else None
        monthly_limit = settings.monthly_limit_cny if (settings.monthly_limit_cny or 0) > 0 else None

        daily_ratio = round(today / daily_limit, 4) if daily_limit else None
        monthly_ratio = round(month / monthly_limit, 4) if monthly_limit else None
        hit_daily = daily_limit is not None and today >= daily_limit - 1e-12
        hit_monthly = monthly_limit is not None and month >= monthly_limit - 1e-12
        warn_daily = (
            daily_limit is not None
            and today >= daily_limit * AI_BUDGET_WARNING_RATIO - 1e-12
        )
        warn_monthly = (
            monthly_limit is not None
            and month >= monthly_limit * AI_BUDGET_WARNING_RATIO - 1e-12
        )

        if daily_limit is None and monthly_limit is None:
            level = "unconfigured"
            message = ""
        elif hit_daily or hit_monthly:
            level = "exceeded"
            hits: list[str] = []
            if hit_daily:
                hits.append(
                    f"今日 AI 预算已用完（¥{_money(today)} / ¥{_money(daily_limit or 0)}）"
                )
            if hit_monthly:
                hits.append(
                    f"本月 AI 预算已用完（¥{_money(month)} / ¥{_money(monthly_limit or 0)}）"
                )
            message = "；".join(hits) + "，新的 AI 生成已被拦截，可在模型设置中调整预算"
        elif warn_daily or warn_monthly:
            level = "warning"
            parts: list[str] = []
            if warn_daily and daily_ratio is not None:
                parts.append(
                    f"今日 AI 预算已用 {round(daily_ratio * 100)}%"
                    f"（¥{_money(today)} / ¥{_money(daily_limit or 0)}）"
                )
            if warn_monthly and monthly_ratio is not None:
                parts.append(
                    f"本月 AI 预算已用 {round(monthly_ratio * 100)}%"
                    f"（¥{_money(month)} / ¥{_money(monthly_limit or 0)}）"
                )
            message = "；".join(parts)
        else:
            level = "ok"
            message = ""

        return CostBudgetStatus(
            daily_limit_cny=daily_limit,
            monthly_limit_cny=monthly_limit,
            today_cost_cny=today,
            month_cost_cny=month,
            daily_ratio=daily_ratio,
            monthly_ratio=monthly_ratio,
            level=level,
            warning_ratio=AI_BUDGET_WARNING_RATIO,
            message=message,
        )

    def record(
        self,
        *,
        root: Path,
        operation: CostLedgerOperation,
        chapter_id: str | None,
        model: str,
        ok: bool,
        error_code: str = "",
        latency_ms: int = 0,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        estimated_cost_cny: float = 0.0,
        usage_reported: bool = True,
        attempts: int = 1,
    ) -> CostLedgerEntry:
        """Append one outcome to the project's ledger atomically.

        A stale before-hash (e.g. the file was edited concurrently outside this
        process) is retried once against the fresh document.
        """

        entry = CostLedgerEntry(
            entry_id=f"ce-{uuid4().hex[:12]}",
            timestamp=datetime.now(timezone.utc),
            operation=operation,
            chapter_id=chapter_id,
            model=model,
            ok=ok,
            error_code="" if ok else error_code,
            prompt_tokens=max(0, prompt_tokens),
            completion_tokens=max(0, completion_tokens),
            total_tokens=max(0, total_tokens),
            estimated_cost_cny=max(0.0, round(estimated_cost_cny, 6)),
            latency_ms=max(0, latency_ms),
            usage_reported=usage_reported,
            attempts=max(1, attempts),
        )
        with self._lock:
            last_error: ConflictError | None = None
            for _ in range(2):
                try:
                    document = self._repository.get(root)
                    self._append(document, entry)
                    JournalStore(root, "cost-ledger").execute(
                        [self._repository.operation_for(root, document)]
                    )
                    return entry
                except ConflictError as exc:
                    last_error = exc
            raise last_error or ConflictError("Cost ledger could not be written")

    def _append(self, document: CostLedgerDocument, entry: CostLedgerEntry) -> None:
        self._accumulate_spend(document, entry)
        document.entries.append(entry)
        if len(document.entries) > self._max_entries:
            overflow = len(document.entries) - self._max_entries
            del document.entries[:overflow]
            document.dropped_entries += overflow

        totals = document.totals
        totals.calls += 1
        operation_totals = totals.by_operation.get(entry.operation) or CostOperationTotals()
        operation_totals.calls += 1
        if entry.ok:
            totals.prompt_tokens += entry.prompt_tokens
            totals.completion_tokens += entry.completion_tokens
            totals.total_tokens += entry.total_tokens
            totals.estimated_cost_cny = round(totals.estimated_cost_cny + entry.estimated_cost_cny, 6)
            operation_totals.total_tokens += entry.total_tokens
            operation_totals.estimated_cost_cny = round(
                operation_totals.estimated_cost_cny + entry.estimated_cost_cny, 6
            )
        else:
            totals.failed_calls += 1
            totals.last_error_code = entry.error_code
            operation_totals.failed_calls += 1
        totals.by_operation[entry.operation] = operation_totals
        document.updated_at = entry.timestamp

    def _accumulate_spend(self, document: CostLedgerDocument, entry: CostLedgerEntry) -> None:
        """Fold one entry into the local-day/local-month spend accumulators.

        A legacy document without accumulators is backfilled once from the
        retained entries so today's/this month's earlier calls still count.
        """

        entry_local = entry.timestamp.astimezone()
        day_key = entry_local.strftime("%Y-%m-%d")
        month_key = entry_local.strftime("%Y-%m")
        spend = document.spend
        if not spend.daily_key and not spend.monthly_key and document.entries:
            day_total = 0.0
            month_total = 0.0
            for old in document.entries:
                if not old.ok:
                    continue
                old_local = old.timestamp.astimezone()
                if old_local.strftime("%Y-%m-%d") == day_key:
                    day_total += old.estimated_cost_cny
                if old_local.strftime("%Y-%m") == month_key:
                    month_total += old.estimated_cost_cny
            spend.daily_key = day_key
            spend.daily_cost_cny = round(day_total, 6)
            spend.monthly_key = month_key
            spend.monthly_cost_cny = round(month_total, 6)
        if spend.daily_key != day_key:
            spend.daily_key = day_key
            spend.daily_cost_cny = 0.0
        if spend.monthly_key != month_key:
            spend.monthly_key = month_key
            spend.monthly_cost_cny = 0.0
        if entry.ok and entry.estimated_cost_cny > 0:
            spend.daily_cost_cny = round(spend.daily_cost_cny + entry.estimated_cost_cny, 6)
            spend.monthly_cost_cny = round(spend.monthly_cost_cny + entry.estimated_cost_cny, 6)


__all__ = ["COST_LEDGER_PATH", "CostLedgerService", "CostLedgerTotals"]