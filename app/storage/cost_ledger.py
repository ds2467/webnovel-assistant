"""Repository for the sole authoritative 12-索引/成本台账.json document."""

import json
from pathlib import Path

from app.models import ConflictError, CostLedgerDocument, JournalOperation
from app.storage.file_operations import content_operation
from app.storage.paths import PathGuard


COST_LEDGER_PATH = "12-索引/成本台账.json"


class CostLedgerRepository:
    """Load the per-project cost ledger and build one journal operation."""

    def get(self, root: Path) -> CostLedgerDocument:
        path = PathGuard.resolve_relative(root, COST_LEDGER_PATH)
        if not path.exists():
            return CostLedgerDocument()
        try:
            return CostLedgerDocument.model_validate_json(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("Cost ledger document is invalid") from exc

    def operation_for(self, root: Path, document: CostLedgerDocument) -> JournalOperation:
        content = json.dumps(
            document.model_dump(mode="json", by_alias=True),
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        return content_operation(root, COST_LEDGER_PATH, content)
