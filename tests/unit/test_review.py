"""AI review domain: bounded snapshot assembly and strict JSON finding parsing."""

from datetime import datetime, timezone

import pytest

from app.domain.review import (
    MAX_BODY_CHARS,
    MAX_FINDINGS,
    assemble_review_context,
    build_review_messages,
    parse_review_findings,
)
from app.models import (
    ChapterCard,
    ChapterMetadata,
    ChapterRecord,
    SettingEntry,
    SettingEntryType,
)


def make_record(body: str, title: str = "雨夜") -> ChapterRecord:
    metadata = ChapterMetadata(
        id="c-1", title=title, volume="卷一", order=1, word_count=len(body),
        content_hash="a" * 64, updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    return ChapterRecord(
        metadata=metadata, body=body, relative_path="01-正文/第一章.md", file_hash="b" * 64,
    )


def test_review_context_includes_body_and_settings_details():
    record = make_record("林岚推开客栈的门。窗外雨声很大。")
    card = ChapterCard(chapter_id="c-1", goal="初到雾都", emotion="紧绷")
    settings = [
        SettingEntry(id="s-1", type=SettingEntryType.CHARACTER, name="林岚", body="雾都剑客，左臂有旧伤"),
        SettingEntry(id="s-2", type=SettingEntryType.WORLDVIEW, name="雾都", fields={"气候": "多雨"}),
    ]
    preview = assemble_review_context(
        chapter=record, card=card, settings=settings,
        character_names=["林岚"], recent_summaries=["上一章摘要"], body=record.body,
    )
    keys = [block.key for block in preview.blocks]
    assert keys == ["task", "tone", "characters", "settings", "summaries", "manuscript_body"]
    assert preview.containsManuscript is True
    blob = "\n".join(block.text for block in preview.blocks)
    assert "人物·林岚：雾都剑客" in blob
    assert "世界观·雾都：气候：多雨" in blob
    assert "林岚推开客栈的门" in blob
    assert preview.totalChars == sum(block.chars for block in preview.blocks)
    assert preview.estimatedPromptTokens > 0


def test_review_context_bounds_long_body():
    record = make_record("长" * (MAX_BODY_CHARS + 500))
    preview = assemble_review_context(
        chapter=record, card=None, settings=[], character_names=[],
        recent_summaries=[], body=record.body,
    )
    body_block = next(block for block in preview.blocks if block.key == "manuscript_body")
    assert len(body_block.text) == MAX_BODY_CHARS + 1  # clipped + ellipsis
    assert body_block.text.endswith("…")
    assert preview.containsManuscript is True


def test_review_context_without_body_is_flagged_false():
    record = make_record("")
    preview = assemble_review_context(
        chapter=record, card=None, settings=[], character_names=[],
        recent_summaries=[], body="",
    )
    assert preview.containsManuscript is False


def test_build_review_messages_marks_context_and_focus():
    record = make_record("林岚推门而入。")
    preview = assemble_review_context(
        chapter=record, card=None, settings=[], character_names=[],
        recent_summaries=[], body=record.body,
    )
    messages = build_review_messages(preview, "时间线")
    assert messages[0]["role"] == "system"
    assert "只列出可疑点" in messages[0]["content"]
    assert "审查侧重：时间线" in messages[1]["content"]
    assert "【本章正文（待审查）】" in messages[1]["content"]


def test_parse_review_findings_accepts_fenced_json_and_skips_malformed():
    raw = """这里是结果：
```json
{"findings": [
  {"category": "人物", "excerpt": "窗外雨声很大。", "reason": "与晴天设定冲突",
   "suggestion": "核对时间线", "source": "林岚"},
  "not-an-object",
  {"category": "", "excerpt": "", "reason": "", "suggestion": "", "source": ""},
  {"category": "逻辑", "excerpt": "他瞬间出现。", "reason": "缺少过渡"}
]}
```"""
    findings = parse_review_findings(raw)
    assert len(findings) == 2
    assert findings[0].category == "人物"
    assert findings[0].source == "林岚"
    assert findings[1].category == "逻辑"
    assert findings[1].excerpt == "他瞬间出现。"
    assert findings[1].suggestion == ""


def test_parse_review_findings_accepts_top_level_array_and_limits_count():
    items = [{"excerpt": f"句子{i}", "reason": "可疑"} for i in range(20)]
    findings = parse_review_findings(str(items).replace("'", '"'))
    assert len(findings) == MAX_FINDINGS
    assert findings[0].reason == "可疑"


def test_parse_review_findings_empty_list_is_valid():
    assert parse_review_findings('{"findings": []}') == []


@pytest.mark.parametrize("raw", ["", "这不是 JSON", '{"findings": "oops"}', "{}"])
def test_parse_review_findings_rejects_unusable_output(raw: str):
    with pytest.raises(ValueError):
        parse_review_findings(raw)
