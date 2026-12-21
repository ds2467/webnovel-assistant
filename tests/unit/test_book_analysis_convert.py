"""Unit tests for book-analysis conversion builders (P1-12)."""

from app.models import (
    BookAnalysisCharacter,
    BookAnalysisRecord,
    BookAnalysisReport,
)
from app.use_cases.book_analysis_convert import (
    build_outline_volume,
    build_setting_body,
    setting_entry_name,
)


def test_setting_body_lists_report_sections():
    report = BookAnalysisReport(
        summary="总评一句。",
        structure="三章递进。",
        pacing="前快后稳。",
        characters=[BookAnalysisCharacter(name="陆沉", role="主角", arc="主动查账")],
        hooks=["雨夜遇险"],
        style="短句冷色。",
        techniques=["开场即冲突"],
        advice=["压缩环境描写"],
    )
    body = build_setting_body("雾都参考", report)
    assert "总评：总评一句。" in body
    assert "结构布局：三章递进。" in body
    assert "节奏与爽点：前快后稳。" in body
    assert "文风特征：短句冷色。" in body
    assert "- 雨夜遇险" in body
    assert "- 开场即冲突" in body
    assert "- 压缩环境描写" in body


def test_outline_volume_builds_chapters_and_falls_back_when_empty():
    record = BookAnalysisRecord(
        id="ba-1234567890ab", title="雾都参考", filename="雾都.txt",
        char_count=10, chapter_count=1, text_hash="a" * 64,
        created_at="2026-12-22T00:00:00Z", updated_at="2026-12-22T00:00:00Z",
        report=BookAnalysisReport(
            summary="总评。", structure="结构。", pacing="节奏。", style="文风。",
        ),
    )
    volume = build_outline_volume("雾都参考", record)
    assert volume.title == "拆书参考·雾都参考"
    assert [chapter.title for chapter in volume.chapters] == [
        "结构布局", "节奏与钩子", "文风与可借鉴技巧",
    ]
    assert setting_entry_name("雾都参考") == "拆书设定·雾都参考"

    empty = record.model_copy(update={"report": BookAnalysisReport(summary="只有总评。")})
    fallback = build_outline_volume("雾都参考", empty)
    assert [chapter.title for chapter in fallback.chapters] == ["拆书要点"]