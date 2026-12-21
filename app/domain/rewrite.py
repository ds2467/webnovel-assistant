"""Selection-scoped AI rewrite domain: bounded context + per-action prompts.

Only the selected excerpt plus chapter task / character names / a light style
hint are sent — never the full chapter body. The result is advisory: the
frontend applies it locally to the selection (with snapshot rollback) and the
backend persists nothing.
"""

from __future__ import annotations

from app.domain.context import estimate_tokens, reference_blocks
from app.models import (
    ChapterCard,
    ChapterRecord,
    ContextBlock,
    ContextPreview,
)

MAX_SELECTION_CHARS = 2000
MAX_FIELD_CHARS = 300
MAX_CONTEXT_HINT_CHARS = 300
MAX_TOTAL_CHARS = 6000

REWRITE_ACTION_LABELS: dict[str, str] = {
    "expand": "扩写",
    "shrink": "缩写",
    "polish": "润色",
    "dialogue": "改写对话",
    "style": "文风转换",
}


def action_label(action: str) -> str:
    return REWRITE_ACTION_LABELS.get(action, "改写")


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def assemble_rewrite_context(
    *,
    chapter: ChapterRecord,
    card: ChapterCard | None,
    character_names: list[str],
    selection: str,
    memo: str = "",
    character_library: str = "",
    glossary: str = "",
    style_label: str = "",
    style_directive: str = "",
) -> ContextPreview:
    """Build the bounded rewrite snapshot; the selected excerpt comes first."""

    blocks: list[ContextBlock] = []
    meta = chapter.metadata

    blocks.append(ContextBlock(
        key="selection",
        label="选中的正文（待改写）",
        text=_clip(selection, MAX_SELECTION_CHARS),
        chars=0,
    ))

    task_parts: list[str] = []
    if card is not None:
        if card.goal:
            task_parts.append(f"本章目标：{card.goal}")
        if card.conflict:
            task_parts.append(f"本章冲突：{card.conflict}")
        if card.emotion:
            task_parts.append(f"情绪基调：{card.emotion}")
    title = meta.title or ""
    task_text = _clip("\n".join([f"章节：{title}"] + task_parts), MAX_FIELD_CHARS)
    blocks.append(ContextBlock(key="task", label="本章任务", text=task_text, chars=0))

    if character_names:
        blocks.append(ContextBlock(
            key="characters",
            label="出场人物（仅供称呼参考）",
            text=_clip("、".join(character_names[:40]), MAX_FIELD_CHARS),
            chars=0,
        ))
    blocks.extend(reference_blocks(
        memo=memo, character_library=character_library, glossary=glossary, limit=800,
    ))
    if style_label and style_directive:
        blocks.append(ContextBlock(
            key="style_target",
            label="目标文风",
            text=_clip(f"{style_label}：{style_directive}", MAX_FIELD_CHARS * 2),
            chars=0,
        ))

    total = 0
    kept: list[ContextBlock] = []
    for block in blocks:
        block.chars = len(block.text)
        if block.key != "selection" and total + block.chars > MAX_TOTAL_CHARS:
            continue
        kept.append(block)
        total += block.chars

    return ContextPreview(
        blocks=kept,
        totalChars=total,
        estimatedPromptTokens=estimate_tokens("".join(b.text for b in kept)),
        containsManuscript=True,
    )


_ACTION_RULES: dict[str, str] = {
    "expand": (
        "任务：扩写选中的正文片段。保持原意、人称、时态与情节事实不变，"
        "补充动作、神态、环境与心理描写，让场景更饱满；篇幅约为原文的 1.5–2 倍。"
        "不得新增关键情节、转折或人物，不得改变原片段的信息与结论。"
    ),
    "shrink": (
        "任务：缩写选中的正文片段。删除冗余修饰与重复信息，保留关键动作、信息与对白含义，"
        "让表达更紧凑；篇幅约为原文的 50%–70%，不得删掉影响后续情节的事实。"
    ),
    "polish": (
        "任务：润色选中的正文片段。修正别扭表达、重复用词与不通顺句式，让语言更顺、更有画面感；"
        "保持原意、情节、人物称呼和篇幅基本不变，不擅自增删情节。"
    ),
    "dialogue": (
        "任务：改写选中的对话片段。让对白更贴合人物、更口语化、更有张力，"
        "保留对话的真实意图与关键信息，可适当加入简短的动作或神态提示；"
        "不新增人物，不改变对话结果。"
    ),
    "style": (
        "任务：把选中的正文片段转换到指定文风。保留原片段的情节事实、信息量、"
        "人物关系和大致篇幅，只调整叙述语气、句式节奏、用词与描写方式；"
        "不得新增关键情节或人物，不得照抄任何参考文本原句，也不得改变原意。"
        "具体文风要求见【目标文风】。"
    ),
}

_COMMON_SUFFIX = (
    "只输出改写后的文本片段本身：不要解释、不要标题、不要用引号或代码块包裹，"
    "不要改写【选中的正文】以外的任何内容。"
)


def build_rewrite_messages(
    preview: ContextPreview, *, action: str, instruction: str = ""
) -> list[dict[str, str]]:
    """Build chat messages for one bounded selection rewrite action."""

    rule = _ACTION_RULES.get(action, _ACTION_RULES["polish"])
    system = (
        "你是中文网文编辑，擅长在不改变作者原意的前提下打磨段落。\n"
        f"{rule}\n{_COMMON_SUFFIX}"
    )
    context_text = "\n\n".join(
        f"【{block.label}】\n{block.text}" for block in preview.blocks
    )
    user_parts = [context_text]
    extra = (instruction or "").strip()
    if extra:
        user_parts.append(f"作者补充要求（须在不违背上述规则的前提下满足）：{extra}")
    user_parts.append("请按任务改写【选中的正文】，直接输出改写后的片段。")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(user_parts)},
    ]