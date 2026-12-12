"""Unit tests for deterministic minimal consistency rules."""

from datetime import datetime, timezone

from app.domain.consistency import check_rules
from app.domain.text import body_hash
from app.models import ChapterMetadata, ChapterRecord, SummaryDocument, SummaryItem


def record(chapter_id="c-1", order=1, story_date="", characters=None, foreshadows=None, body="正文"):
    metadata = ChapterMetadata(
        id=chapter_id, title=chapter_id, volume="卷一", order=order,
        date_in_story=story_date, characters=characters or [], foreshadow_ids=foreshadows or [],
        content_hash=body_hash(body), updated_at=datetime.now(timezone.utc),
    )
    return ChapterRecord(metadata=metadata, body=body, relative_path=f"{chapter_id}.md", file_hash="0" * 64)


def check(chapters, summaries=SummaryDocument()):
    return check_rules(chapters, [], [], [], summaries)


def test_broken_chapter_setting_and_foreshadow_refs_are_errors():
    issues = check([record(characters=["s-missing"], foreshadows=["f-missing"])])
    assert {issue.code for issue in issues} == {
        "BROKEN_CHAPTER_SETTING_REF", "BROKEN_CHAPTER_FORESHADOW_REF"
    }
    assert all(issue.severity == "error" for issue in issues)


def test_duplicate_order_gap_and_reverse_story_time_are_reported():
    chapters = [
        record("c-1", 1, "2026-02-01"),
        record("c-2", 1, "2026-01-01"),
    ]
    codes = {issue.code for issue in check(chapters)}
    assert {"CHAPTER_ORDER_DUPLICATE", "CHAPTER_ORDER_GAP", "TIMELINE_ORDER_CONFLICT"} <= codes


def test_stale_chapter_summary_is_warning_bound_to_chapter():
    summary = SummaryItem(
        summary_id="summary-" + "1" * 32, kind="chapter", parent_id="c-1", text="旧摘要",
        source_hashes={"c-1": "0" * 64}, origin="local", updated_at=datetime.now(timezone.utc),
    )
    issues = check([record()], SummaryDocument(items={summary.summary_id: summary}))
    stale = next(issue for issue in issues if issue.code == "SUMMARY_STALE")
    assert stale.severity == "warning"
    assert stale.chapter_id == "c-1"


def test_focus_chapter_excludes_unrelated_findings():
    chapters = [record("c-1", characters=["s-missing"]), record("c-2")]
    issues = check_rules(chapters, [], [], [], SummaryDocument(), focus_chapter_id="c-2")
    assert not any(issue.code == "BROKEN_CHAPTER_SETTING_REF" for issue in issues)
