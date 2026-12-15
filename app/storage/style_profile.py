"""Repository for the sole authoritative 12-索引/风格档案.json document."""

import json
from pathlib import Path

from app.models import ConflictError, JournalOperation, StyleDocument
from app.storage.file_operations import content_operation
from app.storage.paths import PathGuard


STYLE_PROFILE_PATH = "12-索引/风格档案.json"


class StyleProfileRepository:
    """Load the complete style document and build one journal operation."""

    def get(self, root: Path) -> StyleDocument:
        path = PathGuard.resolve_relative(root, STYLE_PROFILE_PATH)
        if not path.exists():
            return StyleDocument()
        try:
            return StyleDocument.model_validate_json(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("Style profile document is invalid") from exc

    def operation_for(self, root: Path, document: StyleDocument) -> JournalOperation:
        """Serialize the style document as one atomic journal operation."""

        content = json.dumps(
            document.model_dump(mode="json", by_alias=True),
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        return content_operation(root, STYLE_PROFILE_PATH, content)
