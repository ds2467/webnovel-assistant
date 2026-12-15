"""Deterministic S1 consistency rules over already authorized domain DTOs."""

from datetime import date

from app.domain.foreshadow import planted_paragraph
from app.domain.text import body_hash
from app.models import (
    ChapterCard,
    ChapterRecord,
    ConsistencyInputKey,
    ConsistencyInputStatus,
    ConsistencyIssue,
    ConsistencyReadiness,
    ForeshadowEntry,
    SettingEntry,
    SummaryDocument,
)


# Order is part of the public contract: settings, cards, foreshadows, summaries.
CONSISTENCY_INPUT_LABELS: tuple[tuple[ConsistencyInputKey, str], ...] = (
    ("settings", "设定圣经"),
    ("cards", "章卡"),
    ("foreshadows", "伏笔"),
    ("summaries", "摘要"),
)


def build_readiness(
    settings: list[SettingEntry],
    cards: list[ChapterCard],
    foreshadows: list[ForeshadowEntry],
    summaries: SummaryDocument,
) -> ConsistencyReadiness:
    """Require one of each input category before rules may produce findings."""

    counts: dict[ConsistencyInputKey, int] = {
        "settings": len(settings),
        "cards": len(cards),
        "foreshadows": len(foreshadows),
        "summaries": len(summaries.items),
    }
    inputs = [
        ConsistencyInputStatus(key=key, label=label, count=counts[key], ready=counts[key] > 0)
        for key, label in CONSISTENCY_INPUT_LABELS
    ]
    missing = [item.key for item in inputs if not item.ready]
    return ConsistencyReadiness(ready=not missing, missing=missing, inputs=inputs)


def check_rules(
    chapters: list[ChapterRecord],
    settings: list[SettingEntry],
    cards: list[ChapterCard],
    foreshadows: list[ForeshadowEntry],
    summaries: SummaryDocument,
    focus_chapter_id: str | None = None,
) -> list[ConsistencyIssue]:
    """Run all minimal rules; no semantic or model-based judgment is implied."""

    chapter_map = {record.metadata.id: record for record in chapters}
    known_settings = {entry.id for entry in settings}
    known_foreshadows = {entry.id for entry in foreshadows}
    issues = [
        *_check_chapters(chapters, known_settings, known_foreshadows, focus_chapter_id),
        *_check_order_and_time(chapters, focus_chapter_id),
        *_check_cards(cards, chapter_map, known_settings, known_foreshadows, focus_chapter_id),
        *_check_foreshadows(foreshadows, chapter_map, known_settings, focus_chapter_id),
        *_check_chapter_summaries(summaries, chapter_map, focus_chapter_id),
    ]
    return issues


def _check_chapters(chapters, known_settings, known_foreshadows, focus):
    issues: list[ConsistencyIssue] = []
    for record in chapters:
        metadata = record.metadata
        if not _included(metadata.id, focus):
            continue
        for ref in [*metadata.characters, *metadata.location]:
            if ref not in known_settings:
                issues.append(_issue(
                    "error", "BROKEN_CHAPTER_SETTING_REF", "章节引用了不存在的设定条目",
                    metadata.id, ref, ref,
                ))
        for ref in metadata.foreshadow_ids:
            if ref not in known_foreshadows:
                issues.append(_issue(
                    "error", "BROKEN_CHAPTER_FORESHADOW_REF", "章节引用了不存在的伏笔",
                    metadata.id, ref, ref,
                ))
    return issues


def _check_order_and_time(chapters, focus):
    issues: list[ConsistencyIssue] = []
    volumes = list(dict.fromkeys(record.metadata.volume for record in chapters))
    for volume in volumes:
        records = [record for record in chapters if record.metadata.volume == volume]
        seen_orders: set[int] = set()
        previous_date: tuple[date, ChapterRecord] | None = None
        for position, record in enumerate(records, start=1):
            metadata = record.metadata
            if metadata.order in seen_orders and _included(metadata.id, focus):
                issues.append(_issue(
                    "error", "CHAPTER_ORDER_DUPLICATE", "同一卷内章节 order 重复",
                    metadata.id, volume, str(metadata.order),
                ))
            seen_orders.add(metadata.order)
            if metadata.order != position and _included(metadata.id, focus):
                issues.append(_issue(
                    "warning", "CHAPTER_ORDER_GAP", "同一卷内章节 order 不连续",
                    metadata.id, volume, str(metadata.order),
                ))
            previous_date = _check_timeline(record, previous_date, focus, issues)
    return issues


