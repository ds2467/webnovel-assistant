"""Convert a saved AI 拆书 report into project bible entries and outline.

The analysis itself stays app-level and read-only; conversion only copies the
report's structured conclusions into the currently open project. Generated
names are predictable so repeated conversions deduplicate instead of piling up
duplicate settings, characters or outline volumes.
"""

from __future__ import annotations

import hashlib
import json
import threading

from app.models import (
    BookAnalysisCharacter,
    BookAnalysisConvertRequest,
    BookAnalysisConvertResult,
    BookAnalysisRecord,
    BookAnalysisReport,
    BusinessRuleError,
    OutlineChapter,
    OutlineDocument,
    OutlineUpdateRequest,
    OutlineVolume,
    ProjectContext,
    SettingEntryCreateRequest,
)
from app.use_cases.bounded_cache import BoundedIdempotencyCache
from app.use_cases.book_analysis import BookAnalysisService
from app.use_cases.outlines import OutlineService
from app.use_cases.settings import SettingService

SETTING_NAME_PREFIX = "拆书设定·"
OUTLINE_VOLUME_PREFIX = "拆书参考·"
MAX_ENTRY_NAME = 200
MAX_VOLUME_TITLE = 300
MAX_CHAPTER_TITLE = 300


def setting_entry_name(title: str) -> str:
    return f"{SETTING_NAME_PREFIX}{title}"[:MAX_ENTRY_NAME]


def outline_volume_title(title: str) -> str:
    return f"{OUTLINE_VOLUME_PREFIX}{title}"[:MAX_VOLUME_TITLE]


def build_setting_body(title: str, report: BookAnalysisReport) -> str:
    lines = [f"来源：AI 拆书报告《{title}》"]
    sections = [
        ("总评", report.summary),
        ("结构布局", report.structure),
        ("节奏与爽点", report.pacing),
        ("文风特征", report.style),
    ]
    for label, value in sections:
        if value.strip():
            lines.append(f"{label}：{value.strip()}")
    if report.hooks:
        lines.append("钩子 / 爽点：")
        lines.extend(f"- {item}" for item in report.hooks)
    if report.techniques:
        lines.append("可借鉴技巧：")
        lines.extend(f"- {item}" for item in report.techniques)
    if report.advice:
        lines.append("可执行建议：")
        lines.extend(f"- {item}" for item in report.advice)
    return "\n".join(lines)


def build_character_body(title: str, character: BookAnalysisCharacter) -> str:
    parts: list[str] = []
    if character.role.strip():
        parts.append(f"功能定位：{character.role.strip()}")
    if character.arc.strip():
        parts.append(f"成长 / 作用：{character.arc.strip()}")
    if not parts:
        parts.append("来自拆书报告的关键人物。")
    parts.append(f"来源：拆书报告《{title}》")
    return "\n".join(parts)


def build_outline_volume(title: str, record: BookAnalysisRecord) -> OutlineVolume:
    report = record.report
    if report is None:
        raise BusinessRuleError("拆书报告尚未生成，无法转为大纲")
    chapters: list[OutlineChapter] = []

    if report.structure.strip():
        chapters.append(OutlineChapter(
            title="结构布局", summary=report.structure.strip()[:4000],
        ))
    pacing_parts: list[str] = []
    if report.pacing.strip():
        pacing_parts.append(report.pacing.strip())
    if report.hooks:
        pacing_parts.append("钩子 / 爽点：\n" + "\n".join(f"- {item}" for item in report.hooks))
    if pacing_parts:
        chapters.append(OutlineChapter(
            title="节奏与钩子", summary="\n\n".join(pacing_parts)[:4000],
        ))
    style_parts: list[str] = []
    if report.style.strip():
        style_parts.append(f"文风：{report.style.strip()}")
    if report.techniques:
        style_parts.append("可借鉴技巧：\n" + "\n".join(f"- {item}" for item in report.techniques))
    if report.advice:
        style_parts.append("写作建议：\n" + "\n".join(f"- {item}" for item in report.advice))
    if style_parts:
        chapters.append(OutlineChapter(
            title="文风与可借鉴技巧", summary="\n\n".join(style_parts)[:4000],
        ))
    if not chapters:
        chapters.append(OutlineChapter(
            title="拆书要点",
            summary=(report.summary.strip() or "拆书报告未包含可展开的结构要点。")[:4000],
        ))
    return OutlineVolume(
        title=outline_volume_title(title),
        summary=(report.summary.strip() or f"来自拆书报告《{title}》")[:4000],
        chapters=chapters,
    )


