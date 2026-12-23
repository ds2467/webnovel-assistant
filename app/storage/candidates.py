"""Repository for the sole authoritative 12-索引/候选.json document."""

import json
from pathlib import Path

from app.domain.text import hash_bytes
from app.models import CandidateDocument, ConflictError, JournalOperation
from app.storage.file_operations import UNSET_EXPECTED_HASH, content_operation
from app.storage.paths import PathGuard


CANDIDATE_PATH = "12-索引/候选.json"


class CandidateRepository:
    """Load the complete candidate document and build one journal operation."""

    def get(self, root: Path) -> CandidateDocument:
        document, _ = self.get_with_hash(root)
        return document

    def get_with_hash(self, root: Path) -> tuple[CandidateDocument, str | None]:
        """Read the manifest together with the file hash it was parsed from."""

        path = PathGuard.resolve_relative(root, CANDIDATE_PATH)
        if not path.exists():
            return CandidateDocument(), None
        try:
            raw = path.read_bytes()
            document = CandidateDocument.model_validate_json(raw.decode("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("Candidate document is invalid") from exc
        return document, hash_bytes(raw)

    def operation_for(
        self,
        root: Path,
        document: CandidateDocument,
        expected_before_hash: str | None | object = UNSET_EXPECTED_HASH,
    ) -> JournalOperation:
        """Serialize every candidate without writing chapter frontmatter."""

        content = json.dumps(
            document.model_dump(mode="json", by_alias=True),
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        return content_operation(
            root, CANDIDATE_PATH, content, expected_before_hash=expected_before_hash
        )