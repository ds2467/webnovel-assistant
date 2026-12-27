"""Pure-logic bible parser, serializer, validator and derivative renderer.

The bible (圣经.md) is the single source of truth for the setting domain. This
module owns the on-disk format contract and produces read-only derivative
content; it never touches the filesystem (see storage/bible_repository.py).
"""

from datetime import datetime, timezone
import re

import yaml

from app.domain.text import hash_bytes, normalize_text, serialize_markdown
from app.models import (
    BibleDocument,
    HealthIssue,
    SettingEntry,
    SettingEntryType,
)


BIBLE_HEADING = "# 作品圣经"
SETTING_FENCE = "```setting"
_CLOSING_FENCE = "```"
_ENTRY_HEADING = re.compile(r"## s-[0-9a-zA-Z_-]+ \| [a-z_]+ \| .+")


def _is_entry_heading(line: str) -> bool:
    return _ENTRY_HEADING.fullmatch(line.strip()) is not None


def _escape_body(body: str) -> str:
    return "\n".join(
        f"\\{line}" if _is_entry_heading(line) else line
        for line in body.split("\n")
    )


def _unescape_body_line(line: str) -> str:
    stripped = line.strip()
    if stripped.startswith("\\") and _is_entry_heading(stripped[1:]):
        slash = line.index("\\")
        return line[:slash] + line[slash + 1:]
    return line


def parse_bible(text: str) -> BibleDocument:
    """Parse 圣经.md into an ordered list of setting entries.

    Raises ValueError for malformed structure or fields that fail the contract.
    """

    lines = normalize_text(text).split("\n")
    entries: list[SettingEntry] = []
    index = 0
    total = len(lines)
    while index < total:
        if not lines[index].strip().startswith("## "):
            index += 1
            continue
        entry, index = _parse_entry(lines, index)
        entries.append(entry)
    return BibleDocument(entries=entries)


def serialize_bible(document: BibleDocument) -> str:
    """Serialize entries back to the canonical 圣经.md format."""

    blocks = [f"{BIBLE_HEADING}\n"]
    for entry in document.entries:
        blocks.append(_serialize_entry(entry))
    return "\n".join(blocks).rstrip("\n") + "\n"


def validate_bible(document: BibleDocument) -> list[HealthIssue]:
    """Return unambiguous health issues: duplicate ids, heading mismatch, broken refs."""

    issues: list[HealthIssue] = []
    seen: set[str] = set()
    for entry in document.entries:
        if entry.id in seen:
            issues.append(
                HealthIssue(
                    severity="error",
                    code="DUPLICATE_ENTRY_ID",
                    message=f"重复的设定条目 id: {entry.id}",
                    entry_id=entry.id,
                )
            )
        seen.add(entry.id)
        if entry.heading_id and entry.heading_id != entry.id:
            issues.append(
                HealthIssue(
                    severity="error",
                    code="HEADING_ID_MISMATCH",
                    message=f"标题 id {entry.heading_id} 与块内 id {entry.id} 不一致",
                    entry_id=entry.id,
                )
            )
        if entry.heading_name and entry.heading_name != entry.name:
            issues.append(
                HealthIssue(
                    severity="warning",
                    code="HEADING_NAME_MISMATCH",
                    message=f"条目标题名称与块内 name 不一致: {entry.id}",
                    entry_id=entry.id,
                )
            )
    for entry in document.entries:
        for ref in entry.refs:
            if ref not in seen:
                issues.append(
                    HealthIssue(
                        severity="error",
                        code="BROKEN_REF",
                        message=f"条目 {entry.id} 引用了不存在的条目 {ref}",
                        entry_id=entry.id,
                    )
                )
    return issues


def bible_source_hash(text: str) -> str:
    """Hash the complete normalized bible content used for derivative sourceHash."""

    return hash_bytes(normalize_text(text).encode("utf-8"))


