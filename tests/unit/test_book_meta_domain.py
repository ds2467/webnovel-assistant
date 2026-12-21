"""P0-3 domain: bounded book-metadata context and tolerant item parsing."""

from app.domain.book_meta import (
    assemble_book_meta_context,
    build_book_meta_messages,
    outline_to_text,
    parse_book_meta_items,
)
from app.models import OutlineChapter, OutlineDocument, OutlineVolume, SettingEntry, SettingEntryType


def _settings() -> list[SettingEntry]:
    return [
        SettingEntry(
            id="s-1", type=SettingEntryType.CHARACTER, name="林岚",
            body="雾都修表匠，能听见机械的记忆。",
        ),
    ]


def test_outline_to_text_flattens_volumes_and_chapters():
    doc = OutlineDocument(volumes=[
        OutlineVolume(title="卷一 雾都", summary="少年入城", chapters=[
            OutlineChapter(title="第1章 雨夜", summary="捡到怀表"),
        ]),
    ])
    text = outline_to_text(doc)
    assert "卷：卷一 雾都｜少年入城" in text
    assert "· 第1章 雨夜：捡到怀表" in text


def test_assemble_context_never_marks_manuscript_and_includes_outline_settings():
    preview = assemble_book_meta_context(
        name="雾都余烬", description="旧梦", tags=["系统流", "悬疑"],
        platform="番茄", target_words=800000,
        outline_text="卷：卷一\n  · 第1章：雨夜", settings=_settings(),
    )
    assert preview.containsManuscript is False
    keys = [block.key for block in preview.blocks]
    assert keys == ["task", "outline", "settings"]
    task = preview.blocks[0]
    assert "雾都余烬" in task.text and "系统流、悬疑" in task.text
    assert "800000" in task.text
    assert preview.totalChars == sum(block.chars for block in preview.blocks)


def test_messages_include_kind_rules_and_instruction():
    preview = assemble_book_meta_context(
        name="雾都余烬", description="", tags=[], platform="番茄", target_words=None,
        outline_text="", settings=[],
    )
    title_messages = build_book_meta_messages(preview, kind="title", instruction="女频", count=5)
    assert "书名" in title_messages[0]["content"]
    assert "共 5 条" in title_messages[0]["content"]
    assert "作者补充要求：女频" in title_messages[1]["content"]
    synopsis_messages = build_book_meta_messages(preview, kind="synopsis", instruction="", count=3)
    assert "简介" in synopsis_messages[0]["content"]
    assert "共 3 条" in synopsis_messages[0]["content"]


def test_parse_items_handles_json_fence_and_plain_lists():
    raw_json = '```json\n{"items":[{"text":"雾都修表人","note":"题材清晰"},{"text":"听见机械的声音","note":"悬念"}]}\n```'
    items = parse_book_meta_items(raw_json, kind="title", count=6)
    assert [(item.text, item.note) for item in items] == [
        ("雾都修表人", "题材清晰"),
        ("听见机械的声音", "悬念"),
    ]

    plain_titles = "1. 《雾都余烬》\n2. 怀表里的春天 ｜ 文艺向"
    fallback = parse_book_meta_items(plain_titles, kind="title", count=6)
    assert [item.text for item in fallback] == ["雾都余烬", "怀表里的春天"]
    assert fallback[1].note == "文艺向"

    plain_synopsis = "1. 第一段简介正文。\n\n2. 第二段简介正文。"
    synopsis = parse_book_meta_items(plain_synopsis, kind="synopsis", count=3)
    assert [item.text for item in synopsis] == ["第一段简介正文。", "第二段简介正文。"]


def test_parse_items_respects_count_and_rejects_empty():
    raw = '{"items":["甲","乙","丙"]}'
    assert [item.text for item in parse_book_meta_items(raw, kind="title", count=2)] == ["甲", "乙"]
    try:
        parse_book_meta_items("   ", kind="title", count=3)
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("expected ValueError for empty model output")