"""Unit tests for the pure rule-based cold-start extractor."""

from app.domain.cold_start import scan_candidates
from app.models import ColdStartCategory, SettingEntryType


def test_抽取人物地名与功法_按词频排序():
    body = (
        "林澈走出青云宗。林澈说道：此地乃苍云城。\n"
        "林澈修炼青云诀。青云宗的弟子说林澈厉害。\n"
        "苍云城很大，林澈来自苍云城。林澈又修炼青云诀。\n"
    )
    result = scan_candidates([body], set(), set(), min_count=2)
    names = {item.name: item for item in result.candidates}
    assert "林澈" in names
    assert names["林澈"].category == ColdStartCategory.CHARACTER
    assert names["林澈"].type == SettingEntryType.CHARACTER
    assert "青云宗" in names
    assert names["青云宗"].category == ColdStartCategory.FACTION
    assert "苍云城" in names
    assert names["苍云城"].category == ColdStartCategory.PLACE
    assert "青云诀" in names
    assert names["青云诀"].category == ColdStartCategory.SKILL
    # 林澈 appears most often and must rank first.
    assert result.candidates[0].name == "林澈"


def test_低于最小词频的候选被过滤():
    body = "林澈说道。幽幽山很高。"
    result = scan_candidates([body], set(), set(), min_count=3)
    assert result.candidates == []


def test_已入库与已忽略的候选不出现():
    body = "林澈说道。林澈问道。林澈笑了。"
    result = scan_candidates(
        [body], {"林澈"}, {"别的名字"}, min_count=2
    )
    assert all(item.name != "林澈" for item in result.candidates)


def test_只产出候选_附带上下文样例与稳定键():
    body = "青云宗的陈先生说道。陈先生来自青云宗。"
    result = scan_candidates([body], set(), set(), min_count=2)
    by_name = {item.name: item for item in result.candidates}
    assert "陈先生" in by_name
    candidate = by_name["陈先生"]
    assert candidate.samples and candidate.samples[0]
    assert candidate.key.startswith("n-")
    assert len(candidate.key) == len("n-") + 12


def test_空正文_返回空候选且计数为零():
    result = scan_candidates(["", "   "], set(), set())
    assert result.candidates == []
    assert result.chapters_scanned == 2
    assert result.words_scanned == 0
