"""Bounded context and prompt for P2-17 AI consistency review.

The deterministic rule check stays in ``app.domain.consistency``. This module
only prepares a visible, bounded snapshot (settings, cards, foreshadows,
summaries, deterministic findings and saved chapter text) and renders an
advisory prompt asking the model for suspicious points. Nothing is rewritten
or persisted by this module.
"""

from __future__ import annotations

from app.domain.context import estimate_tokens, reference_blocks
from app.models import (
    ChapterCard,
    ChapterRecord,
    ConsistencyIssue,
    ContextBlock,
    ContextPreview,
    ForeshadowEntry,
    SettingEntry,
    SettingEntryType,
    SummaryDocument,
)

MAX_BODY_CHARS = 5000
MAX_BOOK_CHAPTERS = 10
MAX_BOOK_CHAPTER_CHARS = 600
MAX_SETTINGS_CHARS = 1800
MAX_CARDS_CHARS = 1200
MAX_FORESHADOWS_CHARS = 1200
MAX_SUMMARIES_CHARS = 800
MAX_RULES_CHARS = 800
MAX_TOTAL_CHARS = 13000
MAX_FIELD_CHARS = 300
MAX_FINDINGS = 8

SETTING_TYPE_LABELS: dict[str, str] = {
    SettingEntryType.WORLDVIEW.value: "世界观",
    SettingEntryType.STORYLINE.value: "主线",
    SettingEntryType.ENDING.value: "结局",
    SettingEntryType.CHARACTER.value: "人物",
    SettingEntryType.RELATIONSHIP.value: "关系",
    SettingEntryType.TIMELINE.value: "时间线",
    SettingEntryType.RULE.value: "规则",
}


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def _type_label(value: object) -> str:
    raw = getattr(value, "value", value)
    return SETTING_TYPE_LABELS.get(str(raw), "设定")


def _setting_line(entry: SettingEntry) -> str:
    detail = (entry.body or "").strip()
    if not detail and entry.fields:
        detail = "；".join(f"{key}：{value}" for key, value in entry.fields.items() if str(value).strip())
    head = f"{_type_label(entry.type)}·{entry.name}"
    return f"{head}：{_clip(detail, 120)}" if detail else head


def _card_line(card: ChapterCard, title: str) -> str:
    parts = [f"章卡·{title}"]
    if card.goal:
        parts.append(f"目标：{_clip(card.goal, 100)}")
    if card.conflict:
        parts.append(f"冲突：{_clip(card.conflict, 100)}")
    if card.summary:
        parts.append(f"要点：{_clip(card.summary, 150)}")
    return "；".join(parts)


def _foreshadow_line(entry: ForeshadowEntry) -> str:
    parts = [
        f"{entry.id}·{entry.type}（{entry.status}，{entry.importance}）",
        f"埋点：{entry.planted_chapter_id}「{_clip(entry.planted_excerpt, 80)}」",
    ]
    if entry.resolved_chapter_id:
        parts.append(f"回收：{entry.resolved_chapter_id}")
    if entry.entity_refs:
        parts.append(f"关联：{'、'.join(entry.entity_refs[:8])}")
    if entry.expected_volume:
        start = entry.expected_chapter_start or "?"
        end = entry.expected_chapter_end or "?"
        parts.append(f"预期：{entry.expected_volume} 第{start}-{end}章")
    if entry.notes:
        parts.append(f"备注：{_clip(entry.notes, 80)}")
    return "；".join(parts)


def _summary_lines(summaries: SummaryDocument, selected_ids: set[str]) -> list[str]:
    lines: list[str] = []
    for item in summaries.items.values():
        if item.kind != "chapter" or item.parent_id not in selected_ids:
            continue
        lines.append(f"{item.parent_id}：{_clip(item.text, 160)}")
    return lines


def scope_records(
    chapters: list[ChapterRecord], focus_chapter_id: str | None
) -> list[ChapterRecord]:
    """Return the chapters whose saved text is in scope, bounded for full-book calls."""

    ordered = sorted(
        chapters, key=lambda record: (record.metadata.volume, record.metadata.order, record.metadata.id)
    )
    if focus_chapter_id:
        return [record for record in ordered if record.metadata.id == focus_chapter_id]
    return ordered[:MAX_BOOK_CHAPTERS]


def _rule_findings_block(rule_issues: list[ConsistencyIssue]) -> ContextBlock:
    """Render deterministic rule findings for comparison by the AI reviewer."""

    lines = [
        f"{issue.severity} · {issue.code}：{issue.message}"
        + (f"（{issue.chapter_id}）" if issue.chapter_id else "")
        + (f" 摘录：{_clip(issue.quote, 80)}" if issue.quote else "")
        for issue in rule_issues[:30]
    ]
    return ContextBlock(
        key="rule_findings",
        label="规则检查结果（已发现，供对照避免重复）",
        text=_clip("\n".join(lines), MAX_RULES_CHARS),
        chars=0,
    )


def _manuscript_blocks(
    selected: list[ChapterRecord], focus_chapter_id: str | None
) -> list[ContextBlock]:
    """Build saved-manuscript excerpts for the selected review scope."""

    blocks: list[ContextBlock] = []
    for record in selected:
        body = (record.body or "").strip()
        if focus_chapter_id:
            label = "本章正文（已保存版本，待复核）"
            key = "manuscript_body"
            text = _clip(body, MAX_BODY_CHARS) if body else "（本章暂无正文）"
        else:
            label = f"第{record.metadata.order}章《{record.metadata.title}》（{record.metadata.id}，正文节选）"
            key = f"chapter_{record.metadata.id}"
            text = _clip(body, MAX_BOOK_CHAPTER_CHARS) if body else "（本章暂无正文）"
        blocks.append(ContextBlock(key=key, label=label, text=text, chars=0))
    return blocks


