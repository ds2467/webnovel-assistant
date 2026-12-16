"""A15 persistent cost ledger: append call metadata, keep bounded history.

Every gateway outcome is written to ``12-索引/成本台账.json`` through the
journal so totals survive application restarts. Only accounting metadata is
stored — never prompt text, generated prose, or credentials. Recording is
best-effort from the caller's perspective: a ledger failure must not discard a
generation the provider already billed.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.models import (
    COST_LEDGER_MAX_ENTRIES,
    ConflictError,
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


__all__ = ["COST_LEDGER_PATH", "CostLedgerService", "CostLedgerTotals"]
