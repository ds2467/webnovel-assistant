"""AI review domain: bounded review context, prompt and strict JSON parsing.

The deterministic consistency check (rules only) stays in ``app.domain.consistency``.
AI review is advisory: the model reads a bounded snapshot of the chapter together
with bible settings, the chapter card and recent summaries, and returns
"可疑点" only. It never rewrites the chapter and never stores findings.
"""

from __future__ import annotations

import json
import re

from app.domain.context import estimate_tokens, reference_blocks
from app.models import (
    ChapterCard,
    ChapterRecord,
    ContextBlock,
    ContextPreview,
    ReviewFinding,
    SettingEntry,
    SettingEntryType,
)

MAX_BODY_CHARS = 5000
MAX_SETTINGS_CHARS = 1800
MAX_SUMMARIES_CHARS = 1200
MAX_TOTAL_CHARS = 9000
MAX_FINDINGS = 8
MAX_FIELD_CHARS = 300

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
        detail = "；".join(f"{k}：{v}" for k, v in entry.fields.items() if str(v).strip())
    head = f"{_type_label(entry.type)}·{entry.name}"
    return f"{head}：{_clip(detail, 120)}" if detail else head


def assemble_review_context(
    *,
    chapter: ChapterRecord,
    card: ChapterCard | None,
    settings: list[SettingEntry],
    character_names: list[str],
    recent_summaries: list[str],
    body: str,
    memo: str = "",
    character_library: str = "",
    glossary: str = "",
) -> ContextPreview:
    """Build the bounded review snapshot; the chapter body IS included here."""

    blocks: list[ContextBlock] = []
    meta = chapter.metadata

    blocks.append(ContextBlock(
        key="task",
        label="本章任务",
        text=_clip(" / ".join(p for p in [card.goal if card else "", meta.title] if p) or meta.title, MAX_FIELD_CHARS),
        chars=0,
    ))
    if card and card.emotion:
        blocks.append(ContextBlock(
            key="tone", label="情绪与冲突",
            text=_clip(" / ".join(p for p in [card.emotion, card.conflict] if p), MAX_FIELD_CHARS),
            chars=0,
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

    body_text = (body or "").strip()
    blocks.append(ContextBlock(
        key="manuscript_body",
        label="本章正文（待审查）",
        text=_clip(body_text, MAX_BODY_CHARS) if body_text else "（本章暂无正文）",
        chars=0,
    ))

    total = 0
    kept: list[ContextBlock] = []
    for block in blocks:
        block.chars = len(block.text)
        if total + block.chars > MAX_TOTAL_CHARS:
            continue
        kept.append(block)
        total += block.chars

    prompt_tokens = sum(estimate_tokens(block.text) for block in kept)
    return ContextPreview(
        blocks=kept,
        totalChars=total,
        estimatedPromptTokens=prompt_tokens,
        containsManuscript=bool(body_text) and any(b.key == "manuscript_body" for b in kept),
        styleSourceHash="",
    )


def build_review_messages(preview: ContextPreview, focus: str = "") -> list[dict]:
    """Render the review snapshot into a strict-JSON advisory prompt."""

    system = (
        "你是网文审稿助手。对照设定、章卡与前文摘要检查本章正文，只列出可疑点，"
        "不要判定对错，不要改写正文，不要编造正文中不存在的摘录。只输出 JSON，不要解释。"
        '格式：{"findings":[{"category":"设定冲突|人物|时间线|逻辑|前后衔接","excerpt":"正文原句摘录",'
        '"reason":"为何可疑","suggestion":"建议核对方向","source":"涉及的设定/章卡/摘要条目名"}]}。'
        '没有可疑点时输出 {"findings":[]}。最多 8 条。'
    )
    parts: list[str] = []
    if focus.strip():
        parts.append(f"审查侧重：{focus.strip()}")
    parts.append("以下是上下文（含本章正文）：")
    for block in preview.blocks:
        parts.append(f"【{block.label}】\n{block.text}")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


_FENCE = re.compile(r"```(?:json)?\s*|\s*```", re.IGNORECASE)


def parse_review_findings(raw: str, limit: int = MAX_FINDINGS) -> list[ReviewFinding]:
    """Parse the model's JSON into bounded findings; raise ValueError if unusable.

    Accepts either ``{"findings": [...]}`` or a top-level array, with optional
    Markdown code fences / surrounding prose. Malformed items are skipped rather
    than fabricating content.
    """

    cleaned = _FENCE.sub("", (raw or "").strip()).strip()
    if not cleaned:
        raise ValueError("empty review output")
    payload = None
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        # Tolerate surrounding prose: extract the outermost object or array.
        obj_start, obj_end = cleaned.find("{"), cleaned.rfind("}")
        arr_start, arr_end = cleaned.find("["), cleaned.rfind("]")
        if obj_start != -1 and obj_end > obj_start and (arr_start == -1 or obj_start < arr_start):
            start, end = obj_start, obj_end
        elif arr_start != -1 and arr_end > arr_start:
            start, end = arr_start, arr_end
        else:
            raise ValueError("review output is not JSON")
        try:
            payload = json.loads(cleaned[start:end + 1])
        except json.JSONDecodeError as exc:
            raise ValueError("review output is not valid JSON") from exc

    items = payload.get("findings") if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise ValueError("review output has no findings list")

    findings: list[ReviewFinding] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        excerpt = _clip(str(item.get("excerpt") or ""), MAX_FIELD_CHARS)
        reason = _clip(str(item.get("reason") or ""), MAX_FIELD_CHARS)
        if not excerpt and not reason:
            continue
        raw_chapter_id = str(item.get("chapterId") or item.get("chapter_id") or "").strip()
        chapter_id = raw_chapter_id if re.fullmatch(r"c-[0-9]+", raw_chapter_id) else None
        findings.append(ReviewFinding(
            category=_clip(str(item.get("category") or "其他"), 20) or "其他",
            excerpt=excerpt,
            reason=reason or "模型标记为可疑点",
            suggestion=_clip(str(item.get("suggestion") or ""), MAX_FIELD_CHARS),
            source=_clip(str(item.get("source") or ""), 120),
            chapter_id=chapter_id,
        ))
        if len(findings) >= limit:
            break
    return findings
