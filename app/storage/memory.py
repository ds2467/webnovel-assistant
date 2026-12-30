"""Repository for the authoritative 13-记忆/记忆账本.json memory document."""

from __future__ import annotations

import json
from pathlib import Path

from app.domain.text import hash_bytes
from app.models import ConflictError, JournalOperation, MemoryDocument
from app.storage.file_operations import UNSET_EXPECTED_HASH, content_operation
from app.storage.paths import PathGuard
from app.storage.repositories import MEMORY_PATH


class MemoryRepository:
    """Load and atomically persist the project's pending memory ledger."""

    def get(self, root: Path) -> MemoryDocument:
        document, _ = self.get_with_hash(root)
        return document

    def get_with_hash(self, root: Path) -> tuple[MemoryDocument, str | None]:
        """Read the document together with the exact file hash it came from."""

        path = PathGuard.resolve_relative(root, MEMORY_PATH)
        if not path.exists():
            return MemoryDocument(), None
        try:
            raw = path.read_bytes()
            document = MemoryDocument.model_validate_json(raw.decode("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("记忆账本文件无效") from exc
        return document, hash_bytes(raw)

    def operation_for(
        self,
        root: Path,
        document: MemoryDocument,
        expected_before_hash: str | None | object = UNSET_EXPECTED_HASH,
    ) -> JournalOperation:
        path = PathGuard.resolve_relative(root, MEMORY_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(
            document.model_dump(mode="json", by_alias=True),
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        return content_operation(
            root, MEMORY_PATH, content, expected_before_hash=expected_before_hash
        )
