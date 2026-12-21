"""P0-1 domain: bounded selection context and per-action rewrite prompts."""

from datetime import datetime, timezone

from app.domain.rewrite import assemble_rewrite_context, build_rewrite_messages
from app.models import ChapterCard, ChapterMetadata, ChapterRecord


def _record(body: str = "整章正文不应该出现。选中片段在中间。") -> ChapterRecord:
    return ChapterRecord(
        metadata=ChapterMetadata(
            id="c-1", title="雨夜", volume="卷一", order=1, word_count=10,
            content_hash="0" * 64, last_applied_seq=0, updated_at=datetime.now(timezone.utc),
        ),
        body=body,
        relative_path="05-正文/卷一/0001-雨夜.md",
        file_hash="a" * 64,
    )


def test_assemble_context_has_selection_first_and_never_full_chapter():
    card = ChapterCard(chapter_id="c-1", goal="找到怀表的主人", emotion="紧张")
    preview = assemble_rewrite_context(
        chapter=_record(), card=card, character_names=["林岚", "沈砚"],
        selection="怀表在雨里滴答作响。",
    )
    assert preview.containsManuscript is True
    assert preview.blocks[0].key == "selection"
    assert preview.blocks[0].text == "怀表在雨里滴答作响。"
    combined = "".join(block.text for block in preview.blocks)
    assert "整章正文不应该出现。选中片段在中间。" not in combined
    assert "找到怀表的主人" in combined
    assert "林岚、沈砚" in combined
    assert preview.totalChars == sum(block.chars for block in preview.blocks)


def test_empty_card_still_builds_task_block():
    preview = assemble_rewrite_context(
        chapter=_record(), card=None, character_names=[], selection="片段",
    )
    keys = [block.key for block in preview.blocks]
    assert keys == ["selection", "task"]
    assert "雨夜" in preview.blocks[1].text


def test_each_action_has_distinct_prompt_and_instruction_is_appended():
    preview = assemble_rewrite_context(
        chapter=_record(), card=None, character_names=[], selection="片段",
    )
    prompts = {
        action: build_rewrite_messages(preview, action=action, instruction="更紧张一点")
        for action in ("expand", "shrink", "polish", "dialogue")
    }
    systems = {action: messages[0]["content"] for action, messages in prompts.items()}
    assert "扩写" in systems["expand"]
    assert "缩写" in systems["shrink"]
    assert "润色" in systems["polish"]
    assert "对话" in systems["dialogue"]
    assert len(set(systems.values())) == 4
    for messages in prompts.values():
        assert "作者补充要求" in messages[1]["content"]
        assert "更紧张一点" in messages[1]["content"]
        assert "片段" in messages[1]["content"]