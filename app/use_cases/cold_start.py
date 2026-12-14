"""Application workflow for setting cold start (1.2 T1-4).

Scan is strictly read-only. Adopt and ignore are explicit author decisions:
adopt delegates to SettingService so the bible format contract and every
read-only derivative stay atomic; ignore is committed through the journal.
"""

import threading

from app.domain.cold_start import scan_candidates
from app.models import (
    BusinessRuleError,
    ColdStartApplyRequest,
    ColdStartApplyResult,
    ColdStartPick,
    ColdStartScanResult,
    ProjectContext,
)
from app.storage.cold_start import ColdStartIgnoredRepository
from app.storage.journal import JournalStore
from app.storage.repositories import ChapterRepository
from app.use_cases.settings import SettingService


class ColdStartService:
    """Extract name suggestions and apply only the decisions the author makes."""

    def __init__(
        self,
        settings: SettingService | None = None,
        chapters: ChapterRepository | None = None,
        ignored_repo: ColdStartIgnoredRepository | None = None,
    ):
        self._settings = settings or SettingService()
        self._chapters = chapters or ChapterRepository()
        self._ignored_repo = ignored_repo or ColdStartIgnoredRepository()
        self._lock = threading.RLock()

    def scan(
        self,
        context: ProjectContext,
        *,
        min_count: int = 2,
        limit: int = 120,
    ) -> ColdStartScanResult:
        """Read chapters and the bible; return ranked suggestions, write nothing."""

        records = self._chapters.list(context.root)
        bodies = [record.body for record in records]
        document = self._settings.get_bible_document(context)
        existing: set[str] = set()
        for entry in document.entries:
            existing.add(entry.name)
            existing.update(entry.aliases)
        ignored = self._ignored_repo.read(context.root)
        return scan_candidates(
            bodies, existing, ignored, min_count=min_count, limit=limit
        )

    def apply(
        self,
        context: ProjectContext,
        payload: ColdStartApplyRequest,
        idempotency_key: str,
    ) -> ColdStartApplyResult:
        """Adopt chosen names into the bible and persist new ignored names.

        Re-adopting a name already in the bible is skipped (idempotent across
        restarts because the check is against the authoritative file). Adoption
        calls SettingService once per name, each with a derived idempotency key
        so a retried HTTP request never duplicates entries within one process.
        """

        if not payload.adopt and not payload.ignore:
            raise BusinessRuleError("Cold start requires at least one adopt or ignore decision")

        with self._lock:
            document = self._settings.get_bible_document(context)
            existing: set[str] = set()
            for entry in document.entries:
                existing.add(entry.name)
                existing.update(entry.aliases)

            adopted: list[str] = []
            skipped: list[str] = []
            for pick in payload.adopt:
                if pick.name in existing:
                    skipped.append(pick.name)
                    continue
                self._settings.create_entry(
                    context,
                    _to_entry_request(pick),
                    idempotency_key=f"{idempotency_key}:adopt:{pick.key}",
                )
                existing.add(pick.name)
                adopted.append(pick.name)

            ignored_before = self._ignored_repo.read(context.root)
            ignored_after = set(ignored_before)
            newly_ignored: list[str] = []
            for name in payload.ignore:
                cleaned = name.strip()
                if not cleaned or cleaned in ignored_after or cleaned in existing:
                    continue
                ignored_after.add(cleaned)
                newly_ignored.append(cleaned)

            if newly_ignored:
                operation = self._ignored_repo.operation_for(context.root, ignored_after)
                JournalStore(context.root, f"cold-start-{context.page_session_id}").execute(
                    [operation]
                )

            bible = self._settings.get_bible(context)
            return ColdStartApplyResult(
                bible=bible, adopted=adopted, ignored=newly_ignored, skipped=skipped
            )


def _to_entry_request(pick: ColdStartPick) -> object:
    """Build a SettingEntryCreateRequest from an adopted candidate."""

    from app.models import SettingEntryCreateRequest

    return SettingEntryCreateRequest(type=pick.type, name=pick.name)
