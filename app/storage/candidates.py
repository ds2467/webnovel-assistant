"""Repository for the sole authoritative 12-索引/候选.json document."""

import json
from pathlib import Path

from app.models import CandidateDocument, ConflictError, JournalOperation
from app.storage.file_operations import content_operation
from app.storage.paths import PathGuard


CANDIDATE_PATH = "12-索引/候选.json"


class CandidateRepository:
    """Load the complete candidate document and build one journal operation."""

    def get(self, root: Path) -> CandidateDocument:
        path = PathGuard.resolve_relative(root, CANDIDATE_PATH)
        if not path.exists():
            return CandidateDocument()
        try:
            return CandidateDocument.model_validate_json(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("Candidate document is invalid") from exc

    def operation_for(self, root: Path, document: CandidateDocument) -> JournalOperation:
        """Serialize every candidate without writing chapter frontmatter."""

        content = json.dumps(
            document.model_dump(mode="json", by_alias=True),
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        return content_operation(root, CANDIDATE_PATH, content)
