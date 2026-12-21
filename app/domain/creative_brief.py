"""Shared creative brief helpers: structured fields and selected knowledge cards.

The frontend collects a rich, reusable creative brief (template + genre/style /
premise / core directives / notes) and an explicit selection of local
knowledge cards. This module renders the brief into the instruction text the
existing prompts already understand, and appends only the selected cards to a
bounded ``ContextPreview`` so every character sent is still visible to the
author before generation.
"""

from __future__ import annotations

from typing import Any, Iterable

from app.domain.context import estimate_tokens
from app.models import ContextBlock, ContextPreview, KnowledgeCard

MAX_BRIEF_CHARS = 12_000
MAX_KNOWLEDGE_CARDS = 10
MAX_KNOWLEDGE_CHARS = 4_000
MAX_CARD_CHARS = 1_200

_BRIEF_FIELDS = (
    ("genre", "小说类型"),
    ("style", "小说风格"),
    ("premise", "作品简介 / 核心想法"),
    ("core_directive_1", "核心指令一"),
    ("core_directive_2", "核心指令二"),
    ("extra_notes", "补充信息"),
)


def _text(payload: Any, name: str) -> str:
    value = getattr(payload, name, "")
    return value.strip() if isinstance(value, str) else ""


def compose_brief_instruction(payload: Any) -> str:
    """Combine template, structured brief and free-form instruction.

    Backward compatible: when the caller only supplied ``instruction`` the
    exact stripped string is returned, so existing prompts and tests remain
    unchanged.
    """

    template_title = _text(payload, "template_title")
    template_content = _text(payload, "template_content")
    instruction = _text(payload, "instruction")

    structured: list[str] = []
    for field, label in _BRIEF_FIELDS:
        value = _text(payload, field)
        if value:
            structured.append(f"{label}：{value}")

    if not template_content and not structured:
        return instruction[:MAX_BRIEF_CHARS]

    parts: list[str] = []
    if template_content:
        title = f"《{template_title}》" if template_title else ""
        parts.append(f"请参考提示词模板{title}：\n{template_content}")
    if instruction:
        parts.append(f"作者补充要求：{instruction}")
    if structured:
        parts.append("\n".join(structured))
    return "\n\n".join(parts)[:MAX_BRIEF_CHARS]


def compose_prompt_instruction(
    instruction: str,
    template_title: str = "",
    template_content: str = "",
) -> str:
    """Combine an optional prompt template with a free-form instruction.

    Used by the in-project AI tools (draft / continue / review / deflavor /
    selection rewrite). Backward compatible: without a template the stripped
    instruction is returned unchanged so existing prompts stay byte-identical.
    """

    title = (template_title or "").strip()
    content = (template_content or "").strip()
    text = (instruction or "").strip()
    if not content:
        return text[:MAX_BRIEF_CHARS]
    heading = f"《{title}》" if title else ""
    parts = [f"请参考提示词模板{heading}：\n{content}"]
    if text:
        parts.append(f"作者补充要求：{text}")
    return "\n\n".join(parts)[:MAX_BRIEF_CHARS]


def select_knowledge_cards(
    library: Any, card_ids: Iterable[str] | None
) -> list[KnowledgeCard]:
    """Resolve selected ids against the local library, preserving order."""

    if library is None or not card_ids:
        return []
    wanted: list[str] = []
    for raw in card_ids:
        card_id = str(raw).strip()
        if card_id and card_id not in wanted:
            wanted.append(card_id)
    if not wanted:
        return []
    try:
        index = {card.id: card for card in library.list_knowledge_cards()}
    except Exception:  # pragma: no cover - a broken library never blocks preview
        return []
    return [index[card_id] for card_id in wanted if card_id in index][:MAX_KNOWLEDGE_CARDS]


def select_reference_entries(entries: Iterable[Any], entry_ids: Iterable[str] | None) -> list[Any]:
    """Keep all entries for legacy ``None``; otherwise keep the selected ids only."""

    items = list(entries)
    if entry_ids is None:
        return items
    wanted = {str(raw).strip() for raw in entry_ids if str(raw).strip()}
    selected: list[Any] = []
    for index, entry in enumerate(items):
        key = (getattr(entry, "id", "") or "").strip() or f"idx-{index}"
        if key in wanted and entry not in selected:
            selected.append(entry)
    return selected


def append_knowledge_cards(
    preview: ContextPreview, cards: list[KnowledgeCard]
) -> ContextPreview:
    """Append selected knowledge cards as their own visible context block."""

    if not cards:
        return preview
    lines: list[str] = []
    used = 0
    for card in cards[:MAX_KNOWLEDGE_CARDS]:
        title = card.title.strip() or "未命名知识卡"
        tag = card.tag.strip()
        head = f"知识卡·{title}" + (f"（{tag}）" if tag else "")
        content = card.content.strip()
        if len(content) > MAX_CARD_CHARS:
            content = content[:MAX_CARD_CHARS] + "…"
        entry = f"{head}：{content}" if content else head
        if used + len(entry) > MAX_KNOWLEDGE_CHARS and lines:
            break
        lines.append(entry)
        used += len(entry)
    if not lines:
        return preview
    text = "\n".join(lines)[:MAX_KNOWLEDGE_CHARS]
    blocks = [
        block.model_copy() for block in preview.blocks if block.key != "knowledge_cards"
    ]
    blocks.append(ContextBlock(
        key="knowledge_cards", label="关联知识卡", text=text, chars=len(text),
    ))
    return preview.model_copy(update={
        "blocks": blocks,
        "totalChars": sum(block.chars for block in blocks),
        "estimatedPromptTokens": estimate_tokens("".join(block.text for block in blocks)),
    })


def brief_preview_with_cards(
    preview: ContextPreview, payload: Any, library: Any
) -> ContextPreview:
    cards = select_knowledge_cards(library, getattr(payload, "knowledge_card_ids", []))
    return append_knowledge_cards(preview, cards)