class BookAnalysisConvertService:
    """Copy a book-analysis report into the open project's bible and outline."""

    def __init__(
        self,
        analysis_service: BookAnalysisService,
        setting_service: SettingService,
        outline_service: OutlineService,
    ):
        self._analysis = analysis_service
        self._settings = setting_service
        self._outline = outline_service
        self._idempotency = BoundedIdempotencyCache()
        self._lock = threading.RLock()

    def convert(
        self,
        context: ProjectContext,
        analysis_id: str,
        payload: BookAnalysisConvertRequest,
        idempotency_key: str,
    ) -> BookAnalysisConvertResult:
        record = self._analysis.get(analysis_id)
        report = record.report
        if report is None:
            raise BusinessRuleError("拆书报告尚未生成，请先生成拆书报告后再转换")
        fingerprint = _fingerprint(
            "book-analysis-convert",
            {
                "analysisId": analysis_id,
                "textHash": record.text_hash,
                "report": report.model_dump(mode="json"),
                "targets": list(payload.targets),
            },
        )
        cache_key = f"{context.project_id}:{idempotency_key}" if idempotency_key else ""
        with self._lock:
            if cache_key:
                cached = self._idempotency.get(cache_key, fingerprint)
                if cached is not None:
                    return cached
            result = self._apply(context, record, report, payload, idempotency_key)
            if cache_key:
                self._idempotency.remember(cache_key, fingerprint, result)
            return result

    def _apply(
        self,
        context: ProjectContext,
        record: BookAnalysisRecord,
        report: BookAnalysisReport,
        payload: BookAnalysisConvertRequest,
        idempotency_key: str,
    ) -> BookAnalysisConvertResult:
        existing = self._settings.get_bible(context).entries
        setting_names = {
            entry.name for entry in existing if entry.type == "worldview"
        }
        character_names = {
            entry.name for entry in existing if entry.type == "character"
        }
        new_entries: list[SettingEntryCreateRequest] = []
        settings_created: list[str] = []
        characters_created: list[str] = []
        skipped: list[str] = []

        if "settings" in payload.targets:
            name = setting_entry_name(record.title)
            if name in setting_names:
                skipped.append(f"设定「{name}」已存在")
            else:
                setting_names.add(name)
                new_entries.append(SettingEntryCreateRequest(
                    type="worldview",
                    name=name,
                    body=build_setting_body(record.title, report),
                ))
                settings_created.append(name)

        if "characters" in payload.targets:
            for character in report.characters:
                name = character.name.strip()[:MAX_ENTRY_NAME]
                if not name:
                    continue
                if name in character_names:
                    skipped.append(f"角色「{name}」已存在")
                    continue
                character_names.add(name)
                new_entries.append(SettingEntryCreateRequest(
                    type="character",
                    name=name,
                    body=build_character_body(record.title, character),
                ))
                characters_created.append(name)
            if not report.characters:
                skipped.append("拆书报告未包含关键人物")

        if new_entries:
            self._settings.append_entries(
                context, new_entries, f"{idempotency_key}:bible"
            )

        outline_created = False
        outline_title = ""
        outline_chapters = 0
        if "outline" in payload.targets:
            volume = build_outline_volume(record.title, record)
            outline_title = volume.title
            document = self._outline.get_outline(context)
            if any(item.title == volume.title for item in document.volumes):
                skipped.append(f"大纲卷「{volume.title}」已存在")
            else:
                updated = OutlineDocument(volumes=[*document.volumes, volume])
                self._outline.update_outline(
                    context,
                    OutlineUpdateRequest(volumes=updated.volumes),
                    f"{idempotency_key}:outline",
                )
                outline_created = True
                outline_chapters = len(volume.chapters)

        note = "转换内容只写入当前作品；反复转换会自动跳过已存在的设定、角色与大纲卷。"
        if not settings_created and not characters_created and not outline_created:
            note = "没有新增内容：目标项已存在或拆书报告缺少可转换内容。"
        return BookAnalysisConvertResult(
            settings_created=settings_created,
            characters_created=characters_created,
            outline_created=outline_created,
            outline_volume_title=outline_title if outline_created else "",
            outline_chapters_created=outline_chapters,
            skipped=skipped,
            note=note,
        )


def _fingerprint(operation: str, payload: dict) -> str:
    serialized = json.dumps(
        {"operation": operation, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()