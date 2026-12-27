"""Shared constructors for complete journal file operations."""

from pathlib import Path

from app.domain.text import file_hash, normalized_file_hash
from app.models import FileState, JournalOperation, NotFoundError
from app.storage.paths import PathGuard


class _Unset:
    """Sentinel: capture the baseline hash from disk when the operation is built."""


UNSET_EXPECTED_HASH = _Unset()


def content_operation(
    root: Path,
    relative_path: str,
    content: str,
    expected_before_hash: str | None | _Unset = UNSET_EXPECTED_HASH,
) -> JournalOperation:
    """Build a create/update operation from the current authorized file state.

    Pass ``expected_before_hash`` with the hash captured when the business
    layer read the document (``None`` means "the file must still be absent").
    The journal then compares the live file against that read-time baseline,
    so a concurrent writer that lands between the read and the operation build
    surfaces as a conflict instead of being silently overwritten.
    """

    path = PathGuard.resolve_relative(root, relative_path)
    if expected_before_hash is UNSET_EXPECTED_HASH:
        before_state = FileState.PRESENT if path.is_file() else FileState.ABSENT
        before_hash = file_hash(path) if before_state == FileState.PRESENT else None
    elif expected_before_hash is None:
        before_state = FileState.ABSENT
        before_hash = None
    else:
        before_state = FileState.PRESENT
        before_hash = expected_before_hash
    return JournalOperation(
        op="update" if before_state == FileState.PRESENT else "create",
        path=relative_path,
        before_state=before_state,
        after_state=FileState.PRESENT,
        before_hash=before_hash,
        after_content=content,
        after_hash=normalized_file_hash(content),
    )


def delete_operation(
    root: Path, relative_path: str, expected_before_hash: str | None = None
) -> JournalOperation:
    """Build a delete operation pinned to the caller's read-time baseline."""

    path = PathGuard.resolve_relative(root, relative_path)
    if not path.is_file():
        raise NotFoundError("File to delete was not found")
    before_hash = (
        file_hash(path) if expected_before_hash is None else expected_before_hash
    )
    return JournalOperation(
        op="delete",
        path=relative_path,
        before_state=FileState.PRESENT,
        after_state=FileState.ABSENT,
        before_hash=before_hash,
    )