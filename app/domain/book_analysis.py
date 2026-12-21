"""AI 拆书 domain: validate reference TXT, sample bounded context, parse report.

Reference texts are never imported as projects; only bounded excerpts are sent
after explicit consent. The structured report belongs to the app-level studio
library and never touches any project manuscript.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from app.domain.context import estimate_tokens
from app.domain.text import body_hash, normalize_text
from app.models import (
    BOOK_ANALYSIS_MAX_CHARS,
    BookAnalysisCharacter,
    BookAnalysisReport,
    BusinessRuleError,
    ContextBlock,
    ContextPreview,
)

CHAPTER_TITLE_MAX_CHARS = 80
HEADING_LINE_MAX_CHARS = 60
MAX_TITLES = 50
MAX_TOTAL_CHARS = 6500
MAX_INSTRUCTION_CHARS = 500

_CHAPTER_HEADING = re.compile(
    r"^第[0-9０-９零〇一二三四五六七八九十百千万两]+[章回节篇](?:[ \t　:：、.．\-—]*[^\n]{0,48})?$"
)
_SENTENCE_PUNCT = re.compile(r"[。！？!?，,；;]")


@dataclass(frozen=True)
class PreparedReference:
    title: str
    filename: str
    text: str
    char_count: int
    chapter_count: int
    chapter_titles: list[str]
    excerpt: str
    text_hash: str


def _is_heading(line: str) -> bool:
    return (
        bool(line)
        and len(line) <= HEADING_LINE_MAX_CHARS
        and not _SENTENCE_PUNCT.search(line)
        and bool(_CHAPTER_HEADING.match(line))
    )


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def prepare_reference(filename: str, content: str, title: str = "") -> PreparedReference:
    """Validate a reference TXT and compute lightweight metadata."""

    clean_name = (filename or "").strip()
    if not clean_name.lower().endswith(".txt"):
        raise BusinessRuleError("仅支持导入 TXT 格式的参考文本（.txt）")
    text = normalize_text(content)
    if not text.strip():
        raise BusinessRuleError("参考 TXT 内容为空，无法导入")
    if len(text) > BOOK_ANALYSIS_MAX_CHARS:
        raise BusinessRuleError(
            f"参考 TXT 超过 {BOOK_ANALYSIS_MAX_CHARS:,} 字上限，请拆分后再导入"
        )
    default_title = re.sub(r"\.txt$", "", clean_name, flags=re.I).strip() or "未命名参考"
    clean_title = (title or "").strip() or default_title
    if len(clean_title) > 200:
        raise BusinessRuleError("参考标题不能超过 200 个字符")

    titles: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if _is_heading(stripped):
            titles.append(stripped[:CHAPTER_TITLE_MAX_CHARS])
    chapter_count = len(titles) if titles else 1
    shown_titles = titles[:MAX_TITLES] if titles else ["正文"]
    excerpt = _clip(re.sub(r"\s+", " ", text), 320)
    return PreparedReference(
        title=clean_title,
        filename=clean_name,
        text=text,
        char_count=len(re.sub(r"\s+", "", text)),
        chapter_count=chapter_count,
        chapter_titles=shown_titles,
        excerpt=excerpt,
        text_hash=body_hash(text),
    )


def build_analysis_context(
    *,
    title: str,
    filename: str,
    text: str,
    char_count: int,
    chapter_count: int,
    chapter_titles: list[str],
    instruction: str = "",
) -> ContextPreview:
    """Sample beginning / middle / ending excerpts within a strict budget."""

    length = len(text)
    blocks: list[ContextBlock] = []

    task_lines = [
        f"参考标题：{title}",
        f"来源文件：{filename}",
        f"全篇约 {char_count:,} 字 · {chapter_count} 章",
    ]
    extra = _clip(instruction, MAX_INSTRUCTION_CHARS)
    if extra:
        task_lines.append(f"作者拆书要求：{extra}")
    blocks.append(ContextBlock(key="task", label="分析任务", text="\n".join(task_lines), chars=0))

    if chapter_titles:
        catalog = " / ".join(chapter_titles)
        if chapter_count > len(chapter_titles):
            catalog += f" …（共 {chapter_count} 章，仅列前 {len(chapter_titles)} 章）"
        blocks.append(ContextBlock(
            key="catalog", label="章节目录（节选）",
            text=_clip(catalog, 900), chars=0,
        ))

    opening = text[:1800]
    if opening.strip():
        blocks.append(ContextBlock(key="opening", label="开篇节选", text=opening, chars=0))

    if length > 3000:
        middle_start = max(0, length // 2 - 650)
        middle = text[middle_start:middle_start + 1300]
        if middle.strip():
            blocks.append(ContextBlock(key="middle", label="中段节选", text=middle, chars=0))

    if length > 2400:
        ending = text[-1600:]
        if ending.strip():
            blocks.append(ContextBlock(key="ending", label="结尾节选", text=ending, chars=0))

    total = 0
    kept: list[ContextBlock] = []
    for block in blocks:
        block.chars = len(block.text)
        if total + block.chars > MAX_TOTAL_CHARS:
            trimmed = block.text[: max(0, MAX_TOTAL_CHARS - total)]
            if not trimmed:
                continue
            block = block.model_copy(update={"text": trimmed + "…"})
            block.chars = len(block.text)
        kept.append(block)
        total += block.chars

    return ContextPreview(
        blocks=kept,
        totalChars=total,
        estimatedPromptTokens=estimate_tokens("".join(block.text for block in kept)),
        containsManuscript=True,
    )


def build_analysis_messages(preview: ContextPreview, instruction: str = "") -> list[dict[str, str]]:
    context_text = "\n\n".join(f"【{block.label}】\n{block.text}" for block in preview.blocks)
    extra = _clip(instruction, MAX_INSTRUCTION_CHARS)
    system = (
        "你是资深网文拆书编辑，善于从参考文本中总结可直接借鉴的写法。"
        "只依据给出的节选与目录分析，不臆造未出现的情节。"
        "请拆解：整体卖点与定位、结构布局、节奏与爽点密度、关键人物功能、"
        "钩子/爽点设计、文风特征、可借鉴技巧和给作者的可执行建议。"
        "请严格输出 JSON："
        "{\"summary\":\"总评\",\"structure\":\"结构\",\"pacing\":\"节奏\","
        "\"characters\":[{\"name\":\"人物名\",\"role\":\"功能定位\",\"arc\":\"变化或作用\"}],"
        "\"hooks\":[\"钩子或爽点\"],\"style\":\"文风\","
        "\"techniques\":[\"可借鉴技巧\"],\"advice\":[\"写作建议\"]}。"
        "所有字段用中文；没有把握的人物或内容可少写，但必须输出合法 JSON，不要输出额外解释。"
    )
    user_parts = ["请拆解下面这份参考文本。"]
    if extra:
        user_parts.append(f"作者额外要求：{extra}")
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
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except ValueError:
            return None
    return None


def _text_field(data: dict, *names: str, limit: int = 2000) -> str:
    for name in names:
        value = data.get(name)
        if isinstance(value, str) and value.strip():
            return _clip(value, limit)
    return ""


def _list_field(data: dict, *names: str, limit: int = 10, item_chars: int = 240) -> list[str]:
    for name in names:
        value = data.get(name)
        if isinstance(value, list):
            items: list[str] = []
            for entry in value:
                if isinstance(entry, (str, int, float)):
                    cleaned = str(entry).strip()
                elif isinstance(entry, dict):
                    cleaned = str(
                        entry.get("text") or entry.get("title") or entry.get("content")
                        or entry.get("name") or ""
                    ).strip()
                else:
                    continue
                if cleaned:
                    items.append(_clip(cleaned, item_chars))
                if len(items) >= limit:
                    break
            if items:
                return items
        elif isinstance(value, str) and value.strip():
            return [_clip(value, item_chars)]
    return []


def parse_analysis_report(raw: str) -> BookAnalysisReport:
    """Parse the model's JSON report; tolerate fences and reject empty output."""

    text = _strip_fences(raw)
    data = _extract_json(text)
    if not isinstance(data, dict):
        raise ValueError("Analysis report must be a JSON object")

    characters: list[BookAnalysisCharacter] = []
    raw_chars = None
    for key in ("characters", "人物", "figures"):
        if isinstance(data.get(key), list):
            raw_chars = data[key]
            break
    if raw_chars:
        for entry in raw_chars[:12]:
            if isinstance(entry, str):
                name, role, arc = entry.strip(), "", ""
            elif isinstance(entry, dict):
                name = str(entry.get("name") or entry.get("名字") or "").strip()
                role = str(entry.get("role") or entry.get("定位") or "").strip()
                arc = str(entry.get("arc") or entry.get("变化") or entry.get("作用") or "").strip()
            else:
                continue
            if name:
                characters.append(BookAnalysisCharacter(
                    name=_clip(name, 60), role=_clip(role, 120), arc=_clip(arc, 220),
                ))

    report = BookAnalysisReport(
        summary=_text_field(data, "summary", "overview", "总评", "总结", limit=1600),
        structure=_text_field(data, "structure", "plot", "结构", limit=1400),
        pacing=_text_field(data, "pacing", "rhythm", "节奏", limit=1200),
        characters=characters,
        hooks=_list_field(data, "hooks", "highlights", "爽点", "钩子", limit=12),
        style=_text_field(data, "style", "writing_style", "文风", limit=1200),
        techniques=_list_field(data, "techniques", "skills", "可借鉴技巧", "技巧", limit=12),
        advice=_list_field(data, "advice", "suggestions", "建议", "写作建议", limit=10),
    )
    has_content = any([
        report.summary, report.structure, report.pacing, report.characters,
        report.hooks, report.style, report.techniques, report.advice,
    ])
    if not has_content:
        raise ValueError("Analysis report contains no usable content")
    return report