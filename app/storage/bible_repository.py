"""Bible repository: read the single source of truth and build derivative ops.

Writes never happen here. operations_for produces JournalOperation entries so the
bible and every read-only derivative commit atomically through JournalStore.
"""

import json
from pathlib import Path

from app.domain.bible import (
    parse_bible,
    render_derivative,
    render_name_dict,
    serialize_bible,
)
from app.domain.text import file_hash, normalized_file_hash
from app.models import (
    BibleDocument,
    ConflictError,
    FileState,
    JournalOperation,
)
from app.storage.paths import PathGuard
from app.storage.repositories import (
    BIBLE_PATH,
    DERIVATIVE_PATHS,
    NAME_DICT_PATH,
)


class BibleRepository:
    """Read 圣经.md and assemble the bible + all derivative write operations."""

    def get(self, root: Path) -> BibleDocument:
        """Return the parsed bible; a missing file yields an empty document."""

        path = PathGuard.resolve_relative(root, BIBLE_PATH)
        if not path.exists():
            return BibleDocument(entries=[])
        try:
            return parse_bible(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("Bible file is invalid") from exc

    def operations_for(self, root: Path, document: BibleDocument) -> list[JournalOperation]:
        """Build the bible op plus one op per derivative and the name dictionary."""

        operations = [_file_operation(root, BIBLE_PATH, serialize_bible(document))]
        for kind, relative in DERIVATIVE_PATHS.items():
            operations.append(_file_operation(root, relative, render_derivative(document, kind)))
        name_dict = json.dumps(render_name_dict(document), ensure_ascii=False, indent=2) + "\n"
        operations.append(_file_operation(root, NAME_DICT_PATH, name_dict))
        return operations


def _file_operation(root: Path, relative: str, content: str) -> JournalOperation:
    """Build a create/update operation mirroring ChapterRepository.operation_for."""

    path = PathGuard.resolve_relative(root, relative)
    before_state = FileState.PRESENT if path.is_file() else FileState.ABSENT
    return JournalOperation(
        op="update" if before_state == FileState.PRESENT else "create",
        path=relative,
        before_state=before_state,
        after_state=FileState.PRESENT,
        before_hash=file_hash(path) if before_state == FileState.PRESENT else None,
        after_content=content,
        after_hash=normalized_file_hash(content),
    )