def render_derivative(
    document: BibleDocument,
    kind: SettingEntryType | str,
) -> str:
    """Render one read-only derivative (or the aggregated bible.md) with metadata header."""

    source = bible_source_hash(serialize_bible(document))
    if kind == "bible":
        selected = list(document.entries)
        derivative_kind = "bible"
    else:
        entry_type = kind if isinstance(kind, SettingEntryType) else SettingEntryType(kind)
        selected = [entry for entry in document.entries if entry.type == entry_type]
        derivative_kind = entry_type.value
    metadata = {
        "generatedAt": _now_iso(),
        "sourceHash": source,
        "derivativeKind": derivative_kind,
    }
    return serialize_markdown(metadata, _render_entries(selected))


def render_name_dict(document: BibleDocument) -> dict:
    """Build the authoritative name dictionary content from all entry names and aliases."""

    return {
        "entries": [
            {
                "id": entry.id,
                "type": entry.type.value,
                "name": entry.name,
                "aliases": list(entry.aliases),
            }
            for entry in document.entries
        ]
    }


def _parse_entry(lines: list[str], start: int) -> tuple[SettingEntry, int]:
    heading = lines[start].strip()[3:].strip()
    parts = [part.strip() for part in heading.split("|")]
    if len(parts) < 3:
        raise ValueError("Entry heading must be '## id | type | name'")
    heading_id, heading_type, heading_name = parts[0], parts[1], parts[2]
    index = start + 1
    total = len(lines)
    while index < total and lines[index].strip() != SETTING_FENCE:
        if lines[index].strip().startswith("## "):
            raise ValueError(f"Entry {heading_id} is missing a setting block")
        index += 1
    if index >= total:
        raise ValueError(f"Entry {heading_id} is missing a setting block")
    index += 1
    yaml_lines: list[str] = []
    while index < total and lines[index].strip() != _CLOSING_FENCE:
        yaml_lines.append(lines[index])
        index += 1
    if index >= total:
        raise ValueError(f"Setting block for {heading_id} is not closed")
    index += 1
    body_lines: list[str] = []
    while index < total and not _is_entry_heading(lines[index]):
        body_lines.append(_unescape_body_line(lines[index]))
        index += 1
    body = "\n".join(body_lines).strip("\n")
    try:
        payload = yaml.safe_load("\n".join(yaml_lines)) or {}
        entry = SettingEntry.model_validate(payload)
    except (yaml.YAMLError, ValueError) as exc:
        raise ValueError(f"Invalid setting block for {heading_id}: {exc}") from exc
    if entry.type.value != heading_type:
        raise ValueError(
            f"Entry {heading_id} heading type '{heading_type}' does not match "
            f"setting type '{entry.type.value}'"
        )
    entry.heading_id = heading_id
    entry.heading_name = heading_name
    entry.body = body
    return entry, index


def _serialize_entry(entry: SettingEntry) -> str:
    data = entry.model_dump(mode="json", by_alias=True, exclude={"heading_id", "heading_name", "body"})
    yaml_text = yaml.safe_dump(
        data,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    ).rstrip("\n")
    heading = f"## {entry.id} | {entry.type.value} | {entry.name}"
    body = _escape_body(entry.body.strip("\n"))
    return f"{heading}\n\n{SETTING_FENCE}\n{yaml_text}\n{_CLOSING_FENCE}\n\n{body}\n"


def _render_entries(entries: list[SettingEntry]) -> str:
    if not entries:
        return "_暂无设定条目。_\n"
    sections: list[str] = []
    for entry in entries:
        lines = [f"## {entry.name}（{entry.id}）", ""]
        if entry.aliases:
            lines.append(f"- 别名：{', '.join(entry.aliases)}")
        for key, value in entry.fields.items():
            lines.append(f"- {key}：{value}")
        if entry.refs:
            lines.append(f"- 引用：{', '.join(entry.refs)}")
        if entry.body.strip():
            lines.append("")
            lines.append(entry.body.strip())
        sections.append("\n".join(lines))
    return "\n\n".join(sections) + "\n"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
