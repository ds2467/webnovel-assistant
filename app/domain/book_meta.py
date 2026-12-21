"""Book metadata generation domain: bounded context and prompts for title / synopsis.

Only outline + settings + existing metadata are sent; chapter prose is never
included (``containsManuscript`` stays False). Results are suggestions for the
author, never persisted automatically.
"""

from __future__ import annotations

import json
import re

from app.domain.context import estimate_tokens, reference_blocks
from app.models import (
    BookMetaSuggestion,
    ContextBlock,
    ContextPreview,
    OutlineDocument,
    SettingEntry,
    SettingEntryType,
)

MAX_OUTLINE_CHARS = 2000
MAX_SETTINGS_CHARS = 1200
MAX_DESCRIPTION_CHARS = 400
MAX_TOTAL_CHARS = 6500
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

DEFAULT_TITLE_COUNT = 6
DEFAULT_SYNOPSIS_COUNT = 3


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def outline_to_text(document: OutlineDocument) -> str:
    """Flatten the outline document into plain lines for the prompt."""

    lines: list[str] = []
    for volume in document.volumes:
        summary = (volume.summary or "").strip()
        lines.append(f"卷：{volume.title}" + (f"｜{summary}" if summary else ""))
        for chapter in volume.chapters:
            chapter_summary = (chapter.summary or "").strip()
            lines.append(
                f"  · {chapter.title}" + (f"：{chapter_summary}" if chapter_summary else "")
            )
    return "\n".join(lines)


def _setting_line(entry: SettingEntry) -> str:
    detail = (entry.body or "").strip()
    if not detail and entry.fields:
        detail = "；".join(f"{k}：{v}" for k, v in entry.fields.items() if str(v).strip())
    label = SETTING_TYPE_LABELS.get(getattr(entry.type, "value", entry.type), "设定")
    head = f"{label}·{entry.name}"
    return f"{head}：{_clip(detail, 100)}" if detail else head


def assemble_book_meta_context(
    *,
    name: str,
    description: str,
    tags: list[str],
    platform: str,
    target_words: int | None,
    outline_text: str,
    settings: list[SettingEntry],
    memo: str = "",
    character_library: str = "",
    glossary: str = "",
) -> ContextPreview:
    """Build the bounded metadata-generation snapshot (no chapter prose)."""

    blocks: list[ContextBlock] = []
    task_lines = [f"现书名：{name or '（未命名）'}", f"目标平台：{platform or '未指定'}"]
    if target_words:
        task_lines.append(f"目标字数：约 {target_words} 字")
    clean_tags = [tag.strip() for tag in tags if tag.strip()]
    if clean_tags:
        task_lines.append("标签：" + "、".join(clean_tags))
    clean_description = (description or "").strip()
    if clean_description:
        task_lines.append("现有简介：" + _clip(clean_description, MAX_DESCRIPTION_CHARS))
    blocks.append(ContextBlock(key="task", label="作品现状", text="\n".join(task_lines), chars=0))

    outline_clean = (outline_text or "").strip()
    blocks.append(ContextBlock(
        key="outline",
        label="大纲",
        text=_clip(outline_clean, MAX_OUTLINE_CHARS) if outline_clean else "（暂无大纲）",
        chars=0,
    ))

    if settings:
        lines = [_setting_line(entry) for entry in settings[:30]]
        blocks.append(ContextBlock(
            key="settings",
            label="核心设定",
            text=_clip("\n".join(lines), MAX_SETTINGS_CHARS),
            chars=0,
        ))
    blocks.extend(reference_blocks(
        memo=memo, character_library=character_library, glossary=glossary, limit=1000,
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
        estimatedPromptTokens=estimate_tokens("".join(b.text for b in kept)),
        containsManuscript=False,
    )


def build_book_meta_messages(
    preview: ContextPreview, *, kind: str, instruction: str = "", count: int = 6
) -> list[dict[str, str]]:
    """Build chat messages for title or synopsis suggestions."""

    context_text = "\n\n".join(f"【{block.label}】\n{block.text}" for block in preview.blocks)
    extra = (instruction or "").strip()

    if kind == "title":
        system = (
            "你是网文书名策划助手，熟悉番茄、七猫等平台的读者偏好。"
            "根据作者提供的作品现状、大纲与设定，给出有吸引力、贴合题材的书名候选。"
            "书名要短（一般 4–12 字），可体现主角、金手指、冲突、反差或爽点；"
            "不同候选要在风格上拉开差异（直白爽感、悬念感、反差感、文艺感等），避免互相雷同。"
            f"请严格输出 JSON：{{\"items\":[{{\"text\":\"书名\",\"note\":\"风格与卖点，一句话\"}}]}}，"
            f"共 {count} 条，不要输出 JSON 以外的任何解释。"
        )
        user_prefix = "请为这部作品生成书名。"
    else:
        system = (
            "你是网文简介策划助手，熟悉番茄、七猫等平台的简介写法。"
            "根据作者提供的作品现状、大纲与设定，写出有钩子的作品简介。"
            "每条简介 80–220 字，交代主角身份/困境、金手指或转机、核心冲突与看点，"
            "不剧透结局，不堆砌形容词，不用标题或小标题；不同版本要在侧重点上拉开差异。"
            f"请严格输出 JSON：{{\"items\":[{{\"text\":\"简介正文\",\"note\":\"侧重与风格，一句话\"}}]}}，"
            f"共 {count} 条，不要输出 JSON 以外的任何解释。"
        )
        user_prefix = "请为这部作品生成简介。"

    user_parts = [user_prefix]
    if extra:
        user_parts.append(f"作者补充要求：{extra}")
    user_parts.append(context_text)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(user_parts)},
    ]


