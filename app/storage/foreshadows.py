"""Repository for the authoritative 09-伏笔/台账.md table."""

from __future__ import annotations

from pathlib import Path

from app.domain.foreshadow import parse_ledger, serialize_ledger
from app.models import ConflictError, ForeshadowEntry, JournalOperation
from app.storage.file_operations import content_operation
from app.storage.paths import PathGuard


FORESHADOW_LEDGER_PATH = "09-伏笔/台账.md"


class ForeshadowRepository:
    """Read the ledger and construct whole-document journal operations."""

    def list(self, root: Path) -> list[ForeshadowEntry]:
        path = PathGuard.resolve_relative(root, FORESHADOW_LEDGER_PATH)
        if not path.exists():
            return []
        try:
            return parse_ledger(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("Foreshadow ledger is invalid") from exc

    def operation_for(self, root: Path, entries: list[ForeshadowEntry]) -> JournalOperation:
        """Serialize all rows; callers decide which stable IDs are changed."""

        return content_operation(root, FORESHADOW_LEDGER_PATH, serialize_ledger(entries))
