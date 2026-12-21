"""AI detailed outline domain: bounded chapter-planning context and parsing.

An outline is advisory planning material for the open chapter. It is assembled
from the chapter card, bible settings and prior summaries only — the chapter
body never enters this context. The model must answer with structured JSON
scenes; malformed output is rejected rather than shown as a half-outline.
"""

from __future__ import annotations

import json
import re

from app.domain.context import estimate_tokens, reference_blocks
from app.models import (
    OUTLINE_SCENE_MAX_BEATS,
    ChapterCard,
    ChapterRecord,
    ContextBlock,
    ContextPreview,
    OutlineScene,
    SettingEntry,
    SettingEntryType,
)

MAX_SETTINGS_CHARS = 1800
MAX_SUMMARIES_CHARS = 1000
MAX_CARD_NOTES_CHARS = 1200
MAX_TOTAL_CHARS = 9000
MAX_FIELD_CHARS = 300
MAX_BEAT_CHARS = 120
MAX_SCENES = 8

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


def _setting_line(entry: SettingEntry) -> str:
    detail = (entry.body or "").strip()
    if not detail and entry.fields:
        detail = "；".join(f"{k}：{v}" for k, v in entry.fields.items() if str(v).strip())
    label = SETTING_TYPE_LABELS.get(getattr(entry.type, "value", entry.type), "设定")
    head = f"{label}·{entry.name}"
    return f"{head}：{_clip(detail, 120)}" if detail else head


def assemble_outline_context(
    *,
    chapter: ChapterRecord,
    card: ChapterCard | None,
    settings: list[SettingEntry],
    character_names: list[str],
    recent_summaries: list[str],
    memo: str = "",
    character_library: str = "",
    glossary: str = "",
) -> ContextPreview:
    """Build the bounded outline-planning snapshot (no chapter body)."""

    blocks: list[ContextBlock] = []
    meta = chapter.metadata

    blocks.append(ContextBlock(
        key="task", label="本章任务",
        text=_clip(
            " / ".join(p for p in [card.goal if card else "", meta.title] if p) or meta.title,
            MAX_FIELD_CHARS,
        ),
        chars=0,
    ))
    if card and card.emotion:
        blocks.append(ContextBlock(
            key="tone", label="情绪与冲突",
            text=_clip(" / ".join(p for p in [card.emotion, card.conflict] if p), MAX_FIELD_CHARS),
            chars=0,
        ))
    if card and (card.pov or card.location or card.date_in_story):
        bits = []
        if card.pov:
            bits.append(f"视角：{card.pov}")
        if card.location:
            bits.append(f"地点：{'、'.join(card.location)}")
        if card.date_in_story:
            bits.append(f"时间：{card.date_in_story}")
        blocks.append(ContextBlock(
            key="stage", label="视角与时空",
            text=_clip("；".join(bits), MAX_FIELD_CHARS), chars=0,
        ))
    if card and (card.summary or "").strip():
        blocks.append(ContextBlock(
            key="card_notes", label="章卡补充",
            text=_clip(card.summary, MAX_CARD_NOTES_CHARS), chars=0,
        ))
    if character_names:
        blocks.append(ContextBlock(
            key="characters", label="出场人物",
            text="、".join(character_names[:40]), chars=0,
        ))
    if settings:
        lines = [_setting_line(entry) for entry in settings[:30]]
        blocks.append(ContextBlock(
            key="settings", label="相关设定",
            text=_clip("\n".join(lines), MAX_SETTINGS_CHARS), chars=0,
        ))
    blocks.extend(reference_blocks(
        memo=memo, character_library=character_library, glossary=glossary, limit=1000,
    ))
    if recent_summaries:
        blocks.append(ContextBlock(
            key="summaries", label="前文摘要",
            text=_clip("；".join(recent_summaries[:5]), MAX_SUMMARIES_CHARS), chars=0,
        ))

    total = 0
    kept: list[ContextBlock] = []
    for block in blocks:
        block.chars = len(block.text)
        if total + block.chars > MAX_TOTAL_CHARS:
            continue
        kept.append(block)
        total += block.chars

    return ContextPreview(
        blocks=kept,
        totalChars=total,
        estimatedPromptTokens=sum(estimate_tokens(b.text) for b in kept),
        containsManuscript=False,
        styleSourceHash="",
    )


