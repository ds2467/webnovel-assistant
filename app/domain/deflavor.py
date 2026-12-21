"""AI de-flavor (去味) domain: bounded rewrite context and prompt.

The whole open chapter is supplied because de-flavoring rewrites the complete
chapter. The manuscript body block is emitted first so budgeting can never drop
it; the preview marks ``containsManuscript`` and the author consents per call.
Style parameters and the author's banned terms are injected as guidance.
"""

from __future__ import annotations

from app.domain.context import estimate_tokens, reference_blocks
from app.models import (
    ChapterCard,
    ChapterRecord,
    ContextBlock,
    ContextPreview,
    SettingEntry,
    SettingEntryType,
    StyleParameters,
)

MAX_BODY_CHARS = 6000
MAX_SETTINGS_CHARS = 1200
MAX_SUMMARIES_CHARS = 800
MAX_TOTAL_CHARS = 9000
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


def _setting_line(entry: SettingEntry) -> str:
    detail = (entry.body or "").strip()
    if not detail and entry.fields:
        detail = "；".join(f"{k}：{v}" for k, v in entry.fields.items() if str(v).strip())
    label = SETTING_TYPE_LABELS.get(getattr(entry.type, "value", entry.type), "设定")
    head = f"{label}·{entry.name}"
    return f"{head}：{_clip(detail, 120)}" if detail else head


def assemble_deflavor_context(
    *,
    chapter: ChapterRecord,
    card: ChapterCard | None,
    settings: list[SettingEntry],
    character_names: list[str],
    recent_summaries: list[str],
    banned_terms: list[str],
    parameters: StyleParameters,
    body: str,
    memo: str = "",
    character_library: str = "",
    glossary: str = "",
) -> ContextPreview:
    """Build the bounded rewrite snapshot; the chapter body sits right after task."""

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

    body_text = (body or "").strip()
    blocks.append(ContextBlock(
        key="manuscript_body",
        label="本章正文（待去味）",
        text=_clip(body_text, MAX_BODY_CHARS) if body_text else "（本章暂无正文）",
        chars=0,
    ))

    if parameters.sample_count:
        blocks.append(ContextBlock(
            key="style_params", label="风格参数（参考）",
            text=(
                f"平均句长≈{parameters.avg_sentence_chars}字；"
                f"对话占比≈{parameters.dialogue_ratio:.0%}；"
                f"感叹号≈{parameters.exclamation_per_1k}/千字；"
                f"省略号≈{parameters.ellipsis_per_1k}/千字。"
            ),
            chars=0,
        ))
    terms = [term.strip() for term in banned_terms if term.strip()]
    if terms:
        blocks.append(ContextBlock(
            key="avoid_terms", label="避免使用的表达",
            text="、".join(terms[:40]), chars=0,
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
        containsManuscript=bool(body_text) and any(b.key == "manuscript_body" for b in kept),
        styleSourceHash=parameters.source_hash if parameters.sample_count else "",
    )


def build_deflavor_messages(preview: ContextPreview, instruction: str = "") -> list[dict]:
    """Render the rewrite snapshot into a plain-prose de-flavoring prompt."""

    system = (
        "你是网文去味润色助手。只改写语言表达，去掉 AI 腔：删去段尾总结升华句、口号式排比、"
        "万能套话、过度工整的对仗、空泛形容词和重复的比喻；让句子长短错落，保留作者原意。"
        "必须保留原有情节、事实、人名、时间、数字、对话含义与段落顺序，不增删情节，不改结局。"
        "只输出改写后的完整正文，不要解释，不要标题，不要用引号或代码块包裹。"
    )
    parts: list[str] = ["请对下面的本章正文做去味改写，输出完整的改写正文。"]
    if instruction.strip():
        parts.append(f"作者附加要求：{instruction.strip()}")
    parts.append("尽量保持原意，篇幅与原文字数接近。")
    parts.append("以下是上下文（含待改写正文）：")
    for block in preview.blocks:
        parts.append(f"【{block.label}】\n{block.text}")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(parts)},
    ]
