"""Built-in starter prompt templates shipped with the local studio library.

They are ordinary editable PromptCard records seeded on first launch. IDs are
deterministic so "restore built-in templates" only adds missing ones and never
duplicates or overwrites the author's edits.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from app.models import PromptCard

_BUILTIN_UPDATED_AT = datetime(2026, 1, 1, tzinfo=timezone.utc)

_TEMPLATES: tuple[tuple[str, str, str], ...] = (
    (
        "内置·三幕卷纲模板",
        "大纲",
        "请根据下面的作品信息，写一份可直接拆章的三幕卷纲。\n"
        "【作品名】：\n【题材 / 目标读者】：\n【主角与核心欲望】：\n【主要阻力】：\n"
        "要求：\n1. 先写一句话故事内核与全书爽点/情绪曲线；\n"
        "2. 按三幕列出关键转折、伏笔和回收点；\n"
        "3. 每幕给出建议章数区间与节奏提示；\n4. 不替我写正文，只给结构方案和需要我确认的选择。",
    ),
    (
        "内置·黄金三章开头模板",
        "开头",
        "请为下面的设定设计 3 个不同的开篇方案，每个方案 300 字以内。\n"
        "【作品名】：\n【主角】：\n【第一章要发生的核心事件 / 冲突】：\n"
        "要求：第一段就出现人物、处境和不安定感；用行动和对白交代信息，少用背景说明；"
        "每个方案结尾留一个明确的追读钩子；最后列出各方案的取舍建议。",
    ),
    (
        "内置·单章场景细纲模板",
        "大纲",
        "请把这一章拆成 2–4 个场景的细纲，不要写正文。\n"
        "【当前章目标】：\n【上一章结尾】：\n【本章必须出现的人物】：\n【不能提前揭露的信息】：\n"
        "每个场景请给出：地点与出场人物、场景目的、3–5 个动作节拍、冲突或阻力、"
        "场景结尾的转折/钩子。最后检查：本章是否推进了主线或人物关系？",
    ),
    (
        "内置·主角小传模板",
        "人设",
        "请补全这位主角的人物小传，未知项标成「待作者确认」，不要擅自定死关键设定。\n"
        "【姓名 / 年龄 / 身份】：\n【想要什么】：\n【为什么现在必须行动】：\n【最大的弱点或恐惧】：\n"
        "输出：一句话人设、外在欲望与内在需求、说话方式与口头禅倾向、三个能体现性格的具体行为、"
        "人物弧光可能走向、写作时最容易写崩的 2 个风险。",
    ),
    (
        "内置·章节正文草稿模板",
        "正文",
        "请按下面的章卡写一章正文草稿，先只写场景与动作，不急着下结论。\n"
        "【本章目标】：\n【冲突】：\n【出场人物与关系】：\n【必须保留的信息】：\n【结尾钩子】：\n"
        "要求：人称与时态统一；对白贴合人物；每段只推进一个动作或信息；"
        "不要复述前文摘要；不确定的设定用【待确认】标出，写完另列一份疑问清单。",
    ),
    (
        "内置·去 AI 味润色模板",
        "润色",
        "请润色下面的段落，目标是更像自然的人类写作，而不是堆砌辞藻。\n"
        "【原文】：\n\n要求：删除空泛副词、套话和重复的总结句；把抽象情绪改成动作、感官或对白；"
        "保持原意、事实、人称和大致篇幅不变；不要新增情节或人物；"
        "先给润色稿，再用 3 条以内说明主要改动。",
    ),
    (
        "内置·拆书结构拆解模板",
        "拆书",
        "请把下面这段参考文本拆成可复用的写作方法，不要大段复述原文。\n"
        "【参考文本】：\n\n输出：\n1. 一句话概括它抓住读者的核心钩子；\n"
        "2. 结构节奏（信息释放、冲突升级、章末钩子）；\n3. 人物出场与对白技巧；\n"
        "4. 语言风格特征（只概括特征，不摘抄原句）；\n5. 3 条我可以立刻用在自己作品里的做法。",
    ),
    (
        "内置·参考文风提取模板",
        "文风",
        "请分析下面这段参考文本的写法风格，整理成一份「文风指南」，供我之后写作时参考。\n"
        "【参考文本】：\n\n只分析写作特征，不保存、不摘抄原句，不复述人物和情节，也不指向现实中的具体作家。\n"
        "请分别说明：叙事视角与距离、句式与节奏、用词与修辞、对白特点、氛围与感官细节、"
        "可借鉴的 3–5 个手法、模仿时容易走偏的 2–3 个地方。",
    ),
)


def builtin_prompt_cards() -> list[PromptCard]:
    """Build fresh PromptCard models for the shipped template pack."""

    cards: list[PromptCard] = []
    for index, (title, category, content) in enumerate(_TEMPLATES, start=1):
        digest = hashlib.sha256(f"shimo-builtin-prompt-{index}".encode("utf-8")).hexdigest()[:32]
        cards.append(PromptCard(
            id=f"prompt-{digest}",
            title=title,
            category=category,
            content=content,
            updated_at=_BUILTIN_UPDATED_AT,
            builtin=True,
        ))
    return cards


def builtin_prompt_ids() -> list[str]:
    return [card.id for card in builtin_prompt_cards()]