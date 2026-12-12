"""Unit tests for the S1 outline & chapter-card parser, serializer and validator."""

import pytest

from app.domain.outline import (
    outline_source_hash,
    parse_card,
    parse_outline,
    serialize_card,
    serialize_outline,
    validate_card_refs,
    validate_outline,
)
from app.models import ChapterCard, ChapterCardStatus


SAMPLE_OUTLINE = """# 大纲

## 卷一 | 雾都初起

林岚来到雾都，卷入连环失踪案。

### 第01章 | 雾中来客

林岚抵达雾都，接手第一桩失踪案。

### 第02章 | 旧港线索

在旧港发现关键证物。

## 卷二 | 暗流

真相逐渐浮出水面。

### 第03章 | 深入

林岚遭遇阻击。
"""


def test_空大纲_解析为空文档() -> None:
    document = parse_outline("# 大纲\n")
    assert document.volumes == []


def test_解析大纲_卷章节层级与简介正确() -> None:
    document = parse_outline(SAMPLE_OUTLINE)
    assert len(document.volumes) == 2
    first = document.volumes[0]
    assert first.title == "卷一 | 雾都初起"
    assert "连环失踪案" in first.summary
    assert len(first.chapters) == 2
    assert first.chapters[0].title == "第01章 | 雾中来客"
    assert "失踪案" in first.chapters[0].summary
    assert document.volumes[1].title == "卷二 | 暗流"
    assert len(document.volumes[1].chapters) == 1


def test_大纲往返序列化_内容一致() -> None:
    document = parse_outline(SAMPLE_OUTLINE)
    roundtrip = parse_outline(serialize_outline(document))
    assert [v.title for v in roundtrip.volumes] == [v.title for v in document.volumes]
    assert roundtrip.volumes[0].summary.strip() == document.volumes[0].summary.strip()
    assert [c.title for c in roundtrip.volumes[0].chapters] == [
        c.title for c in document.volumes[0].chapters
    ]
    assert roundtrip.volumes[0].chapters[1].summary.strip() == "在旧港发现关键证物。"


def test_章节无所属卷_拒绝() -> None:
    broken = """# 大纲

### 第01章 | 雾中来客

没有卷的章节。
"""
    with pytest.raises(ValueError):
        parse_outline(broken)


def test_重复卷标题_体检报警() -> None:
    document = parse_outline(SAMPLE_OUTLINE)
    document.volumes.append(document.volumes[0].model_copy())
    issues = validate_outline(document)
    assert any(issue.code == "DUPLICATE_VOLUME_TITLE" for issue in issues)


def test_大纲sourceHash_内容变化即变化() -> None:
    original = outline_source_hash(SAMPLE_OUTLINE)
    changed = outline_source_hash(SAMPLE_OUTLINE + "多了一行\n")
    assert original != changed


def test_章卡序列化往返_字段与正文一致() -> None:
    card = ChapterCard(
        chapter_id="c-123",
        goal="引出失踪案主线",
        pov="林岚",
        characters=["s-002"],
        location=["s-001"],
        emotion="悬疑",
        conflict="林岚 vs 暗流",
        status=ChapterCardStatus.PLANNING,
        summary="情节要点：雨夜、码头、失踪的船员。",
    )
    parsed = parse_card(serialize_card(card))
    assert parsed.chapter_id == "c-123"
    assert parsed.goal == "引出失踪案主线"
    assert parsed.characters == ["s-002"]
    assert parsed.location == ["s-001"]
    assert parsed.status == ChapterCardStatus.PLANNING
    assert "失踪的船员" in parsed.summary


def test_章卡chapter_id非法_拒绝() -> None:
    with pytest.raises(ValueError):
        ChapterCard(chapter_id="不是合法id")


def test_章卡status非法_拒绝() -> None:
    with pytest.raises(ValueError):
        ChapterCard(chapter_id="c-1", status="未知状态")


def test_章卡refs校验_未知引用报错() -> None:
    card = ChapterCard(
        chapter_id="c-123",
        characters=["s-002", "s-999"],
        location=["s-001"],
    )
    issues = validate_card_refs(card, {"s-001", "s-002"})
    broken = [issue for issue in issues if issue.code == "BROKEN_CARD_REF"]
    assert len(broken) == 1
    assert "s-999" in broken[0].message