def _check_timeline(record, previous_date, focus, issues):
    try:
        current_date = date.fromisoformat(record.metadata.date_in_story)
    except ValueError:
        return previous_date
    if previous_date and current_date < previous_date[0] and _included(record.metadata.id, focus):
        issues.append(_issue(
            "warning", "TIMELINE_ORDER_CONFLICT", "故事时间早于本卷前一章",
            record.metadata.id, record.metadata.date_in_story,
            f"{previous_date[0].isoformat()} → {current_date.isoformat()}",
        ))
    return current_date, record


def _check_cards(cards, chapter_map, known_settings, known_foreshadows, focus):
    issues: list[ConsistencyIssue] = []
    for card in cards:
        if not _included(card.chapter_id, focus):
            continue
        if card.chapter_id not in chapter_map:
            issues.append(_issue(
                "warning", "ORPHAN_CARD", "章卡没有对应章节", card.chapter_id, card.chapter_id
            ))
        for ref in [*card.characters, *card.location]:
            if ref not in known_settings:
                issues.append(_issue(
                    "error", "BROKEN_CARD_REF", "章卡引用了不存在的设定条目",
                    card.chapter_id, ref, ref,
                ))
        for ref in card.foreshadow_ids:
            if ref not in known_foreshadows:
                issues.append(_issue(
                    "error", "BROKEN_CARD_FORESHADOW_REF", "章卡引用了不存在的伏笔",
                    card.chapter_id, ref, ref,
                ))
    return issues


def _check_foreshadows(foreshadows, chapter_map, known_settings, focus):
    issues: list[ConsistencyIssue] = []
    for entry in foreshadows:
        chapter = chapter_map.get(entry.planted_chapter_id)
        related = focus is None or entry.planted_chapter_id == focus or entry.resolved_chapter_id == focus
        if not related:
            continue
        if not chapter:
            issues.append(_issue(
                "error", "BROKEN_FORESHADOW_REF", "伏笔埋点章节不存在",
                entry.planted_chapter_id, entry.id,
            ))
        elif planted_paragraph(chapter.body, entry.planted_excerpt) is None:
            issues.append(_issue(
                "error", "FORESHADOW_EXCERPT_MISSING", "伏笔埋点摘录无法反查原段落",
                chapter.metadata.id, entry.id, entry.planted_excerpt,
            ))
        for ref in entry.entity_refs:
            if ref not in known_settings:
                issues.append(_issue(
                    "error", "BROKEN_FORESHADOW_REF", "伏笔关联设定不存在",
                    entry.planted_chapter_id, ref, ref,
                ))
        if entry.resolved_chapter_id and entry.resolved_chapter_id not in chapter_map:
            issues.append(_issue(
                "error", "BROKEN_FORESHADOW_REF", "伏笔回收章节不存在",
                entry.resolved_chapter_id, entry.id,
            ))
    return issues


def _check_chapter_summaries(summaries, chapter_map, focus):
    issues: list[ConsistencyIssue] = []
    for item in summaries.items.values():
        if item.kind != "chapter" or not _included(item.parent_id, focus):
            continue
        chapter = chapter_map.get(item.parent_id)
        expected = {item.parent_id: body_hash(chapter.body)} if chapter else {}
        if item.source_hashes != expected:
            issues.append(_issue(
                "warning", "SUMMARY_STALE", "章摘要与当前正文哈希不一致",
                item.parent_id, item.summary_id,
            ))
    return issues


def _included(chapter_id: str, focus: str | None) -> bool:
    return focus is None or chapter_id == focus


def _issue(severity, code, message, chapter_id=None, entity_id=None, quote=""):
    return ConsistencyIssue(
        severity=severity, code=code, message=message,
        chapter_id=chapter_id, entity_id=entity_id, quote=quote,
    )
