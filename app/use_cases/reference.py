"""Load the three author reference sources into bounded AI context blocks.

角色库 / 词条库 are views over the single-source bible; 备忘录 is its own file.
The rendered text is clipped per block by the context assemblers.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.models import SettingEntry, SettingEntryType
from app.storage.bible_repository import BibleRepository
from app.storage.memo_repository import MemoRepository


MAX_ENTRY_CHARS = 600
MAX_ENTRIES = 30


@dataclass(frozen=True)
class ReferenceMaterials:
    memo: str = ""
    character_library: str = ""
    glossary: str = ""


def render_entry(entry: SettingEntry) -> str:
    lines = [f"- {entry.name}"]
    if entry.aliases:
        lines.append(f"（别名：{'、'.join(entry.aliases)}）")
    for key, value in entry.fields.items():
        if value:
            lines.append(f"；{key}：{value}")
    body = (entry.body or "").strip()
    if body:
        lines.append(f"：{body}")
    text = "".join(lines)
    return text if len(text) <= MAX_ENTRY_CHARS else text[:MAX_ENTRY_CHARS] + "…"


def render_character_library(entries: list[SettingEntry]) -> str:
    picked = [entry for entry in entries if entry.type == SettingEntryType.CHARACTER]
    return "\n".join(render_entry(entry) for entry in picked[:MAX_ENTRIES])


def render_glossary(entries: list[SettingEntry]) -> str:
    picked = [entry for entry in entries if entry.type != SettingEntryType.CHARACTER]
    return "\n".join(render_entry(entry) for entry in picked[:MAX_ENTRIES])


def load_reference_materials(root: Path) -> ReferenceMaterials:
    memo = MemoRepository().read(root).content.strip()
    entries = BibleRepository().get(root).entries
    return ReferenceMaterials(
        memo=memo,
        character_library=render_character_library(entries),
        glossary=render_glossary(entries),
    )


def reference_kwargs(root: Path) -> dict[str, str]:
    materials = load_reference_materials(root)
    return {
        "memo": materials.memo,
        "character_library": materials.character_library,
        "glossary": materials.glossary,
    }