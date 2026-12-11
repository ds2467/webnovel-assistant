"""Pure-logic outline & chapter-card parser, serializer and validator.

The outline (08-大纲/outline.md) is the single authoritative outline document;
each chapter card (08-大纲/cards/{chapterId}.md) plans one chapter. This module
owns the on-disk format contracts and never touches the filesystem.
"""

from app.domain.text import (
    hash_bytes,
    normalize_text,
    serialize_markdown,
    split_frontmatter,
)
from app.models import (
    ChapterCard,
    HealthIssue,
    OutlineChapter,
    OutlineDocument,
    OutlineVolume,
)


OUTLINE_HEADING = "# 大纲"


def parse_outline(text: str) -> OutlineDocument:
    """Parse outline.md into ordered volumes with nested chapter outlines.

    `# ` is the document heading, `## ` opens a volume, `### ` opens a chapter
    outline. Text under a volume heading before its first chapter is the volume
    summary; text under a chapter heading is that chapter's summary.
    """

    volumes: list[OutlineVolume] = []
    current_volume: OutlineVolume | None = None
    current_chapter: OutlineChapter | None = None
    buffer: list[str] = []

    def flush() -> None:
        nonlocal buffer
        block = "\n".join(buffer).strip("\n")
        if current_chapter is not None:
            current_chapter.summary = block
        elif current_volume is not None:
            current_volume.summary = block
        buffer = []

    for line in normalize_text(text).split("\n"):
        if line.startswith("### "):
            flush()
            if current_volume is None:
                raise ValueError("Chapter outline must belong to a volume")
            current_chapter = OutlineChapter(title=line[4:].strip())
            current_volume.chapters.append(current_chapter)
        elif line.startswith("## "):
            flush()
            current_volume = OutlineVolume(title=line[3:].strip())
            volumes.append(current_volume)
            current_chapter = None
        elif line.startswith("# "):
            flush()
        else:
            buffer.append(line)
    flush()
    return OutlineDocument(volumes=volumes)


def serialize_outline(document: OutlineDocument) -> str:
    """Serialize the outline back to the canonical outline.md format."""

    lines = [OUTLINE_HEADING, ""]
    for volume in document.volumes:
        lines.append(f"## {volume.title}")
        lines.append("")
        _append_block(lines, volume.summary)
        for chapter in volume.chapters:
            lines.append(f"### {chapter.title}")
            lines.append("")
            _append_block(lines, chapter.summary)
    return "\n".join(lines).rstrip("\n") + "\n"


def validate_outline(document: OutlineDocument) -> list[HealthIssue]:
    """Return unambiguous outline health issues (duplicate volume titles)."""

    issues: list[HealthIssue] = []
    seen: set[str] = set()
    for volume in document.volumes:
        if volume.title in seen:
            issues.append(
                HealthIssue(
                    severity="warning",
                    code="DUPLICATE_VOLUME_TITLE",
                    message=f"重复的卷标题: {volume.title}",
                )
            )
        seen.add(volume.title)
    return issues


def outline_source_hash(text: str) -> str:
    """Hash the complete normalized outline content."""

    return hash_bytes(normalize_text(text).encode("utf-8"))


def serialize_card(card: ChapterCard) -> str:
    """Serialize a chapter card to frontmatter (fields) + body (summary)."""

    metadata = card.model_dump(mode="json", by_alias=True, exclude={"summary"})
    return serialize_markdown(metadata, card.summary)


def parse_card(text: str) -> ChapterCard:
    """Parse a chapter card file; the body becomes the card summary."""

    document = split_frontmatter(normalize_text(text))
    payload = {**document.metadata, "summary": document.body.strip("\n")}
    return ChapterCard.model_validate(payload)


def validate_card_refs(card: ChapterCard, known_refs: set[str]) -> list[HealthIssue]:
    """Flag character/location refs that do not resolve to a bible entry id."""

    issues: list[HealthIssue] = []
    for ref in list(card.characters) + list(card.location):
        if ref not in known_refs:
            issues.append(
                HealthIssue(
                    severity="error",
                    code="BROKEN_CARD_REF",
                    message=f"章卡 {card.chapter_id} 引用了不存在的设定条目 {ref}",
                    entry_id=card.chapter_id,
                )
            )
    return issues


def _append_block(lines: list[str], text: str) -> None:
    stripped = text.strip("\n")
    if stripped.strip():
        lines.append(stripped)
        lines.append("")
