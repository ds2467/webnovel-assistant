"""Creative toolbox domain: golden opening, golden finger ideas, and names.

All three reuse the bounded book-metadata context (outline, settings, reference
materials, existing metadata; no chapter prose) and return advisory items only.
"""

from __future__ import annotations

import json
import re

from app.models import ContextPreview, CreativeSuggestion

DEFAULT_COUNTS = {"opening": 3, "golden_finger": 4, "names": 12, "outline": 2}
KIND_LABELS = {
    "opening": "黄金开篇",
    "golden_finger": "金手指 / 脑洞",
    "names": "名字",
    "outline": "大纲",
}


def build_creative_messages(
    preview: ContextPreview, *, kind: str, instruction: str = "", count: int = 3
) -> list[dict[str, str]]:
    context_text = "\n\n".join(f"【{block.label}】\n{block.text}" for block in preview.blocks)
    extra = (instruction or "").strip()
    if kind == "opening":
        system = (
            "你是网文黄金开篇策划，熟悉番茄、七猫等平台的留存逻辑。"
            "根据作品现状、大纲与设定，写吸引读者继续读下去的开篇正文候选。"
            "每个候选约 250–400 字：第一段就抛出冲突、悬念、反差或强情绪钩子，"
            "用具体场景和动作推进，不写设定说明书，不写标题，不空泛抒情。"
            "不同候选采用不同的开篇切入（如危机开局、反差开局、悬念开局、对话开局）。"
            f"请严格输出 JSON：{{\"items\":[{{\"text\":\"开篇正文\",\"note\":\"钩子与适配卖点，一句话\"}}]}}，"
            f"共 {count} 条，不要输出 JSON 以外的任何解释。"
        )
        user_prefix = "请为这部作品写黄金开篇候选。"
    elif kind == "golden_finger":
        system = (
            "你是网文金手指与脑洞策划助手。根据作品现状、大纲与设定，给出新颖、"
            "可持续制造冲突和爽点的金手指 / 核心脑洞方案。每条方案要包含：名称、"
            "核心能力或设定、明确的限制或代价、能持续制造的冲突与升级空间；"
            "避免无敌无代价的万能设定，避免与已有设定冲突，不同方案在类型上拉开差异。"
            f"请严格输出 JSON：{{\"items\":[{{\"text\":\"名称：设定、限制与冲突（约100–220字）\",\"note\":\"爽点与契合一话\"}}]}}，"
            f"共 {count} 条，不要输出 JSON 以外的任何解释。"
        )
        user_prefix = "请为这部作品生成金手指 / 脑洞方案。"
    elif kind == "outline":
        system = (
            "你是网文大纲策划助手，熟悉番茄、七猫等平台的长篇节奏。"
            "根据作者提供的作品现状、想法、大纲与设定，生成可直接指导分卷与章节写作的整书大纲候选。"
            "每个候选按「第X卷 卷名：卷目标与主要冲突」开头，卷内用「第X章 章节名：本章目标、冲突与钩子」列 4–8 章；"
            "整体要有清晰的起承转合、主线推进、阶段爽点与卷末钩子，不写正文，不写空泛评价，"
            "不偏离设定，不同候选在开局切入、节奏或主线侧重点上拉开差异。"
            f"请严格输出 JSON：{{\"items\":[{{\"text\":\"完整大纲文本（可换行）\",\"note\":\"结构特点与适配卖点，一句话\"}}]}}，"
            f"共 {count} 条，不要输出 JSON 以外的任何解释。"
        )
        user_prefix = "请为这部作品生成整书大纲候选。"
    else:
        system = (
            "你是网文起名助手。根据作品现状、大纲与设定，以及作者的具体要求生成名字。"
            "默认生成角色名；如果作者明确要求地名、宗门、招式、法宝、书名等，则按要求生成。"
            "名字要朗朗上口、字数精炼（一般 2–4 字），不同名字风格拉开差异，避免谐音尴尬和互相雷同。"
            f"请严格输出 JSON：{{\"items\":[{{\"text\":\"名字\",\"note\":\"寓意、气质与适配角色/用途，一句话\"}}]}}，"
            f"共 {count} 条，不要输出 JSON 以外的任何解释。"
        )
        user_prefix = "请生成名字候选。"

    user_parts = [user_prefix]
    if extra:
        user_parts.append(f"作者具体要求：{extra}")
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
                return json.loads(text[start:end + 1])
            except ValueError:
                continue
    return None


def _fallback_items(raw: str, kind: str) -> list[CreativeSuggestion]:
    if kind == "outline":
        cleaned = raw.strip()
        return [CreativeSuggestion(text=cleaned[:6000], note="")] if len(cleaned) >= 30 else []
    if kind == "opening":
        chunks = [chunk.strip() for chunk in re.split(r"\n\s*\n", raw.strip()) if chunk.strip()]
        items: list[CreativeSuggestion] = []
        for chunk in chunks:
            cleaned = re.sub(r"^(?:开篇)?\s*[0-9一二三四五六七八九十]+\s*[.、:：)）]\s*", "", chunk).strip()
            if len(cleaned) >= 30:
                items.append(CreativeSuggestion(text=cleaned[:1600], note=""))
        return items

    items = []
    for line in raw.splitlines():
        cleaned = re.sub(
            r"^\s*(?:[-*·•]|[0-9]+[.、)）]|[一二三四五六七八九十]+[、.])\s*", "", line
        ).strip()
        cleaned = cleaned.strip("《》\"“”")
        if not cleaned:
            continue
        note = ""
        for sep in ("｜", "|", "——", "—", "：", ":"):
            if kind != "opening" and sep in cleaned:
                head, tail = cleaned.split(sep, 1)
                if kind == "names":
                    if head.strip() and len(head.strip()) <= 16 and len(tail.strip()) <= 160:
                        cleaned, note = head.strip(), tail.strip()
                        break
                elif head.strip() and len(head.strip()) <= 80 and len(tail.strip()) <= 200:
                    cleaned, note = head.strip(), tail.strip()
                    break
        max_len = 80 if kind == "names" else 400
        if 1 <= len(cleaned) <= max_len:
            items.append(CreativeSuggestion(text=cleaned, note=note[:160]))
    return items


def parse_creative_items(raw: str, *, kind: str, count: int) -> list[CreativeSuggestion]:
    """Parse JSON items, tolerating fences and numbered plain-text fallbacks."""

    text = _strip_fences(raw)
    data = _extract_json(text)
    items: list[CreativeSuggestion] = []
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
                value = str(
                    entry.get("text") or entry.get("title") or entry.get("content")
                    or entry.get("name") or ""
                ).strip()
                note = str(entry.get("note") or entry.get("reason") or "").strip()
            else:
                continue
            if not value:
                continue
            if kind == "names":
                value = value.strip("《》\"“”")
                if len(value) > 40:
                    continue
            elif kind == "opening":
                value = value[:1600]
            elif kind == "outline":
                value = value[:6000]
            else:
                value = value[:400]
            items.append(CreativeSuggestion(text=value, note=note[:160]))
    if not items:
        items = _fallback_items(text, kind)
    if not items:
        raise ValueError("No usable creative items found")
    return items[:count]