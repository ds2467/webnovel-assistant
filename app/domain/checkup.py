"""B4: deterministic chapter checkup built from docs/方法论净版/05-风格量化规则.

Only rules that can be measured reproducibly on plain text are evaluated here:
word count, sentence length, long/short sentences, paragraph length, banned
opening words / banned terms, "不是……而是……" structures, directly named
emotions, simile count, scenery opening and dialogue ratio. Semantic items
(inner monologue ratio, warmth, subtext, adjectives per 1k words) stay with
human / AI review and are called out in the report note.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from statistics import mean

from app.contracts.checkup import (
    CheckupCounts,
    CheckupItem,
    CheckupStatus,
    CheckupVerdict,
)
from app.contracts.style import StyleTargets
from app.domain.style import split_sentences
from app.domain.text import count_words

DEFAULT_BANNED_TERMS: tuple[str, ...] = (
    "不禁",
    "忍不住",
    "嘴角勾起一抹弧度",
    "眼中闪过一丝",
    "心中五味杂陈",
    "如释重负",
)

EMOTION_WORDS: tuple[str, ...] = (
    "愤怒", "生气", "开心", "高兴", "难过", "悲伤", "害怕", "恐惧", "紧张",
    "焦虑", "激动", "失望", "委屈", "震惊", "惊讶", "兴奋", "痛苦", "绝望",
    "愧疚", "心虚", "得意", "满足", "烦躁", "无助",
)

CHECKUP_NOTE = (
    "体检为本地确定性规则（不调用模型），结果只作自检提示，不阻止保存与发布；"
    "内心戏占比、温度、潜台词、形容词密度等需人工或 AI 审读的条目不在自动体检范围内。"
)

WORD_MIN = 2100
WORD_MAX = 2600
AVG_SENTENCE_MIN = 15
AVG_SENTENCE_MAX = 24
LONG_SENTENCE_CHARS = 45
SHORT_SENTENCE_CHARS = 8
PARAGRAPH_LIMIT_CHARS = 150
DIALOGUE_MIN = 0.30
DIALOGUE_MAX = 0.45

_SCENERY_OPENING = re.compile(
    r"^(月光|夕阳|晨风|细雨|天空|阳光|夜色|晚霞|微风|乌云|雨丝|清晨|黄昏|夜幕|风中|雨夜)"
)
_SENTENCE_START_BANNED = re.compile(r"^(仿佛|彷佛|似乎|好像|犹如)")
_SIMILE = re.compile(r"好像|仿佛|如同|犹如|宛如|好似|像")
_NOT_BUT = re.compile(r"不是[^。！？!?\n]{0,30}?而是")
_EMOTION = re.compile(
    r"(?:他们|她们|大家|众人|他|她|我)[^，。！？!?\n]{0,4}"
    r"(?:很|非常|十分|格外|极其|有些|有点|无比|特别|感到|觉得)?"
    r"(?:" + "|".join(EMOTION_WORDS) + r")"
)
_DIALOGUE_SPAN = re.compile(r"[「『“\"'](.*?)[」』”\"']", re.DOTALL)
_OPENING_QUOTE = re.compile(r"^[「『“\"']")


@dataclass(frozen=True)
class CheckupOutcome:
    items: list[CheckupItem] = field(default_factory=list)
    counts: CheckupCounts = field(default_factory=lambda: CheckupCounts())
    verdict: CheckupVerdict = "pass"
    applied_targets: list[str] = field(default_factory=list)


def _paragraphs(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"\n+", text) if part.strip()]


def _dialogue_words(text: str) -> int:
    return sum(count_words(match.group(1)) for match in _DIALOGUE_SPAN.finditer(text))


def _is_dialogue_paragraph(paragraph: str, words: int) -> bool:
    if words <= 0:
        return False
    if _OPENING_QUOTE.match(paragraph):
        return True
    return _dialogue_words(paragraph) >= words * 0.5


def _band(
    count: int,
    *,
    pass_max: int,
    warn_max: int,
    pass_advice: str = "",
    warn_advice: str,
    fail_advice: str,
) -> tuple[CheckupStatus, str]:
    """Classify an upper-bound rule (count <= pass_max -> pass, etc.)."""

    if count <= pass_max:
        return "pass", pass_advice
    if count <= warn_max:
        return "warn", warn_advice
    return "fail", fail_advice


def build_checkup(
    body: str,
    *,
    banned_terms: list[str] | tuple[str, ...] = (),
    targets: StyleTargets | None = None,
) -> CheckupOutcome:
    text = body or ""
    items: list[CheckupItem] = []
    applied_targets: list[str] = []
    style_targets = targets or StyleTargets()

    paragraphs = _paragraphs(text)
    sentences = split_sentences(text)
    sentence_lengths = [count_words(sentence) for sentence in sentences if count_words(sentence) > 0]
    words = count_words(text)

    # --- S0 单章字数 -----------------------------------------------------
    if WORD_MIN <= words <= WORD_MAX:
        s0_status: CheckupStatus = "pass"
        s0_advice = ""
    elif WORD_MIN - 210 <= words <= WORD_MAX + 260:
        s0_status = "warn"
        s0_advice = (
            "略低于 2100 字：确认是否没写够一个完整事件。"
            if words < WORD_MIN
            else "略超出 2600 字：检查是否有可删的注水段落。"
        )
    else:
        s0_status = "fail"
        s0_advice = (
            "字数明显不足：一章应承载一个完整事件，写到 2100 字以上。"
            if words < WORD_MIN
            else "字数明显超出：逐段检查是否在解释而非发生，砍掉 300 字后是否影响情节。"
        )
    items.append(CheckupItem(
        code="S0", name="单章字数", status=s0_status, value=f"{words} 字",
        target="2100–2600 字", advice=s0_advice, veto=True,
    ))

    # --- S1 平均句长 -----------------------------------------------------
    avg = round(mean(sentence_lengths), 1) if sentence_lengths else 0.0
    if style_targets.avg_sentence_chars:
        goal = float(style_targets.avg_sentence_chars)
        applied_targets.append(f"平均句长目标：{goal:g} 字（±3）")
        diff = abs(avg - goal)
        if diff <= 3:
            s1_status: CheckupStatus = "pass"
            s1_advice = ""
        elif diff <= 6:
            s1_status = "warn"
            s1_advice = f"平均句长偏离风格目标 {goal:g} 字约 {diff:.1f} 字，可长短句交替微调。"
        else:
            s1_status = "fail"
            s1_advice = f"平均句长明显偏离风格目标 {goal:g} 字，检查是否通篇长句或通篇碎句。"
        s1_target = f"目标 {goal:g} 字（±3）"
    else:
        if AVG_SENTENCE_MIN <= avg <= AVG_SENTENCE_MAX:
            s1_status = "pass"
            s1_advice = ""
        elif (12 <= avg < AVG_SENTENCE_MIN) or (AVG_SENTENCE_MAX < avg <= 27):
            s1_status = "warn"
            s1_advice = "平均句长略偏边界，适当拆长句或合并碎句。"
        else:
            s1_status = "fail"
            s1_advice = "平均句长偏离 15–24 字：长句拆短，碎句合并。"
        s1_target = "15–24 字"
    items.append(CheckupItem(
        code="S1", name="平均句长", status=s1_status, value=f"{avg} 字",
        target=s1_target, advice=s1_advice,
    ))

    # --- S2 长句（>45 字） ------------------------------------------------
    long_count = sum(1 for length in sentence_lengths if length > LONG_SENTENCE_CHARS)
    s2_status, s2_advice = _band(
        long_count, pass_max=3, warn_max=5,
        pass_advice="",
        warn_advice="长句超过 3 处，检查是否都承担关键转折或环境转折，其余拆短。",
        fail_advice="长句过多：优先拆开只用于修饰的长句。",
    )
    items.append(CheckupItem(
        code="S2", name="长句（>45 字）", status=s2_status, value=f"{long_count} 处",
        target="每章 ≤3 处", advice=s2_advice,
    ))

    # --- S3 短句独立成段（≤8 字） -----------------------------------------
    short_para_count = sum(
        1 for paragraph in paragraphs if 0 < count_words(paragraph) <= SHORT_SENTENCE_CHARS
    )
    if short_para_count >= 7:
        s3_status: CheckupStatus = "pass"
        s3_advice = ""
    elif short_para_count >= 5:
        s3_status = "warn"
        s3_advice = "短句独立成段偏少，转折与停顿处可拆出独立短段。"
    else:
        s3_status = "fail"
        s3_advice = "短句独立成段不足 7 处：把关键动作、转折拆成独立成段的短句。"
    items.append(CheckupItem(
        code="S3", name="短句独立成段", status=s3_status, value=f"{short_para_count} 处",
        target="每章 ≥7 处", advice=s3_advice, veto=True,
    ))

    # --- S4 段落长度（对话段除外） ----------------------------------------
    long_paragraphs = [
        paragraph for paragraph in paragraphs
        if count_words(paragraph) > PARAGRAPH_LIMIT_CHARS
        and not _is_dialogue_paragraph(paragraph, count_words(paragraph))
    ]
    s4_status, s4_advice = _band(
        len(long_paragraphs), pass_max=0, warn_max=2,
        pass_advice="",
        warn_advice="出现超过 150 字的长段落，压到 3 行以内或按动作/对话拆分。",
        fail_advice="长段落过多：逐段拆分，环境与心理描写压缩到 1 行。",
    )
    items.append(CheckupItem(
        code="S4", name="段落长度（对话段除外）", status=s4_status,
        value=f"{len(long_paragraphs)} 段超 150 字", target="0 段",
        advice=s4_advice,
    ))

    # --- S5 禁用起句 -----------------------------------------------------
    start_hits = [sentence for sentence in sentences if _SENTENCE_START_BANNED.match(sentence)]
    s5_status, s5_advice = _band(
        len(start_hits), pass_max=0, warn_max=1,
        pass_advice="",
        warn_advice="有句子以「仿佛/似乎/好像/犹如」起句，改为陈述句。",
        fail_advice="多处以「仿佛/似乎/好像/犹如」起句：删掉比喻，直接陈述。",
    )
    items.append(CheckupItem(
        code="S5", name="禁用起句", status=s5_status, value=f"{len(start_hits)} 处",
        target="0 处（仿佛/似乎/好像/犹如）", advice=s5_advice,
    ))

    # --- S6 禁用词 -------------------------------------------------------
    terms: list[str] = []
    for term in [*DEFAULT_BANNED_TERMS, *banned_terms]:
        cleaned = str(term).strip()
        if cleaned and cleaned not in terms:
            terms.append(cleaned)
    hits: list[str] = []
    hit_count = 0
    for term in terms:
        found = text.count(term)
        if found:
            hits.append(f"{term}×{found}")
            hit_count += found
    if banned_terms:
        applied_targets.append(f"风格档案禁用词：{len([t for t in banned_terms if str(t).strip()])} 个")
    s6_status, s6_advice = _band(
        hit_count, pass_max=0, warn_max=2,
        pass_advice="",
        warn_advice="命中禁用词，替换为具体动作或陈述。",
        fail_advice="禁用词命中较多：逐处替换为具体动作/陈述，或删去修饰。",
    )
    items.append(CheckupItem(
        code="S6", name="禁用词", status=s6_status,
        value=f"{hit_count} 处" + (f"（{'、'.join(hits)}）" if hits else ""),
        target="0 处", advice=s6_advice,
    ))

    # --- S7 「不是……而是……」结构 ----------------------------------------
    not_but_count = len(_NOT_BUT.findall(text))
    s7_status, s7_advice = _band(
        not_but_count, pass_max=2, warn_max=4,
        pass_advice="",
        warn_advice="「不是……而是……」略多（每章 ≤2 处），改为直接陈述。",
        fail_advice="「不是……而是……」结构过多：改写成直陈句或动作。",
    )
    items.append(CheckupItem(
        code="S7", name="「不是……而是……」结构", status=s7_status,
        value=f"{not_but_count} 处", target="每章 ≤2 处", advice=s7_advice,
    ))

    # --- S8 情绪直接命名 -------------------------------------------------
    emotion_hits = _EMOTION.findall(text)
    s8_status, s8_advice = _band(
        len(emotion_hits), pass_max=0, warn_max=2,
        pass_advice="",
        warn_advice="直接命名情绪，改为动作、神态或台词外化。",
        fail_advice="多处直接命名情绪：逐处改为可看见的动作或直说的台词。",
    )
    items.append(CheckupItem(
        code="S8", name="情绪直接命名", status=s8_status, value=f"{len(emotion_hits)} 处",
        target="0 处（用动作外化）", advice=s8_advice,
    ))

    # --- S22 明喻（像/好像/仿佛/如同/犹如/宛如/好似） ---------------------
    simile_count = len(_SIMILE.findall(text))
    s22_status, s22_advice = _band(
        simile_count, pass_max=1, warn_max=2,
        pass_advice="",
        warn_advice="明喻略多（每章 ≤1 处），检查是否都可改为陈述。",
        fail_advice="明喻较多：白描优先，把比喻改成陈述句。",
    )
    items.append(CheckupItem(
        code="S22", name="明喻（像/好像/仿佛…）", status=s22_status,
        value=f"{simile_count} 处", target="每章 ≤1 处", advice=s22_advice, veto=True,
    ))

    # --- S21 禁止景物开场 -------------------------------------------------
    first_paragraph = paragraphs[0] if paragraphs else ""
    scenery_opening = bool(_SCENERY_OPENING.match(first_paragraph))
    items.append(CheckupItem(
        code="S21", name="禁止景物开场", status="fail" if scenery_opening else "pass",
        value="以景物开场" if scenery_opening else "非景物开场",
        target="动作/对话/反常起",
        advice="第一段改为人物动作、对话或反常事件开场，景物留到需要承担功能时再写。"
        if scenery_opening else "",
    ))

    # --- D1 对话占比 -----------------------------------------------------
    dialogue_words = _dialogue_words(text)
    ratio = round(dialogue_words / words, 4) if words else 0.0
    if style_targets.dialogue_ratio is not None:
        goal_ratio = float(style_targets.dialogue_ratio)
        applied_targets.append(f"对话占比目标：{goal_ratio * 100:.0f}%（±5 个百分点）")
        diff_ratio = abs(ratio - goal_ratio)
        if diff_ratio <= 0.05:
            d1_status: CheckupStatus = "pass"
            d1_advice = ""
        elif diff_ratio <= 0.10:
            d1_status = "warn"
            d1_advice = f"对话占比偏离风格目标 {goal_ratio * 100:.0f}%，略作增删。"
        else:
            d1_status = "fail"
            d1_advice = f"对话占比明显偏离风格目标 {goal_ratio * 100:.0f}%，检查是否叙事过闷或像剧本。"
        d1_target = f"目标 {goal_ratio * 100:.0f}%（±5 个百分点）"
    else:
        if DIALOGUE_MIN <= ratio <= DIALOGUE_MAX:
            d1_status = "pass"
            d1_advice = ""
        elif (0.25 <= ratio < DIALOGUE_MIN) or (DIALOGUE_MAX < ratio <= 0.50):
            d1_status = "warn"
            d1_advice = "对话占比接近边界：低于 30% 叙事过闷，高于 45% 像剧本。"
        else:
            d1_status = "fail"
            d1_advice = "对话占比偏离 30%–45%：过低就补关键对话，过高就把解释改成动作与事件。"
        d1_target = "30%–45%"
    items.append(CheckupItem(
        code="D1", name="对话占比", status=d1_status, value=f"{ratio * 100:.1f}%",
        target=d1_target, advice=d1_advice, veto=True,
    ))

    pass_count = sum(1 for item in items if item.status == "pass")
    warn_count = sum(1 for item in items if item.status == "warn")
    fail_count = sum(1 for item in items if item.status == "fail")
    counts = CheckupCounts(
        pass_count=pass_count, warn_count=warn_count, fail_count=fail_count
    )
    veto_failed = any(item.veto and item.status == "fail" for item in items)
    if fail_count > 0 or veto_failed:
        verdict: CheckupVerdict = "fail"
    elif warn_count > 0:
        verdict = "warn"
    else:
        verdict = "pass"
    if not applied_targets:
        applied_targets.append("未设置风格档案目标：按默认量化规则体检（字数 2100–2600、句长 15–24、对话占比 30%–45%）")
    return CheckupOutcome(
        items=items, counts=counts, verdict=verdict, applied_targets=applied_targets
    )


__all__ = [
    "CHECKUP_NOTE",
    "CheckupOutcome",
    "DEFAULT_BANNED_TERMS",
    "EMOTION_WORDS",
    "build_checkup",
]