def _strip_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _extract_json(text: str):
    try:
        return json.loads(text)
    except ValueError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except ValueError:
                continue
    return None


def _fallback_lines(raw: str, kind: str) -> list[BookMetaSuggestion]:
    """Accept numbered / bulleted plain-text lists when JSON parsing fails."""

    items: list[BookMetaSuggestion] = []
    if kind == "synopsis":
        chunks = [chunk.strip() for chunk in re.split(r"\n\s*\n", raw.strip()) if chunk.strip()]
        for chunk in chunks:
            cleaned = re.sub(r"^(?:简介)?\s*[0-9一二三四五六七八九十]+\s*[.、:：)）]\s*", "", chunk).strip()
            if cleaned:
                items.append(BookMetaSuggestion(text=cleaned, note=""))
        return items

    for line in raw.splitlines():
        cleaned = re.sub(r"^\s*(?:[-*·•]|[0-9]+[.、)）]|[一二三四五六七八九十]+[、.])\s*", "", line).strip()
        cleaned = cleaned.strip("《》\"“”")
        if not cleaned:
            continue
        note = ""
        for sep in ("｜", "|", "——", "—", "：", ":"):
            if sep in cleaned:
                head, tail = cleaned.split(sep, 1)
                if head.strip() and 1 <= len(head.strip()) <= 40 and len(tail.strip()) <= 80:
                    cleaned, note = head.strip(), tail.strip()
                break
        if 1 <= len(cleaned) <= 40:
            items.append(BookMetaSuggestion(text=cleaned, note=note))
    return items


def parse_book_meta_items(
    raw: str, *, kind: str, count: int
) -> list[BookMetaSuggestion]:
    """Parse model output into suggestions; tolerant of fences and plain lists."""

    text = _strip_fences(raw)
    data = _extract_json(text)
    items: list[BookMetaSuggestion] = []
    raw_items = None
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        raw_items = data["items"]
    elif isinstance(data, list):
        raw_items = data

    if raw_items is not None:
        for entry in raw_items:
            if isinstance(entry, str):
                value, note = entry.strip(), ""
            elif isinstance(entry, dict):
                value = str(entry.get("text") or entry.get("title") or entry.get("content") or "").strip()
                note = str(entry.get("note") or entry.get("reason") or "").strip()
            else:
                continue
            if not value:
                continue
            if kind == "title":
                value = value.strip("《》\"“”")
                if len(value) > 60:
                    continue
            items.append(BookMetaSuggestion(text=value, note=note[:120]))
    if not items:
        items = _fallback_lines(text, kind)
    if not items:
        raise ValueError("No usable book metadata items found")
    return items[:count]