"""Reference-style imitation: built-in presets and model-extracted style guides.

This module is intentionally about *broad* style directions (diction, rhythm,
narration, atmosphere), never about copying a specific author's text. The model
only analyzes invisible style features; no reference sentence or plot is stored
in the resulting guide.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.models import StyleDocument, StyleImitationDraft, StylePreset

STYLE_PRESET_IDS: tuple[str, ...] = ("ancient", "urban", "suspense")

STYLE_PRESETS: dict[str, dict[str, str]] = {
    "ancient": {
        "label": "古风",
        "description": "典雅凝练、半文半白，重意象与器物细节，对白含蓄克制。",
        "directive": (
            "语言典雅凝练，半文半白但以现代读者顺畅阅读为先；多用意象、器物、"
            "节令与环境细节，句子长短错落，对白含蓄有分寸；避免堆砌生僻词、"
            "现代网络用语和空泛抒情。"
        ),
    },
    "urban": {
        "label": "都市",
        "description": "现代口语、节奏利落，生活细节具体，信息密度高。",
        "directive": (
            "使用自然的现代口语，节奏利落；画面贴近当下城市生活，细节具体"
            "（通勤、手机、职场、街区等），对白真实有潜台词，信息密度高；"
            "少用陈旧抒情套话和翻译腔。"
        ),
    },
    "suspense": {
        "label": "悬疑",
        "description": "叙述克制、线索留白，短句压迫感强，重视感官细节。",
        "directive": (
            "叙述克制，优先写感官与环境细节，用短句和停顿制造压迫感；线索点到为止，"
            "留白与误导并重，不提前解释谜底，不堆砌血腥猎奇，不替读者下结论。"
        ),
    },
}


def style_presets() -> list[StylePreset]:
    """Return the built-in style directions in stable display order."""

    return [
        StylePreset(id=pid, label=STYLE_PRESETS[pid]["label"],
                    description=STYLE_PRESETS[pid]["description"])
        for pid in STYLE_PRESET_IDS
    ]


def resolve_style_target(document: StyleDocument, target: str) -> tuple[str, str]:
    """Resolve ``preset:<id>`` or ``imitation:<id>`` into (label, directive)."""

    value = (target or "").strip()
    kind, _, item_id = value.partition(":")
    if kind == "preset" and item_id in STYLE_PRESETS:
        preset = STYLE_PRESETS[item_id]
        return preset["label"], preset["directive"]
    if kind == "imitation" and item_id in document.imitations:
        profile = document.imitations[item_id]
        parts = [profile.summary, profile.narrative, profile.sentences,
                 profile.diction, profile.dialogue, profile.atmosphere]
        techniques = [item for item in profile.techniques if item.strip()]
        avoid = [item for item in profile.avoid if item.strip()]
        lines = [part.strip() for part in parts if part and part.strip()]
        if techniques:
            lines.append("可借鉴手法：" + "；".join(techniques))
        if avoid:
            lines.append("避免：" + "；".join(avoid))
        lines.append("只学习上述风格特征，不照抄参考文本的句子、人物、设定或情节。")
        return profile.label, "\n".join(lines)
    from app.models import BusinessRuleError

    raise BusinessRuleError("请选择有效的文风目标（内置预设或已保存的参考文风）")


def build_style_imitation_messages(*, label: str, text: str) -> list[dict[str, str]]:
    """Ask the model for a compact, reusable style guide as strict JSON."""

    system = (
        "你是中文网文风格分析师。请只分析参考文本的写作风格特征，概括为可供作者"
        "模仿的写法指南，不要摘录或改写原文句子，不要复述人物、地名和具体情节，"
        "也不要指向任何现实中的具体作家。只输出一个 JSON 对象，不要代码块或解释。\n"
        "JSON 字段：summary（一句话总述）、narrative（叙事视角与距离）、"
        "sentences（句式与节奏）、diction（用词与修辞）、dialogue（对白特点）、"
        "atmosphere（氛围与感官）、techniques（可借鉴手法，字符串数组，3–6 条）、"
        "avoid（模仿时需避免的误区，字符串数组，2–4 条）。每个文本字段不超过 160 字。"
    )
    user = f"参考文风名称：{label.strip()}\n\n【参考文本】\n{text.strip()}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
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


def _extract_json(text: str) -> Any:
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
            pass
    return None


def _clean_text(value: Any, limit: int) -> str:
    text = str(value or "").strip()
    text = re.sub(r"\s+", " ", text)
    return text[:limit]


def _clean_list(value: Any, limit: int, item_limit: int = 60) -> list[str]:
    if not isinstance(value, list):
        return []
    cleaned: list[str] = []
    for item in value:
        text = _clean_text(item, item_limit)
        if text and text not in cleaned:
            cleaned.append(text)
        if len(cleaned) >= limit:
            break
    return cleaned


def parse_style_imitation(
    raw: str, *, label: str, source_hash: str,
) -> StyleImitationDraft:
    """Parse model output into a bounded draft; raise ValueError if unusable."""

    data = _extract_json(_strip_fences(raw))
    if not isinstance(data, dict):
        raise ValueError("style imitation response is not a JSON object")
    draft = StyleImitationDraft(
        label=label.strip()[:80],
        summary=_clean_text(data.get("summary"), 600),
        narrative=_clean_text(data.get("narrative"), 400),
        sentences=_clean_text(data.get("sentences"), 400),
        diction=_clean_text(data.get("diction"), 400),
        dialogue=_clean_text(data.get("dialogue"), 400),
        atmosphere=_clean_text(data.get("atmosphere"), 400),
        techniques=_clean_list(data.get("techniques"), 8),
        avoid=_clean_list(data.get("avoid"), 6),
        source_hash=source_hash,
    )
    if not any((draft.summary, draft.narrative, draft.sentences, draft.diction,
                draft.dialogue, draft.atmosphere, draft.techniques)):
        raise ValueError("style imitation response has no usable style fields")
    return draft