"""AI de-flavor domain: body included and preserved, style guidance injected."""

from datetime import datetime, timezone

from app.domain.deflavor import (
    MAX_BODY_CHARS,
    MAX_TOTAL_CHARS,
    assemble_deflavor_context,
    build_deflavor_messages,
)
from app.models import (
    ChapterCard,
    ChapterMetadata,
    ChapterRecord,
    SettingEntry,
    SettingEntryType,
    StyleParameters,
)


def make_record(body: str, title: str = "雨夜") -> ChapterRecord:
    metadata = ChapterMetadata(
        id="c-1", title=title, volume="卷一", order=1, word_count=len(body),
        content_hash="a" * 64, updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    return ChapterRecord(
        metadata=metadata, body=body, relative_path="01-正文/第一章.md", file_hash="b" * 64,
    )


def params(sample_count: int = 2) -> StyleParameters:
    return StyleParameters(
        sample_count=sample_count, total_sample_words=500, avg_sentence_chars=14.5,
        median_sentence_chars=12, dialogue_ratio=0.35, avg_paragraph_chars=80,
        exclamation_per_1k=1.2, ellipsis_per_1k=2.4, source_hash="c" * 64,
    )


def test_deflavor_context_keeps_body_and_injects_style_guidance():
    body = "他缓缓地抽出了那把长剑，仿佛时间在这一刻静止了。"
    record = make_record(body)
    settings = [
        SettingEntry(id="s-1", type=SettingEntryType.CHARACTER, name="林岚", body="雾都剑客"),
    ]
    preview = assemble_deflavor_context(
        chapter=record, card=ChapterCard(chapter_id="c-1", goal="拔剑"),
        settings=settings, character_names=["林岚"], recent_summaries=["上一章摘要"],
        banned_terms=["缓缓", "仿佛"], parameters=params(), body=body,
    )
    keys = [block.key for block in preview.blocks]
    assert keys[0] == "task"
    assert keys[1] == "manuscript_body"  # body is never dropped by budgeting
    assert "style_params" in keys and "avoid_terms" in keys and "settings" in keys
    assert preview.containsManuscript is True
    assert preview.styleSourceHash == "c" * 64
    body_block = next(b for b in preview.blocks if b.key == "manuscript_body")
    assert body_block.text == body
    avoid = next(b for b in preview.blocks if b.key == "avoid_terms")
    assert avoid.text == "缓缓、仿佛"


def test_deflavor_context_without_style_samples_has_no_style_blocks():
    record = make_record("简短正文。")
    preview = assemble_deflavor_context(
        chapter=record, card=None, settings=[], character_names=[], recent_summaries=[],
        banned_terms=[], parameters=params(sample_count=0), body=record.body,
    )
    keys = [b.key for b in preview.blocks]
    assert keys == ["task", "manuscript_body"]
    assert preview.styleSourceHash == ""
    assert preview.containsManuscript is True


def test_deflavor_context_body_survives_budget_with_large_settings():
    body = "文" * MAX_BODY_CHARS
    settings = [
        SettingEntry(id=f"s-{i}", type=SettingEntryType.WORLDVIEW, name=f"设定{i}",
                     body="详" * 500)
        for i in range(30)
    ]
    preview = assemble_deflavor_context(
        chapter=make_record(body), card=None, settings=settings, character_names=["甲"],
        recent_summaries=["摘要" * 400], banned_terms=["套话"], parameters=params(),
        body=body,
    )
    assert preview.totalChars <= MAX_TOTAL_CHARS
    assert preview.containsManuscript is True
    assert any(b.key == "manuscript_body" and len(b.text) == MAX_BODY_CHARS for b in preview.blocks)


def test_deflavor_prompt_states_preserve_facts_and_output_prose_only():
    body = "他仿佛明白了什么。"
    preview = assemble_deflavor_context(
        chapter=make_record(body), card=None, settings=[], character_names=[],
        recent_summaries=[], banned_terms=["仿佛"], parameters=params(), body=body,
    )
    messages = build_deflavor_messages(preview, "保留对白语气")
    system = messages[0]["content"]
    assert "去掉 AI 腔" in system
    assert "不增删情节" in system and "人名、时间、数字" in system
    assert "只输出改写后的完整正文" in system
    user = messages[1]["content"]
    assert "作者附加要求：保留对白语气" in user
    assert "【本章正文（待去味）】" in user
    assert "【本章正文（待去味）】\n他仿佛明白了什么。" in user
