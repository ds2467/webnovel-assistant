"""Unit tests for AI skill-pack prompt building and model-output parsing."""

import json

import pytest

from app.domain.skill_pack_ai import (
    SKILL_CARD_MAX_ITEMS,
    SKILL_PROMPT_MAX_ITEMS,
    build_skill_messages,
    parse_skill_package,
)
from app.models import PluginPackage


def _payload(**overrides) -> dict:
    data = {
        "name": "黄金三章钩子设计",
        "description": "开局三章每章结尾都留追读钩子",
        "tags": ["开篇", "钩子"],
        "prompts": [
            {"title": "三章钩子模板", "category": "大纲", "content": "为{{作品名}}设计三章钩子…"},
            {"title": "章节结尾钩子改写", "category": "改稿", "content": "把这一章结尾改得让人想点下一章…"},
        ],
        "knowledge_cards": [
            {"title": "钩子检查清单", "tag": "钩子", "content": "每章结尾至少保留一个未回答的问题…"},
            {"title": "常见错误", "tag": "钩子", "content": "不要在结尾突然空降信息…"},
        ],
    }
    data.update(overrides)
    return data


def test_build_messages_carries_idea_schema_and_limits():
    messages = build_skill_messages("  女频追妻火葬场开篇  ")
    assert [item["role"] for item in messages] == ["system", "user"]
    system = messages[0]["content"]
    assert '"knowledge_cards"' in system and '"prompts"' in system
    assert "不复制任何受版权保护" in system
    assert "不要输出任何解释" in system
    assert "女频追妻火葬场开篇" in messages[1]["content"]


def test_parse_valid_package_from_fenced_json_with_surrounding_prose():
    raw = "好的，下面是技能包：\n```json\n" + json.dumps(_payload(), ensure_ascii=False) + "\n```\n希望有帮助。"
    pack = parse_skill_package(raw, idea="开篇钩子", taken_ids=set(), taken_names=set())
    assert isinstance(pack, PluginPackage)
    assert pack.name == "黄金三章钩子设计"
    assert pack.kind == "pack"
    assert pack.version == "1.0.0"
    assert pack.tags == ["开篇", "钩子"]
    assert [item.title for item in pack.prompts] == ["三章钩子模板", "章节结尾钩子改写"]
    assert [item.tag for item in pack.knowledge_cards] == ["钩子", "钩子"]
    assert pack.prompts[0].category == "大纲"
    assert pack.id.startswith("skill-")


def test_parse_caps_counts_and_drops_blank_items():
    prompts = [{"title": f"模板{i}", "content": f"内容{i}"} for i in range(9)] + [{"title": "", "content": "空标题"}]
    cards = [{"title": f"卡{i}", "content": f"内容{i}"} for i in range(9)] + [{"title": "无内容", "content": "   "}]
    pack = parse_skill_package(
        json.dumps(_payload(prompts=prompts, knowledge_cards=cards), ensure_ascii=False),
        idea="测试", taken_ids=set(), taken_names=set(),
    )
    assert len(pack.prompts) == SKILL_PROMPT_MAX_ITEMS
    assert len(pack.knowledge_cards) == SKILL_CARD_MAX_ITEMS
    assert all(item.tag == "技能" for item in pack.knowledge_cards)


def test_parse_trims_long_fields_to_contract_limits():
    long_content = "字" * 9000
    pack = parse_skill_package(
        json.dumps(_payload(
            description="描" * 2000,
            tags=["标" * 50, "", "标签"],
            prompts=[{"title": "题" * 500, "category": "类" * 100, "content": long_content}],
            knowledge_cards=[{"title": "卡" * 500, "tag": "签" * 99, "content": long_content}],
        ), ensure_ascii=False),
        idea="测试", taken_ids=set(), taken_names=set(),
    )
    assert len(pack.description) <= 1000
    assert all(len(tag) <= 30 for tag in pack.tags)
    assert len(pack.prompts[0].content) <= 6000
    assert len(pack.prompts[0].category) <= 40
    assert len(pack.knowledge_cards[0].tag) <= 30
    dumped = json.loads(pack.model_dump_json(by_alias=True))
    assert PluginPackage.model_validate(dumped).id == pack.id


def test_parse_avoids_taken_ids_and_names():
    payload = _payload()
    first = parse_skill_package(json.dumps(payload, ensure_ascii=False), idea="x", taken_ids=set(), taken_names=set())
    second = parse_skill_package(
        json.dumps(payload, ensure_ascii=False), idea="x",
        taken_ids={first.id}, taken_names={first.name},
    )
    assert second.id != first.id
    assert second.name == f"{first.name}（2）"


def test_parse_accepts_string_tags_and_falls_back_when_missing():
    pack = parse_skill_package(
        json.dumps(_payload(tags="节奏，开篇、悬念", name=""), ensure_ascii=False),
        idea="一句话需求", taken_ids=set(), taken_names=set(),
    )
    assert pack.tags == ["节奏", "开篇", "悬念"]
    assert pack.name == "一句话需求"

    no_tags = parse_skill_package(
        json.dumps(_payload(tags=[]), ensure_ascii=False), idea="x", taken_ids=set(), taken_names=set(),
    )
    assert no_tags.tags == ["技能"]


@pytest.mark.parametrize("raw", ["", "   ", "不是 JSON", "[]", json.dumps({"name": "空包"}, ensure_ascii=False)])
def test_parse_rejects_unusable_output(raw: str):
    with pytest.raises(ValueError):
        parse_skill_package(raw, idea="x", taken_ids=set(), taken_names=set())