def _consistency_preview(
    blocks: list[ContextBlock], selected: list[ChapterRecord]
) -> ContextPreview:
    """Apply the global budget and derive manuscript/token metadata."""

    total = 0
    kept: list[ContextBlock] = []
    for block in blocks:
        block.chars = len(block.text)
        if total + block.chars > MAX_TOTAL_CHARS:
            continue
        kept.append(block)
        total += block.chars
    manuscript_keys = {"manuscript_body"} | {f"chapter_{record.metadata.id}" for record in selected}
    contains_manuscript = any(
        block.key in manuscript_keys and bool(block.text.strip()) and "暂无正文" not in block.text
        for block in kept
    )
    return ContextPreview(
        blocks=kept,
        totalChars=total,
        estimatedPromptTokens=sum(estimate_tokens(block.text) for block in kept),
        containsManuscript=contains_manuscript,
        styleSourceHash="",
    )


def assemble_consistency_context(
    *,
    chapters: list[ChapterRecord],
    cards: list[ChapterCard],
    settings: list[SettingEntry],
    foreshadows: list[ForeshadowEntry],
    summaries: SummaryDocument,
    focus_chapter_id: str | None = None,
    rule_issues: list[ConsistencyIssue] | None = None,
    memo: str = "",
    character_library: str = "",
    glossary: str = "",
    memory_recall: list[str] | None = None,
) -> ContextPreview:
    """Build a bounded snapshot; includes saved manuscript excerpts in scope."""

    selected = scope_records(chapters, focus_chapter_id)
    selected_ids = {record.metadata.id for record in selected}
    chapter_titles = {record.metadata.id: record.metadata.title for record in chapters}
    blocks: list[ContextBlock] = []

    if focus_chapter_id and selected:
        scope_text = (
            f"单章一致性复核：《{selected[0].metadata.title}》"
            f"（{selected[0].metadata.id}，{len(selected[0].body or '')} 字）"
        )
    else:
        scope_text = (
            f"全书一致性复核：纳入 {len(selected)} 章"
            f"（最多 {MAX_BOOK_CHAPTERS} 章，按卷/序号取前）"
        )
    blocks.append(ContextBlock(key="task", label="复核范围", text=_clip(scope_text, MAX_FIELD_CHARS), chars=0))

    if rule_issues:
        blocks.append(_rule_findings_block(rule_issues))

    if settings:
        blocks.append(ContextBlock(
            key="settings",
            label="设定圣经",
            text=_clip("\n".join(_setting_line(entry) for entry in settings[:40]), MAX_SETTINGS_CHARS),
            chars=0,
        ))

    scoped_cards = [
        card for card in cards
        if card.chapter_id in selected_ids
    ][:MAX_BOOK_CHAPTERS]
    if scoped_cards:
        lines = [
            _card_line(card, chapter_titles.get(card.chapter_id, card.chapter_id))
            for card in scoped_cards
        ]
        blocks.append(ContextBlock(
            key="cards",
            label="章卡",
            text=_clip("\n".join(lines), MAX_CARDS_CHARS),
            chars=0,
        ))

    scoped_foreshadows = [
        entry for entry in foreshadows
        if not focus_chapter_id
        or entry.planted_chapter_id in selected_ids
        or entry.resolved_chapter_id in selected_ids
    ][:30]
    if scoped_foreshadows:
        blocks.append(ContextBlock(
            key="foreshadows",
            label="伏笔台账",
            text=_clip("\n".join(_foreshadow_line(entry) for entry in scoped_foreshadows), MAX_FORESHADOWS_CHARS),
            chars=0,
        ))

    summary_lines = _summary_lines(summaries, selected_ids)
    if summary_lines:
        blocks.append(ContextBlock(
            key="summaries",
            label="章节摘要",
            text=_clip("\n".join(summary_lines[:8]), MAX_SUMMARIES_CHARS),
            chars=0,
        ))
    if memory_recall:
        blocks.append(ContextBlock(
            key="memory_recall",
            label="相关记忆（自动召回）",
            text=_clip("；".join(memory_recall[:5]), MAX_SUMMARIES_CHARS),
            chars=0,
        ))

    blocks.extend(reference_blocks(
        memo=memo, character_library=character_library, glossary=glossary, limit=1000,
    ))

    blocks.extend(_manuscript_blocks(selected, focus_chapter_id))
    return _consistency_preview(blocks, selected)


def build_consistency_review_messages(preview: ContextPreview, focus: str = "") -> list[dict]:
    """Render the snapshot into a strict-JSON advisory consistency prompt."""

    system = (
        "你是网文一致性复核助手。请对照设定圣经、章卡、伏笔台账、章节摘要与已列出的规则检查结果，"
        "复核正文中跨设定、跨章节的语义矛盾或可疑点。只列出可疑点，不判定对错，不改写正文，"
        "不要编造正文中不存在的摘录。只输出 JSON，不要解释。"
        '格式：{"findings":[{"category":"设定冲突|人物|时间线|伏笔|逻辑|前后衔接",'
        '"chapterId":"对应章节 id（如 c-1）","excerpt":"正文原句摘录",'
        '"reason":"为何可疑","suggestion":"建议核对方向","source":"涉及的设定/章卡/伏笔/摘要条目名"}]}。'
        '没有可疑点时输出 {"findings":[]}。最多 8 条。'
    )
    parts: list[str] = []
    if focus.strip():
        parts.append(f"复核侧重：{focus.strip()}")
    parts.append("以下是复核上下文（正文为已保存版本的节选）：")
    for block in preview.blocks:
        parts.append(f"【{block.label}】\n{block.text}")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(parts)},
    ]