def build_outline_messages(
    preview: ContextPreview, instruction: str, scene_count: int
) -> list[dict]:
    """Render the outline snapshot into a strict-JSON scene-plan prompt."""

    count = max(2, min(scene_count, MAX_SCENES))
    system = (
        "你是网文细纲助手。依据本章任务、情绪冲突、人物、设定与前文摘要，把本章拆成可分场执行的细纲。"
        "只输出 JSON，不要解释，不要写正文。"
        '格式：{"scenes":[{"title":"场景标题","purpose":"场景目的与推进",'
        '"beats":["动作或信息点"],"conflict":"冲突或阻力","turn":"转折或悬念"}]}。'
        f"最多 {count} 场；每场 beats 2-4 条；不得偏离已给设定，不要引入未设定的人物，不要编造前文没有发生的事。"
    )
    parts: list[str] = [f"请为本章生成约 {count} 场的细纲。"]
    if instruction.strip():
        parts.append(f"细纲侧重：{instruction.strip()}")
    parts.append("以下是可用上下文：")
    for block in preview.blocks:
        parts.append(f"【{block.label}】\n{block.text}")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


_FENCE = re.compile(r"```(?:json)?\s*|\s*```", re.IGNORECASE)


def parse_outline_scenes(raw: str, limit: int = MAX_SCENES) -> list[OutlineScene]:
    """Parse model JSON into bounded scenes; raise ValueError if unusable.

    Accepts ``{"scenes": [...]}`` or a top-level array, tolerating code fences
    and surrounding prose. Malformed items are skipped, never fabricated.
    """

    cleaned = _FENCE.sub("", (raw or "").strip()).strip()
    if not cleaned:
        raise ValueError("empty outline output")
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        obj_start, obj_end = cleaned.find("{"), cleaned.rfind("}")
        arr_start, arr_end = cleaned.find("["), cleaned.rfind("]")
        if obj_start != -1 and obj_end > obj_start and (arr_start == -1 or obj_start < arr_start):
            start, end = obj_start, obj_end
        elif arr_start != -1 and arr_end > arr_start:
            start, end = arr_start, arr_end
        else:
            raise ValueError("outline output is not JSON")
        try:
            payload = json.loads(cleaned[start:end + 1])
        except json.JSONDecodeError as exc:
            raise ValueError("outline output is not valid JSON") from exc

    items = payload.get("scenes") if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise ValueError("outline output has no scenes list")

    scenes: list[OutlineScene] = []
    ceiling = max(1, min(limit, MAX_SCENES))
    for item in items:
        if not isinstance(item, dict):
            continue
        title = _clip(str(item.get("title") or ""), 80)
        purpose = _clip(str(item.get("purpose") or ""), MAX_FIELD_CHARS)
        raw_beats = item.get("beats")
        beats: list[str] = []
        if isinstance(raw_beats, list):
            for beat in raw_beats:
                text = _clip(str(beat or ""), MAX_BEAT_CHARS)
                if text:
                    beats.append(text)
                if len(beats) >= OUTLINE_SCENE_MAX_BEATS:
                    break
        conflict = _clip(str(item.get("conflict") or ""), MAX_FIELD_CHARS)
        turn = _clip(str(item.get("turn") or ""), MAX_FIELD_CHARS)
        if not title and not purpose and not beats:
            continue
        scenes.append(OutlineScene(
            index=len(scenes) + 1,
            title=title or f"场景 {len(scenes) + 1}",
            purpose=purpose,
            beats=beats,
            conflict=conflict,
            turn=turn,
        ))
        if len(scenes) >= ceiling:
            break
    if not scenes:
        raise ValueError("outline output has no usable scenes")
    return scenes
