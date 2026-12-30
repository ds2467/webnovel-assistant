"""B4: deterministic chapter checkup domain (style quant rules -> pass/warn/fail)."""

from __future__ import annotations

from app.contracts.style import StyleTargets
from app.domain.checkup import DEFAULT_BANNED_TERMS, build_checkup
from app.domain.text import count_words

NARRATIVE = [
    "他沿着长街走到尽头，在旧书摊前停下脚步。",
    "老板把账本推过来，又低头拨弄桌上的算盘。",
    "林岚接过那张收据，对着灯看了很久才开口。",
    "巷口的铁门半掩着，门轴响了一声又归于安静。",
    "苏晚把茶杯放回桌面，指尖在杯沿上停了一下。",
    "两个人隔着柜台站定，谁也没有先挪开视线。",
]
DIALOGUE = [
    "「昨晚那封信，你到底收到了没有。」",
    "「我没有收到，邮差今天上午才来过这儿。」",
    "「账本上写得清清楚楚，你还要怎么解释。」",
    "「那页纸不是我撕的，你可以去问看门的老人。」",
    "「好，那就现在去问，别等天黑再改口。」",
    "「你先坐下，我把那天的事从头说一遍。」",
]
SHORTS = ["门开了。", "他没回头。", "灯灭了。", "雨停了。", "风很大。", "桌子响了。", "有人笑了。"]


def good_body(*, with_dialogue: bool = True, with_shorts: bool = True) -> str:
    """A clean chapter that satisfies every deterministic rule."""

    narrative_paragraphs: list[str] = []
    words = 0
    index = 0
    while words < 1450:
        paragraph = NARRATIVE[index % len(NARRATIVE)] + NARRATIVE[(index + 1) % len(NARRATIVE)]
        narrative_paragraphs.append(paragraph)
        words += count_words(paragraph)
        index += 1
    dialogue_paragraphs: list[str] = []
    dialogue_words = 0
    index = 0
    while with_dialogue and dialogue_words < 700:
        paragraph = DIALOGUE[index % len(DIALOGUE)]
        dialogue_paragraphs.append(paragraph)
        dialogue_words += count_words(paragraph)
        index += 1
    lines: list[str] = []
    for position in range(max(len(narrative_paragraphs), len(dialogue_paragraphs))):
        if position < len(narrative_paragraphs):
            lines.append(narrative_paragraphs[position])
        if position < len(dialogue_paragraphs):
            lines.append(dialogue_paragraphs[position])
        if with_shorts and position < len(SHORTS):
            lines.append(SHORTS[position])
    return "\n".join(lines)


def find_item(outcome, code: str):
    return next(item for item in outcome.items if item.code == code)


def test_clean_chapter_passes_all_rules_and_verdict_is_pass():
    body = good_body()
    outcome = build_checkup(body)
    assert len(outcome.items) == 12
    assert [item.code for item in outcome.items] == [
        "S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S22", "S21", "D1",
    ]
    assert all(item.status == "pass" for item in outcome.items), [
        (item.code, item.status, item.value) for item in outcome.items
    ]
    assert outcome.counts.pass_count == 12
    assert outcome.counts.warn_count == 0 and outcome.counts.fail_count == 0
    assert outcome.verdict == "pass"
    assert outcome.applied_targets and "默认量化规则" in outcome.applied_targets[0]
    for item in outcome.items:
        assert item.name and item.value and item.target


def test_word_count_rule_uses_pass_warn_fail_bands():
    short = "门开了。\n" * 10
    outcome = build_checkup(short)
    item = find_item(outcome, "S0")
    assert item.status == "fail" and item.veto is True
    assert item.value == f"{count_words(short)} 字"

    # 从合格文本里删掉一部分对话段，让字数落进警告带（1890–2099）
    body = good_body()
    lines = body.split("\n")
    trimmed = list(lines)
    while count_words("\n".join(trimmed)) >= 2060:
        for index in range(len(trimmed) - 1, -1, -1):
            if trimmed[index].startswith("「") and len(trimmed[index]) > 12:
                trimmed.pop(index)
                break
        else:
            break
    warn_body = "\n".join(trimmed)
    assert 1890 <= count_words(warn_body) < 2100
    warn_item = find_item(build_checkup(warn_body), "S0")
    assert warn_item.status == "warn"
    assert "低于 2100 字" in warn_item.advice

    long_body = good_body() + "\n" + "\n".join(
        NARRATIVE[index % len(NARRATIVE)] for index in range(45)
    )
    assert count_words(long_body) > 2860
    assert find_item(build_checkup(long_body), "S0").status == "fail"


