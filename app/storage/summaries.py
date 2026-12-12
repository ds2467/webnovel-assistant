"""Repository for the sole authoritative 12-索引/摘要.json document."""

import json
from pathlib import Path

from app.models import ConflictError, JournalOperation, SummaryDocument
from app.storage.file_operations import content_operation
from app.storage.paths import PathGuard


SUMMARY_PATH = "12-索引/摘要.json"


class SummaryRepository:
    """Load the complete summary document and construct one journal operation."""

    def get(self, root: Path) -> SummaryDocument:
        path = PathGuard.resolve_relative(root, SUMMARY_PATH)
        if not path.exists():
            return SummaryDocument()
        try:
            return SummaryDocument.model_validate_json(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("Summary document is invalid") from exc

    def operation_for(self, root: Path, document: SummaryDocument) -> JournalOperation:
        """Serialize every item and candidate without writing chapter frontmatter."""

        content = json.dumps(
            document.model_dump(mode="json", by_alias=True),
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        return content_operation(root, SUMMARY_PATH, content)
