"""Outline & chapter-card repositories: read and build transaction operations.

Writes never happen here. operation_for / delete_operation_for produce
JournalOperation entries so changes commit atomically through JournalStore.
"""

from pathlib import Path

from app.domain.outline import (
    parse_card,
    parse_outline,
    serialize_card,
    serialize_outline,
)
from app.domain.text import file_hash, normalized_file_hash
from app.models import (
    ChapterCard,
    ConflictError,
    FileState,
    JournalOperation,
    NotFoundError,
    OutlineDocument,
)
from app.storage.paths import PathGuard
from app.storage.repositories import OUTLINE_CARDS_DIR, OUTLINE_PATH


class OutlineRepository:
    """Read outline.md and build its single-file write operation."""

    def get(self, root: Path) -> OutlineDocument:
        """Return the parsed outline; a missing file yields an empty document."""

        path = PathGuard.resolve_relative(root, OUTLINE_PATH)
        if not path.exists():
            return OutlineDocument(volumes=[])
        try:
            return parse_outline(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("Outline file is invalid") from exc

    def operation_for(self, root: Path, document: OutlineDocument) -> JournalOperation:
        """Build a create/update operation for the whole outline document."""

        return _file_operation(root, OUTLINE_PATH, serialize_outline(document))


class ChapterCardRepository:
    """Read chapter cards and build upsert/delete operations."""

    def get(self, root: Path, chapter_id: str) -> ChapterCard:
        path = PathGuard.resolve_relative(root, card_relative_path(chapter_id))
        if not path.is_file():
            raise NotFoundError("Chapter card not found")
        try:
            return parse_card(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("Chapter card file is invalid") from exc

    def list(self, root: Path) -> list[ChapterCard]:
        """Read every chapter card under 08-大纲/cards, ordered by chapter id."""

        directory = root / OUTLINE_CARDS_DIR
        if not directory.is_dir():
            return []
        cards: list[ChapterCard] = []
        for path in sorted(directory.glob("*.md")):
            relative = path.relative_to(root).as_posix()
            PathGuard.resolve_relative(root, relative)
            try:
                cards.append(parse_card(path.read_text("utf-8")))
            except (OSError, UnicodeError, ValueError) as exc:
                raise ConflictError("Chapter card file is invalid") from exc
        return sorted(cards, key=lambda card: card.chapter_id)

    def operation_for(self, root: Path, card: ChapterCard) -> JournalOperation:
        """Build a create/update operation for one chapter card."""

        return _file_operation(root, card_relative_path(card.chapter_id), serialize_card(card))

    def delete_operation_for(self, root: Path, chapter_id: str) -> JournalOperation:
        """Build a delete operation; the card must already exist."""

        relative = card_relative_path(chapter_id)
        path = PathGuard.resolve_relative(root, relative)
        if not path.is_file():
            raise NotFoundError("Chapter card not found")
        return JournalOperation(
            op="delete",
            path=relative,
            before_state=FileState.PRESENT,
            after_state=FileState.ABSENT,
            before_hash=file_hash(path),
        )


def card_relative_path(chapter_id: str) -> str:
    """Map a chapter id to its authoritative card path."""

    return f"{OUTLINE_CARDS_DIR}/{chapter_id}.md"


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
