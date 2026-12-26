"""AI 生成「写作技能包」的提示词构造与结果解析。

技能包沿用插件市场的声明式契约（提示词模板 + 知识卡，不含任何可执行内容）：
作者用一段话描述想要的写作技能，模型返回一个 JSON 对象，这里把它清洗、
裁剪成合法的 :class:`PluginPackage` 预览。保存与安装仍走现有的插件市场通道。
"""

from __future__ import annotations

import re

from app.domain.json_extract import require_json_output
from app.domain.skill_import import pack_id_from_name, unique_pack_id
from app.models import (
    PluginKnowledgeItem,
    PluginPackage,
    PluginPromptItem,
)

SKILL_PROMPT_MAX_ITEMS = 4
SKILL_CARD_MAX_ITEMS = 6
SKILL_MAX_TAGS = 6
_TITLE_LIMIT = 120
_CATEGORY_LIMIT = 40
_TAG_LIMIT = 30
_CONTENT_LIMIT = 6000
_DESCRIPTION_LIMIT = 1000
_NAME_LIMIT = 120
_DEFAULT_TAG = "技能"
_DEFAULT_NAME = "写作技能"


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def build_skill_messages(idea: str) -> list[dict[str, str]]:
    """根据作者一句话需求构造生成技能包的对话消息。"""

    system = (
        "你是网文写作方法论的编辑。作者会用一段话描述想要的写作技能，"
        "你要把它整理成一个可以直接导入写作工作台的「技能包」：一份提示词模板 + 一组方法论知识卡。\n"
        "要求：\n"
        "1. name：不超过 20 字的技能名；description：不超过 120 字，说清解决什么写作问题、什么时候用。\n"
        "2. tags：2–4 个短标签，例如「女频」「悬念」「改稿」。\n"
        f"3. prompts：2–{SKILL_PROMPT_MAX_ITEMS} 条可以直接使用的提示词模板。每条要写清使用场景、"
        "分步骤的具体要求与输出格式，用中文；可以用 {{作品名}} 这样的占位符；"
        "不编造数据、案例或引文。\n"
        f"4. knowledge_cards：2–{SKILL_CARD_MAX_ITEMS} 张知识卡。每张讲清一条可操作的判断标准、"
        "检查清单或常见错误，篇幅 100–600 字，用中文。\n"
        "5. 只给通用方法论与写作步骤，不复制任何受版权保护的作品原文，不承诺具体成绩。\n"
        "只输出一个 JSON 对象，不要输出任何解释或 Markdown 代码块，格式：\n"
        '{"name":"…","description":"…","tags":["…"],'
        '"prompts":[{"title":"…","category":"…","content":"…"}],'
        '"knowledge_cards":[{"title":"…","tag":"…","content":"…"}]}'
    )
    user = f"作者的技能需求：\n{idea.strip()}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _clean_tags(value: object) -> list[str]:
    items: list[str] = []
    if isinstance(value, (list, tuple)):
        items = [str(item) for item in value]
    elif isinstance(value, str):
        items = re.split(r"[,，、;；/]", value)
    cleaned: list[str] = []
    for item in items:
        tag = _clip(str(item), _TAG_LIMIT)
        if tag and tag not in cleaned:
            cleaned.append(tag)
    return cleaned[:SKILL_MAX_TAGS]


def _unique_name(name: str, taken_names: set[str]) -> str:
    candidate = name
    counter = 2
    while candidate in taken_names:
        suffix = f"（{counter}）"
        candidate = name[: _NAME_LIMIT - len(suffix)].rstrip() + suffix
        counter += 1
    return candidate


def _parse_prompts(value: object) -> list[PluginPromptItem]:
    if not isinstance(value, list):
        return []
    prompts: list[PluginPromptItem] = []
    for raw in value:
        if not isinstance(raw, dict):
            continue
        title = _clip(str(raw.get("title") or ""), _TITLE_LIMIT)
        content = _clip(str(raw.get("content") or ""), _CONTENT_LIMIT)
        if not title or not content:
            continue
        prompts.append(PluginPromptItem(
            title=title,
            category=_clip(str(raw.get("category") or ""), _CATEGORY_LIMIT),
            content=content,
        ))
        if len(prompts) >= SKILL_PROMPT_MAX_ITEMS:
            break
    return prompts


def _parse_cards(value: object) -> list[PluginKnowledgeItem]:
    if not isinstance(value, list):
        return []
    cards: list[PluginKnowledgeItem] = []
    for raw in value:
        if not isinstance(raw, dict):
            continue
        title = _clip(str(raw.get("title") or ""), _TITLE_LIMIT)
        content = _clip(str(raw.get("content") or ""), _CONTENT_LIMIT)
        if not title or not content:
            continue
        tag = _clip(str(raw.get("tag") or _DEFAULT_TAG), _TAG_LIMIT) or _DEFAULT_TAG
        cards.append(PluginKnowledgeItem(title=title, tag=tag, content=content))
        if len(cards) >= SKILL_CARD_MAX_ITEMS:
            break
    return cards


def parse_skill_package(
    raw: str,
    *,
    idea: str,
    taken_ids: set[str],
    taken_names: set[str],
) -> PluginPackage:
    """把模型输出解析成 PluginPackage 预览；解析失败时抛 ValueError。"""

    try:
        data = require_json_output(raw, label="skill")
    except ValueError:
        raise
    if not isinstance(data, dict):
        raise ValueError("skill output is not a JSON object")

    name = _clip(str(data.get("name") or ""), _NAME_LIMIT) or _clip(idea, 20) or _DEFAULT_NAME
    name = _unique_name(name, taken_names)
    description = _clip(str(data.get("description") or ""), _DESCRIPTION_LIMIT)
    tags = _clean_tags(data.get("tags")) or [_DEFAULT_TAG]
    prompts = _parse_prompts(data.get("prompts"))
    cards = _parse_cards(data.get("knowledge_cards"))
    if not prompts and not cards:
        raise ValueError("skill package has no prompts or knowledge_cards")

    base_id = pack_id_from_name(name)
    return PluginPackage(
        id=unique_pack_id(base_id, taken_ids),
        name=name,
        version="1.0.0",
        author="",
        description=description,
        kind="pack",
        tags=tags,
        prompts=prompts,
        knowledge_cards=cards,
    )


__all__ = [
    "SKILL_CARD_MAX_ITEMS",
    "SKILL_PROMPT_MAX_ITEMS",
    "build_skill_messages",
    "parse_skill_package",
]