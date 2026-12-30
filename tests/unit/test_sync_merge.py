"""B3 unit coverage: three-way merge for chapter Markdown."""

from datetime import datetime, timezone

from app.contracts.chapter import ChapterMetadata
from app.domain.sync_merge import merge_chapters, three_way_merge_text
from app.domain.text import body_hash, count_words, serialize_markdown, split_frontmatter


BASE_BODY = "第一段。\n\n第二段。\n\n第三段。"


def chapter_markdown(body: str, **overrides) -> str:
    values = {
        "id": "c-1",
        "title": "第一章",
        "volume": "卷一",
        "order": 1,
        "word_count": count_words(body),
        "content_hash": body_hash(body),
        "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "last_applied_seq": 3,
    }
    values.update(overrides)
    metadata = ChapterMetadata.model_validate(values)
    return serialize_markdown(metadata.model_dump(mode="json", by_alias=True), body)


def test_three_way_text_fast_paths_and_disjoint_merge():
    base = "a\nb\nc\n"
    assert three_way_merge_text(base, base, base) == (base, 0)
    assert three_way_merge_text(base, "A\nb\nc\n", base) == ("A\nb\nc\n", 0)
    assert three_way_merge_text(base, base, "a\nb\nC\n") == ("a\nb\nC\n", 0)

    merged, conflicts = three_way_merge_text(base, "a\nb\nc\nd\n", "A\nb\nc\n")
    assert conflicts == 0
    assert merged == "A\nb\nc\nd\n"


def test_three_way_text_same_insertion_is_not_a_conflict():
    base = "a\nb\n"
    merged, conflicts = three_way_merge_text(base, "a\nb\nx\n", "a\nb\nx\n")
    assert conflicts == 0
    assert merged == "a\nb\nx\n"


def test_three_way_text_overlapping_edits_conflict():
    base = "a\nb\nc\n"
    merged, conflicts = three_way_merge_text(base, "a\nB-local\nc\n", "a\nB-remote\nc\n")
    assert merged is None
    assert conflicts == 1


def test_three_way_text_adjacent_boundary_conflicts():
    base = "a\nb\nc\n"
    # Remote rewrites line b; local inserts right at its lower edge.
    merged, conflicts = three_way_merge_text(base, "a\nb\nnew\nc\n", "a\nB\nc\n")
    assert merged is None
    assert conflicts >= 1


def test_merge_chapters_clean_disjoint_body_edit_updates_derived_fields():
    base = chapter_markdown(BASE_BODY)
    local = chapter_markdown("第一段。\n\n第二段。\n\n第三段，本地续写。")
    remote = chapter_markdown("云端改写第一段。\n\n第二段。\n\n第三段。")

    outcome = merge_chapters(base, local, remote, chapter_id="c-1")

    assert outcome.markdown is not None
    assert outcome.conflicts == 0
    assert outcome.detail == "双方修改已自动合并"
    document = split_frontmatter(outcome.markdown)
    assert "云端改写第一段。" in document.body
    assert "第三段，本地续写。" in document.body
    metadata = ChapterMetadata.model_validate(document.metadata)
    assert metadata.word_count == count_words(document.body)
    assert metadata.content_hash == body_hash(document.body)
    assert metadata.last_applied_seq == 3


def test_merge_chapters_adopts_metadata_changed_only_by_remote():
    base = chapter_markdown(BASE_BODY)
    local = chapter_markdown(BASE_BODY, title="本地标题")
    remote = chapter_markdown(BASE_BODY, title="本地标题", status="修改中")

    outcome = merge_chapters(base, local, remote, chapter_id="c-1")

    assert outcome.markdown is not None
    assert outcome.conflicts == 0
    metadata = ChapterMetadata.model_validate(
        split_frontmatter(outcome.markdown).metadata
    )
    assert metadata.title == "本地标题"
    assert metadata.status == "修改中"
    assert "采用云端属性：状态" in outcome.detail


def test_merge_chapters_metadata_conflict_reports_label():
    base = chapter_markdown(BASE_BODY)
    local = chapter_markdown(BASE_BODY, title="本地标题")
    remote = chapter_markdown(BASE_BODY, title="云端标题")

    outcome = merge_chapters(base, local, remote, chapter_id="c-1")

    assert outcome.markdown is None
    assert outcome.conflicts >= 1
    assert "章节属性冲突：标题" in outcome.detail


def test_merge_chapters_same_paragraph_conflict_reports_body():
    base = chapter_markdown(BASE_BODY)
    local = chapter_markdown("第一段。\n\n第二段（本地）。\n\n第三段。")
    remote = chapter_markdown("第一段。\n\n第二段（云端）。\n\n第三段。")

    outcome = merge_chapters(base, local, remote, chapter_id="c-1")

    assert outcome.markdown is None
    assert outcome.conflicts >= 1
    assert "正文在相同段落被两侧修改" in outcome.detail


def test_merge_chapters_reports_metadata_and_body_conflicts_together():
    base = chapter_markdown(BASE_BODY)
    local = chapter_markdown(BASE_BODY, title="甲").replace("第二段。", "第二段甲。")
    remote = chapter_markdown(BASE_BODY, title="乙").replace("第二段。", "第二段乙。")

    outcome = merge_chapters(base, local, remote, chapter_id="c-1")

    assert outcome.markdown is None
    assert "章节属性冲突：标题" in outcome.detail
    assert "正文在相同段落被两侧修改" in outcome.detail


def test_merge_chapters_rejects_invalid_structure_and_mismatched_id():
    base = chapter_markdown(BASE_BODY)
    local = chapter_markdown(BASE_BODY, id="c-2")
    remote = chapter_markdown(BASE_BODY)

    mismatch = merge_chapters(base, local, remote, chapter_id="c-1")
    assert mismatch.markdown is None
    assert "章节 ID 不一致" in mismatch.detail

    broken_local = chapter_markdown(BASE_BODY).replace("title:", "title: [broken", 1)
    broken = merge_chapters(base, broken_local, remote, chapter_id="c-1")
    assert broken.markdown is None
    assert "章节结构无效" in broken.detail
