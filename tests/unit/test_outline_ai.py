"""AI detailed outline domain: body-free context, prompt contract, JSON parsing."""

import json
from datetime import datetime, timezone

import pytest

from app.domain.outline_ai import (
    assemble_outline_context,
    build_outline_messages,
    parse_outline_scenes,
)
from app.models import (
    ChapterCard,
    ChapterMetadata,
    ChapterRecord,
    SettingEntry,
    SettingEntryType,
)


def make_record(body: str = "", title: str = "雨夜") -> ChapterRecord:
    metadata = ChapterMetadata(
        id="c-1", title=title, volume="卷一", order=2, word_count=len(body),
        content_hash="a" * 64, updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    return ChapterRecord(
        metadata=metadata, body=body, relative_path="01-正文/第一章.md", file_hash="b" * 64,
    )


def test_outline_context_uses_card_settings_and_never_body():
    record = make_record(body="绝密正文不该出现在细纲上下文")
    card = ChapterCard(
        chapter_id="c-1", goal="初到雾都", emotion="紧绷", conflict="守卫盘查",
        pov="林岚", location=["雾都城门"], date_in_story="第七日", summary="先在城外受阻",
    )
    settings = [
        SettingEntry(id="s-1", type=SettingEntryType.CHARACTER, name="林岚", body="雾都剑客"),
        SettingEntry(id="s-2", type=SettingEntryType.WORLDVIEW, name="雾都", fields={"气候": "多雨"}),
    ]
    preview = assemble_outline_context(
        chapter=record, card=card, settings=settings,
        character_names=["林岚"], recent_summaries=["上一章：她带着旧剑离山"],
    )
    keys = [block.key for block in preview.blocks]
    assert keys == [
        "task", "tone", "stage", "card_notes", "characters", "settings", "summaries",
    ]
    assert preview.containsManuscript is False
    blob = json.dumps(preview.model_dump(mode="json"), ensure_ascii=False)
    assert "绝密正文不该出现" not in blob
    assert "人物·林岚：雾都剑客" in blob
    assert "视角：林岚" in blob and "地点：雾都城门" in blob
    assert "先在城外受阻" in blob


def test_outline_prompt_states_json_contract_and_scene_count():
    preview = assemble_outline_context(
        chapter=make_record(), card=None, settings=[], character_names=[], recent_summaries=[],
    )
    messages = build_outline_messages(preview, "先抑后扬", 5)
    system = messages[0]["content"]
    assert '"scenes"' in system and "beats" in system
    assert "最多 5 场" in system
    assert "不要写正文" in system
    user = messages[1]["content"]
    assert "约 5 场的细纲" in user
    assert "细纲侧重：先抑后扬" in user
    assert "【本章任务】" in user


def test_parse_outline_scenes_handles_fences_and_bounds():
    payload = {"scenes": [
        {"title": "城门外", "purpose": "受阻", "beats": ["递交路引", "守卫刁难", ""],
         "conflict": "守卫索贿", "turn": "城里钟响"},
        "bad-item",
        {"title": "", "purpose": "", "beats": []},
        {"title": "入城", "beats": "not-a-list"},
        {"title": "第五场"},
        {"title": "第六场"},
    ]}
    raw = "```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"
    scenes = parse_outline_scenes(raw, limit=4)
    assert len(scenes) == 4
    assert [s.index for s in scenes] == [1, 2, 3, 4]
    assert scenes[0].title == "城门外"
    assert scenes[0].beats == ["递交路引", "守卫刁难"]
    assert scenes[0].turn == "城里钟响"
    assert scenes[1].title == "入城" and scenes[1].beats == []
    assert scenes[2].title == "第五场"


def test_parse_outline_scenes_accepts_top_level_array_with_prose():
    raw = '好的，细纲如下：[{"title":"夜行","beats":["翻墙"]}] 希望有用'
    scenes = parse_outline_scenes(raw)
    assert len(scenes) == 1 and scenes[0].beats == ["翻墙"]


def test_parse_outline_scenes_rejects_unusable_output():
    with pytest.raises(ValueError):
        parse_outline_scenes("这不是 JSON")
    with pytest.raises(ValueError):
        parse_outline_scenes('{"scenes": []}')
    with pytest.raises(ValueError):
        parse_outline_scenes('{"scenes": [{"title": "", "purpose": "", "beats": []}]}')
