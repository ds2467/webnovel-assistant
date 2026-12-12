"""Shared constructors for complete journal file operations."""

from pathlib import Path

from app.domain.text import file_hash, normalized_file_hash
from app.models import FileState, JournalOperation, NotFoundError
from app.storage.paths import PathGuard


def content_operation(root: Path, relative_path: str, content: str) -> JournalOperation:
    """Build a create/update operation from the current authorized file state."""

    path = PathGuard.resolve_relative(root, relative_path)
    before_state = FileState.PRESENT if path.is_file() else FileState.ABSENT
    return JournalOperation(
        op="update" if before_state == FileState.PRESENT else "create",
        path=relative_path,
        before_state=before_state,
        after_state=FileState.PRESENT,
        before_hash=file_hash(path) if before_state == FileState.PRESENT else None,
        after_content=content,
        after_hash=normalized_file_hash(content),
    )


def delete_operation(root: Path, relative_path: str) -> JournalOperation:
    """Build a delete operation without fabricating a hash for absent files."""

    path = PathGuard.resolve_relative(root, relative_path)
    if not path.is_file():
        raise NotFoundError("File to delete was not found")
    return JournalOperation(
        op="delete",
        path=relative_path,
        before_state=FileState.PRESENT,
        after_state=FileState.ABSENT,
        before_hash=file_hash(path),
    )
