"""Standalone creative studio domain: context assembly, prompts and parsers.

Works on an app-level idea scratchpad instead of a project. The context is
explicitly bounded and never contains any manuscript prose.
"""

from __future__ import annotations

from app.domain.book_meta import (
    SETTING_TYPE_LABELS,
    build_book_meta_messages,
    outline_to_text,
    parse_book_meta_items,
)
from app.domain.context import estimate_tokens
from app.domain.creative import build_creative_messages, parse_creative_items
from app.domain.creative_brief import select_reference_entries
from app.models import (
    ContextBlock,
    ContextPreview,
    CreativeBibleEntry,
    CreativeStudioDraft,
    CreativeSuggestion,
)

STUDIO_MAX_IDEA_CHARS = 2500
STUDIO_MAX_OUTLINE_CHARS = 2000
STUDIO_MAX_SETTINGS_CHARS = 1800
STUDIO_MAX_SYNOPSIS_CHARS = 500
STUDIO_MAX_TOTAL_CHARS = 7000

STUDIO_DEFAULT_COUNTS: dict[str, int] = {
    "opening": 3,
    "golden_finger": 4,
    "names": 12,
    "outline": 2,
    "book_title": 6,
    "book_synopsis": 3,
    "detailed_outline": 2,
}

STUDIO_KIND_LABELS: dict[str, str] = {
    "opening": "黄金开篇",
    "golden_finger": "金手指 / 脑洞",
    "names": "名字",
    "outline": "大纲",
    "book_title": "书名",
    "book_synopsis": "简介",
    "detailed_outline": "细纲",
}


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def _entry_line(entry: CreativeBibleEntry) -> str:
    label = SETTING_TYPE_LABELS.get(getattr(entry.type, "value", str(entry.type)), "设定")
    detail = (entry.body or "").strip()
    head = f"{label}·{entry.name}"
    return f"{head}：{_clip(detail, 120)}" if detail else head


def build_studio_context(
    draft: CreativeStudioDraft,
    *,
    include_memo: bool | None = None,
    reference_entry_ids: list[str] | None = None,
) -> ContextPreview:
    """Build the bounded standalone idea context (no manuscript, no project)."""

    task_lines = ["模式：独立灵感草稿（不依附任何作品）", f"工作书名：{draft.working_title.strip() or '（未命名）'}"]
    synopsis = draft.synopsis.strip()
    if synopsis:
        task_lines.append("现有简介：" + _clip(synopsis, STUDIO_MAX_SYNOPSIS_CHARS))

    idea = draft.idea.strip()
    outline_text = outline_to_text(draft.outline).strip()
    selected_entries = select_reference_entries(draft.bible_entries, reference_entry_ids)
    settings = [_entry_line(entry) for entry in selected_entries[:40]]
    memo = (getattr(draft, "memo", "") or "").strip() if include_memo is not False else ""

    blocks = [
        ContextBlock(key="task", label="作品现状", text="\n".join(task_lines), chars=0),
        ContextBlock(
            key="idea",
            label="灵感与想法",
            text=_clip(idea, STUDIO_MAX_IDEA_CHARS) if idea else "（暂无灵感草稿）",
            chars=0,
        ),
        ContextBlock(
            key="outline",
            label="大纲",
            text=_clip(outline_text, STUDIO_MAX_OUTLINE_CHARS) if outline_text else "（暂无大纲）",
            chars=0,
        ),
    ]
    if memo:
        blocks.append(ContextBlock(
            key="memo", label="备忘录", text=_clip(memo, STUDIO_MAX_IDEA_CHARS), chars=0,
        ))
    if settings:
        blocks.append(ContextBlock(
            key="settings",
            label="灵感设定",
            text=_clip("\n".join(settings), STUDIO_MAX_SETTINGS_CHARS),
            chars=0,
        ))

    total = 0
    kept: list[ContextBlock] = []
    for block in blocks:
        block.chars = len(block.text)
        if total + block.chars > STUDIO_MAX_TOTAL_CHARS and kept:
            continue
        kept.append(block)
        total += block.chars

    return ContextPreview(
        blocks=kept,
        totalChars=total,
        estimatedPromptTokens=estimate_tokens("".join(block.text for block in kept)),
        containsManuscript=False,
    )


def has_studio_material(draft: CreativeStudioDraft) -> bool:
    return bool(
        draft.idea.strip()
        or draft.working_title.strip()
        or draft.synopsis.strip()
        or (getattr(draft, "memo", "") or "").strip()
        or draft.outline.volumes
        or draft.bible_entries
    )


def build_studio_messages(
    preview: ContextPreview, *, kind: str, instruction: str = "", count: int = 3
) -> list[dict[str, str]]:
    if kind in {"opening", "golden_finger", "names", "outline"}:
        return build_creative_messages(preview, kind=kind, instruction=instruction, count=count)
    if kind in {"book_title", "book_synopsis"}:
        meta_kind = "title" if kind == "book_title" else "synopsis"
        return build_book_meta_messages(
            preview, kind=meta_kind, instruction=instruction, count=count
        )

    context_text = "\n\n".join(f"【{block.label}】\n{block.text}" for block in preview.blocks)
    extra = (instruction or "").strip()
    system = (
        "你是网文细纲策划助手。根据作者的灵感草稿、大纲、章节目标与设定，"
        "生成可以直接指导正文写作的分场细纲。每条细纲给出 3–6 个场景，"
        "写清场景标题、场景目的、关键节拍、冲突与转折，按阅读顺序推进；"
        "不同候选采用不同的节奏侧重（如强冲突推进、悬念递进、情感先抑后扬）。"
        "只做写作规划，不写正文，不写空泛评价。"
        f"请严格输出 JSON：{{\"items\":[{{\"text\":\"细纲正文\",\"note\":\"节奏侧重，一句话\"}}]}}，"
        f"共 {count} 条，不要输出 JSON 以外的任何解释。"
    )
    user_parts = ["请根据灵感草稿与大纲生成细纲候选。"]
    if extra:
        user_parts.append(f"作者具体要求：{extra}")
    user_parts.append(context_text)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(user_parts)},
    ]


def parse_studio_items(raw: str, *, kind: str, count: int) -> list[CreativeSuggestion]:
    if kind in {"book_title", "book_synopsis"}:
        meta_kind = "title" if kind == "book_title" else "synopsis"
        return [
            CreativeSuggestion(text=item.text, note=item.note)
            for item in parse_book_meta_items(raw, kind=meta_kind, count=count)
        ]
    parse_kind = "opening" if kind == "detailed_outline" else kind
    return parse_creative_items(raw, kind=parse_kind, count=count)