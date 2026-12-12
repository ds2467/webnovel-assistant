"""Pure Markdown-table serialization and reminder rules for foreshadowing."""

import html
import re

from app.domain.text import normalize_text
from app.models import ChapterRecord, ForeshadowEntry


LEDGER_HEADERS = [
    "id", "type", "埋点章节id", "埋点摘录", "关联实体", "预计回收卷",
    "预计回收章区间", "重要性", "状态", "回收章节id", "备注",
]
EXPECTED_RANGE_PATTERN = re.compile(r"^([1-9][0-9]*)-([1-9][0-9]*)$")


def serialize_ledger(entries: list[ForeshadowEntry]) -> str:
    """Serialize the complete ledger with escaped, reversible Markdown cells."""

    lines = [
        "# 伏笔台账",
        "",
        "| " + " | ".join(LEDGER_HEADERS) + " |",
        "| " + " | ".join("---" for _ in LEDGER_HEADERS) + " |",
    ]
    for entry in entries:
        expected_range = _format_range(entry)
        cells = [
            entry.id, entry.type, entry.planted_chapter_id, entry.planted_excerpt,
            ",".join(entry.entity_refs), entry.expected_volume, expected_range,
            entry.importance, entry.status, entry.resolved_chapter_id or "", entry.notes,
        ]
        lines.append("| " + " | ".join(_encode_cell(cell) for cell in cells) + " |")
    return "\n".join(lines) + "\n"


def parse_ledger(markdown: str) -> list[ForeshadowEntry]:
    """Parse and strictly validate every authoritative ledger row."""

    rows = [line.strip() for line in normalize_text(markdown).splitlines() if line.strip().startswith("|")]
    if not rows:
        if normalize_text(markdown).strip() in ("", "# 伏笔台账"):
            return []
        raise ValueError("Invalid foreshadow ledger")
    if _cells(rows[0]) != LEDGER_HEADERS or len(rows) < 2:
        raise ValueError("Invalid foreshadow ledger header")
    if _cells(rows[1]) != ["---"] * len(LEDGER_HEADERS):
        raise ValueError("Invalid foreshadow ledger separator")
    entries = [_parse_row(row) for row in rows[2:]]
    ids = [entry.id for entry in entries]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate foreshadow ID")
    return entries


def planted_paragraph(body: str, excerpt: str) -> int | None:
    """Locate the zero-based paragraph containing the exact normalized excerpt."""

    for index, paragraph in enumerate(normalize_text(body).split("\n\n")):
        if excerpt in paragraph:
            return index
    return None


def is_due(entry: ForeshadowEntry, current: ChapterRecord, volumes: list[str]) -> bool:
    """Flag unresolved rows when their expected volume/start chapter is reached."""

    if entry.status != "未回收" or not entry.expected_volume:
        return False
    if entry.expected_volume not in volumes or current.metadata.volume not in volumes:
        return False
    expected_index = volumes.index(entry.expected_volume)
    current_index = volumes.index(current.metadata.volume)
    if expected_index != current_index:
        return expected_index < current_index
    return entry.expected_chapter_start is None or current.metadata.order >= entry.expected_chapter_start


def _parse_row(row: str) -> ForeshadowEntry:
    cells = _cells(row)
    if len(cells) != len(LEDGER_HEADERS):
        raise ValueError("Invalid foreshadow ledger column count")
    start, end = _parse_range(cells[6])
    return ForeshadowEntry(
        id=cells[0], type=cells[1], planted_chapter_id=cells[2], planted_excerpt=cells[3],
        entity_refs=[value for value in cells[4].split(",") if value],
        expected_volume=cells[5], expected_chapter_start=start, expected_chapter_end=end,
        importance=cells[7], status=cells[8], resolved_chapter_id=cells[9] or None,
        notes=cells[10],
    )


def _cells(row: str) -> list[str]:
    if not row.startswith("|") or not row.endswith("|"):
        raise ValueError("Invalid foreshadow table row")
    return [html.unescape(cell.strip().replace("<br>", "\n")) for cell in row[1:-1].split("|")]


def _encode_cell(value: str) -> str:
    escaped = html.escape(normalize_text(value), quote=False).replace("|", "&#124;")
    return escaped.replace("\n", "<br>")


def _format_range(entry: ForeshadowEntry) -> str:
    if entry.expected_chapter_start is None:
        return ""
    return f"{entry.expected_chapter_start}-{entry.expected_chapter_end}"


def _parse_range(value: str) -> tuple[int | None, int | None]:
    if not value:
        return None, None
    match = EXPECTED_RANGE_PATTERN.fullmatch(value)
    if not match:
        raise ValueError("Invalid expected chapter range")
    return int(match.group(1)), int(match.group(2))