def test_dialogue_ratio_and_short_paragraph_rules():
    no_dialogue = good_body(with_dialogue=False)
    dialogue_item = find_item(build_checkup(no_dialogue), "D1")
    assert dialogue_item.status == "fail" and dialogue_item.veto is True
    assert dialogue_item.value == "0.0%"

    no_shorts = good_body(with_shorts=False)
    shorts_item = find_item(build_checkup(no_shorts), "S3")
    assert shorts_item.status == "fail" and shorts_item.veto is True
    assert shorts_item.value == "0 处"


def test_banned_terms_include_defaults_and_style_profile_terms():
    body = good_body() + "\n他忍不住笑了。\n"
    outcome = build_checkup(body)
    item = find_item(outcome, "S6")
    assert item.status == "warn"
    assert "忍不住×1" in item.value

    custom_body = good_body() + "\n老铁推门进来。\n"
    custom = build_checkup(custom_body, banned_terms=["老铁"])
    custom_item = find_item(custom, "S6")
    assert custom_item.status == "warn"
    assert "老铁×1" in custom_item.value
    assert any("风格档案禁用词：1 个" in line for line in custom.applied_targets)
    assert "忍不住" in DEFAULT_BANNED_TERMS

    for term in DEFAULT_BANNED_TERMS:
        assert term  # sanity: term list is non-empty


def test_direct_emotion_naming_and_not_but_structures():
    once = build_checkup(good_body() + "\n他很愤怒。\n")
    emotion_item = find_item(once, "S8")
    assert emotion_item.status == "warn"
    assert emotion_item.value == "1 处"

    repeated = build_checkup(good_body() + "\n" + "\n".join(["她很生气。", "他很难过。", "我很失望。"]))
    assert find_item(repeated, "S8").status == "fail"

    structures = build_checkup(
        good_body() + "\n" + "\n".join(
            ["这不是结束，而是开始。"] * 5
        )
    )
    assert find_item(structures, "S7").status == "fail"
    assert find_item(structures, "S7").value == "5 处"


def test_simile_count_and_scenery_opening_rules():
    scenery = build_checkup("月光落在窗台上。\n" + good_body())
    opening = find_item(scenery, "S21")
    assert opening.status == "fail"
    assert opening.value == "以景物开场"
    assert "人物动作" in opening.advice

    similes = build_checkup(
        good_body() + "\n" + "\n".join(["他的手像石头一样冷。"] * 3)
    )
    simile_item = find_item(similes, "S22")
    assert simile_item.status == "fail" and simile_item.veto is True
    assert simile_item.value == "3 处"


def test_long_sentences_and_long_paragraphs_rules():
    long_sentence = "他" + "沿着长街一直向前走" * 5 + "。"
    assert count_words(long_sentence) > 45
    body = good_body() + "\n" + "\n".join([long_sentence] * 6)
    long_sentences = find_item(build_checkup(body), "S2")
    assert long_sentences.status == "fail"

    long_paragraph = "".join([long_sentence] * 4)
    assert count_words(long_paragraph) > 150
    paragraph_body = good_body() + "\n" + long_paragraph + "\n" + long_paragraph + "\n" + long_paragraph
    long_paragraphs = find_item(build_checkup(paragraph_body), "S4")
    assert long_paragraphs.status == "fail"
    assert long_paragraphs.value == "3 段超 150 字"


def test_style_profile_targets_override_defaults():
    outcome = build_checkup(
        good_body(),
        targets=StyleTargets(avg_sentence_chars=10, dialogue_ratio=0.8),
    )
    assert find_item(outcome, "S1").status == "fail"
    assert find_item(outcome, "D1").status == "fail"
    assert any("平均句长目标：10 字" in line for line in outcome.applied_targets)
    assert any("对话占比目标：80%" in line for line in outcome.applied_targets)


def test_verdict_warn_when_only_warnings_exist():
    outcome = build_checkup(good_body() + "\n他忍不住笑了。\n")
    assert outcome.counts.warn_count == 1
    assert outcome.counts.fail_count == 0
    assert outcome.verdict == "warn"
