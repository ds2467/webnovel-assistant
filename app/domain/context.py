"""A14 deterministic context assembly with an explicit privacy boundary.

Given already-loaded library pieces, build an ordered, bounded prompt context.
The design keeps the manuscript itself OFF the wire by default: only chapter
cards (goals/outlines), character/setting names, recent summaries and a small
set of author-curated style samples are included. The current chapter body is
never bundled — the author is generating a draft for it, not echoing it back.

Every block is measurable and inspectable so the UI can show exactly what would
be sent before the author consents (opt-in per generation call).
"""

from __future__ import annotations

from app.domain.style import style_source_hash
from app.models import (
    ChapterCard,
    ChapterRecord,
    ContextBlock,
    ContextPreview,
    StyleParameters,
    StyleSample,
)

MAX_BLOCK_CHARS = 1500
MAX_TOTAL_CHARS = 9000
MAX_SAMPLES = 3
MAX_SAMPLE_CHARS = 600


def reference_blocks(
    *,
    memo: str = "",
    character_library: str = "",
    glossary: str = "",
    limit: int = MAX_BLOCK_CHARS,
) -> list[ContextBlock]:
    """Build the author memo / character library / glossary blocks, in that order."""

    blocks: list[ContextBlock] = []
    for key, label, text in (
        ("memo", "备忘录", memo),
        ("character_library", "角色库", character_library),
        ("glossary", "词条库", glossary),
    ):
        clean = (text or "").strip()
        if clean:
            blocks.append(ContextBlock(key=key, label=label, text=_clip(clean, limit), chars=0))
    return blocks


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def estimate_tokens(text: str) -> int:
    """Rough CJK-aware prompt token estimate (1 token/CJK char, 4 Latin chars)."""

    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = len(text) - cjk
    return cjk + (max(1, other // 4) if other else 0)


def _style_blocks(
    samples: list[StyleSample], parameters: StyleParameters
) -> list[ContextBlock]:
    """Build optional style sample and measured parameter blocks."""

    blocks: list[ContextBlock] = []
    picked = samples[:MAX_SAMPLES]
    if picked:
        sample_text = "\n---\n".join(
            _clip(f"【{sample.label}】{sample.text}", MAX_SAMPLE_CHARS) for sample in picked
        )
        blocks.append(ContextBlock(
            key="style_samples", label="风格样章",
            text=_clip(sample_text, MAX_BLOCK_CHARS * 2), chars=0,
        ))
    if parameters.sample_count:
        blocks.append(ContextBlock(
            key="style_params", label="句式参数（参考）",
            text=(
                f"平均句长≈{parameters.avg_sentence_chars}字；"
                f"对话占比≈{parameters.dialogue_ratio:.0%}；"
                f"感叹号≈{parameters.exclamation_per_1k}/千字；"
                f"省略号≈{parameters.ellipsis_per_1k}/千字。"
            ),
            chars=0,
        ))
    return blocks


def _bounded_context_preview(
    blocks: list[ContextBlock], samples: list[StyleSample]
) -> ContextPreview:
    """Drop lower-priority blocks until the total context fits its budget."""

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
        estimatedPromptTokens=sum(estimate_tokens(block.text) for block in kept),
        containsManuscript=any(block.key == "manuscript_tail" for block in kept),
        styleSourceHash=style_source_hash(samples),
    )


def assemble_context(
    *,
    chapter: ChapterRecord,
    card: ChapterCard | None,
    setting_names: list[str],
    character_names: list[str],
    recent_summaries: list[str],
    samples: list[StyleSample],
    parameters: StyleParameters,
    manuscript_excerpt: str = "",
    manuscript_label: str = "本章已写（结尾节选）",
    memo: str = "",
    character_library: str = "",
    glossary: str = "",
    memory_recall: list[str] | None = None,
) -> ContextPreview:
    """Assemble the ordered, bounded context blocks for one draft request.

    ``manuscript_excerpt`` is opt-in: draft leaves it empty so the chapter body
    stays off the wire; continuation passes a bounded tail and the preview marks
    ``containsManuscript`` so the author sees exactly what will be sent.
    """

    blocks: list[ContextBlock] = []
    meta = chapter.metadata

    blocks.append(ContextBlock(
        key="task",
        label="本章任务",
        text=_clip(
            " / ".join(p for p in [card.goal if card else "", meta.title] if p) or meta.title,
            MAX_BLOCK_CHARS,
        ),
        chars=0,
    ))
    if card and card.emotion:
        blocks.append(ContextBlock(
            key="tone", label="情绪与冲突",
            text=_clip(" / ".join(p for p in [card.emotion, card.conflict] if p), MAX_BLOCK_CHARS),
            chars=0,
        ))
    if character_names:
        blocks.append(ContextBlock(
            key="characters", label="出场人物",
            text="、".join(character_names[:40]), chars=0,
        ))
    if setting_names:
        blocks.append(ContextBlock(
            key="settings", label="相关设定",
            text="、".join(setting_names[:40]), chars=0,
        ))
    blocks.extend(reference_blocks(
        memo=memo, character_library=character_library, glossary=glossary,
    ))
    if recent_summaries:
        blocks.append(ContextBlock(
            key="summaries", label="前文摘要",
            text=_clip("；".join(recent_summaries[:5]), MAX_BLOCK_CHARS), chars=0,
        ))
    if memory_recall:
        blocks.append(ContextBlock(
            key="memory_recall", label="相关记忆（自动召回）",
            text=_clip("；".join(memory_recall[:5]), MAX_BLOCK_CHARS), chars=0,
        ))

    excerpt = (manuscript_excerpt or "").strip()
    if excerpt:
        blocks.append(ContextBlock(
            key="manuscript_tail", label=manuscript_label,
            text=_clip(excerpt, MAX_BLOCK_CHARS * 2), chars=0,
        ))

    blocks.extend(_style_blocks(samples, parameters))

    return _bounded_context_preview(blocks, samples)


def _style_note(targets: object | None) -> str:
    if targets is None:
        return ""
    avg = getattr(targets, "avg_sentence_chars", None)
    ratio = getattr(targets, "dialogue_ratio", None)
    bits = []
    if avg is not None:
        bits.append(f"平均句长接近{avg:g}字")
    if ratio is not None:
        bits.append(f"对话占比接近{ratio:.0%}")
    return "风格目标：" + "；".join(bits) + "。" if bits else ""


def render_messages(
    preview: ContextPreview,
    instruction: str,
    max_chars: int,
    targets: object | None = None,
) -> list[dict]:
    """Render the assembled context into OpenAI-compatible chat messages."""

    header = "你是网文写作助手。基于给定的结构化上下文续写一段草稿，只输出正文，不要解释。"
    style_note = _style_note(targets)
    parts = [
        "请续写下面的章节草稿。严格遵循角色库、词条库与备忘录中的既有设定，不要引入未设定的人物。",
        style_note,
        f"篇幅不超过约{max_chars}字。",
        f"作者附加要求：{instruction.strip()}" if instruction.strip() else "",
    ]
    user_lines = [p for p in parts if p]
    for block in preview.blocks:
        user_lines.append(f"【{block.label}】\n{block.text}")
    return [
        {"role": "system", "content": header},
        {"role": "user", "content": "\n\n".join(user_lines)},
    ]


def render_continue_messages(
    preview: ContextPreview,
    instruction: str,
    max_chars: int,
    targets: object | None = None,
) -> list[dict]:
    """Render continuation messages: extend from the excerpt's final sentence."""

    header = (
        "你是网文写作助手。请从给定正文的结尾处自然接续写下去，"
        "只输出新增的正文，不要重复已写内容，不要解释，也不要加标题。"
    )
    style_note = _style_note(targets)
    parts = [
        "接着【本章已写（结尾节选）】的最后一句继续写。",
        "严格遵循角色库、词条库与备忘录中的既有设定，不要引入未设定的人物。",
        style_note,
        f"本次新增不超过约{max_chars}字。",
        f"作者附加要求：{instruction.strip()}" if instruction.strip() else "",
    ]
    user_lines = [p for p in parts if p]
    for block in preview.blocks:
        user_lines.append(f"【{block.label}】\n{block.text}")
    return [
        {"role": "system", "content": header},
        {"role": "user", "content": "\n\n".join(user_lines)},
    ]
