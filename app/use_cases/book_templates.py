"""P2-20: reusable structured templates extracted from AI 拆书 reports."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import threading
from uuid import uuid4

from app.models import (
    BOOK_TEMPLATE_DELETE_CONFIRMATION,
    BookAnalysisCharacter,
    BookTemplate,
    BookTemplateApplyRequest,
    BookTemplateApplyResult,
    BookTemplateCreateRequest,
    BookTemplateLibraryDocument,
    BookTemplateUpdateRequest,
    BusinessRuleError,
    NotFoundError,
    OutlineChapter,
    OutlineDocument,
    OutlineUpdateRequest,
    OutlineVolume,
    ProjectContext,
    SettingEntryCreateRequest,
)
from app.storage.local_library import LocalLibraryStore
from app.use_cases.book_analysis import BookAnalysisService
from app.use_cases.bounded_cache import BoundedIdempotencyCache
from app.use_cases.outlines import OutlineService
from app.use_cases.settings import SettingService

TEMPLATE_SETTING_PREFIX = "拆书模板·"
TEMPLATE_CHARACTER_PREFIX = "模板角色·"
TEMPLATE_OUTLINE_PREFIX = "模板参考·"
MAX_TEXT = 4000
MAX_ITEMS = 30
MAX_NAME = 200


def _clean_items(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    for raw in values:
        item = str(raw).strip()
        if item and item not in cleaned:
            cleaned.append(item[:400])
        if len(cleaned) >= MAX_ITEMS:
            break
    return cleaned


def _clean_characters(values: list[BookAnalysisCharacter]) -> list[BookAnalysisCharacter]:
    cleaned: list[BookAnalysisCharacter] = []
    seen: set[str] = set()
    for item in values:
        name = item.name.strip()[:120]
        role = item.role.strip()[:120]
        arc = item.arc.strip()[:800]
        key = f"{name}|{role}|{arc}"
        if (not name and not role and not arc) or key in seen:
            continue
        seen.add(key)
        cleaned.append(BookAnalysisCharacter(name=name, role=role, arc=arc))
        if len(cleaned) >= MAX_ITEMS:
            break
    return cleaned


def _normalize_name(name: str) -> str:
    cleaned = name.strip()[:MAX_NAME]
    if not cleaned:
        raise BusinessRuleError("拆书模板名称不能为空")
    return cleaned


def _has_content(template: BookTemplate) -> bool:
    return bool(
        template.summary.strip()
        or template.structure.strip()
        or template.pacing.strip()
        or template.style.strip()
        or template.characters
        or template.hooks
        or template.techniques
        or template.advice
    )


def template_setting_name(name: str) -> str:
    return f"{TEMPLATE_SETTING_PREFIX}{name}"[:MAX_NAME]


def template_outline_title(name: str) -> str:
    return f"{TEMPLATE_OUTLINE_PREFIX}{name}"[:300]


def build_template_setting_body(template: BookTemplate) -> str:
    lines = [f"来源：拆书模板《{template.name}》"]
    if template.source_title:
        lines.append(f"原始拆书参考：{template.source_title}")
    sections = [
        ("总评", template.summary),
        ("结构布局", template.structure),
        ("节奏与爽点", template.pacing),
        ("文风特征", template.style),
    ]
    for label, value in sections:
        if value.strip():
            lines.append(f"{label}：{value.strip()}")
    if template.hooks:
        lines.append("钩子 / 爽点：")
        lines.extend(f"- {item}" for item in template.hooks)
    if template.techniques:
        lines.append("可借鉴技巧：")
        lines.extend(f"- {item}" for item in template.techniques)
    if template.advice:
        lines.append("可执行建议：")
        lines.extend(f"- {item}" for item in template.advice)
    return "\n".join(lines)


def build_template_character_body(template: BookTemplate, character: BookAnalysisCharacter) -> str:
    parts: list[str] = []
    if character.role.strip():
        parts.append(f"模板功能定位：{character.role.strip()}")
    if character.arc.strip():
        parts.append(f"成长 / 作用：{character.arc.strip()}")
    if not parts:
        parts.append("来自拆书模板的关键人物原型。")
    parts.append(f"来源：拆书模板《{template.name}》")
    return "\n".join(parts)


def build_template_outline(template: BookTemplate) -> OutlineVolume:
    chapters: list[OutlineChapter] = []
    if template.structure.strip():
        chapters.append(OutlineChapter(title="结构布局", summary=template.structure.strip()[:4000]))
    pacing_parts: list[str] = []
    if template.pacing.strip():
        pacing_parts.append(template.pacing.strip())
    if template.hooks:
        pacing_parts.append("钩子 / 爽点：\n" + "\n".join(f"- {item}" for item in template.hooks))
    if pacing_parts:
        chapters.append(OutlineChapter(
            title="节奏与钩子", summary="\n\n".join(pacing_parts)[:4000],
        ))
    if template.characters:
        lines: list[str] = []
        for character in template.characters:
            label = character.name or "未命名角色"
            detail = "；".join(part for part in [character.role.strip(), character.arc.strip()] if part)
            lines.append(f"- {label}：{detail}" if detail else f"- {label}")
        chapters.append(OutlineChapter(title="人物功能", summary="\n".join(lines)[:4000]))
    style_parts: list[str] = []
    if template.style.strip():
        style_parts.append(f"文风：{template.style.strip()}")
    if template.techniques:
        style_parts.append("可借鉴技巧：\n" + "\n".join(f"- {item}" for item in template.techniques))
    if template.advice:
        style_parts.append("可执行建议：\n" + "\n".join(f"- {item}" for item in template.advice))
    if style_parts:
        chapters.append(OutlineChapter(
            title="文风与可执行建议", summary="\n\n".join(style_parts)[:4000],
        ))
    if not chapters:
        chapters.append(OutlineChapter(
            title="模板要点",
            summary=(template.summary.strip() or "拆书模板未包含可展开的结构要点。")[:4000],
        ))
    return OutlineVolume(
        title=template_outline_title(template.name),
        summary=(template.summary.strip() or f"来自拆书模板《{template.name}》")[:4000],
        chapters=chapters,
    )


class BookTemplateService:
    """Store structured templates outside projects and apply them explicitly."""

    def __init__(
        self,
        store: LocalLibraryStore,
        analysis_service: BookAnalysisService,
        setting_service: SettingService,
        outline_service: OutlineService,
    ):
        self._store = store
        self._analysis = analysis_service
        self._settings = setting_service
        self._outline = outline_service
        self._idempotency = BoundedIdempotencyCache()
        self._lock = threading.RLock()

    def list(self) -> list[BookTemplate]:
        with self._lock:
            return sorted(
                self._store.load_book_templates().items,
                key=lambda item: item.updated_at,
                reverse=True,
            )

    def get(self, template_id: str) -> BookTemplate:
        with self._lock:
            for item in self._store.load_book_templates().items:
                if item.id == template_id:
                    return item
        raise NotFoundError("拆书模板不存在或已被删除")

    def create_from_analysis(
        self, analysis_id: str, payload: BookTemplateCreateRequest, idempotency_key: str
    ) -> BookTemplate:
        name = _normalize_name(payload.name)
        record = self._analysis.get(analysis_id)
        report = record.report
        if report is None:
            raise BusinessRuleError("拆书报告尚未生成，无法创建模板")
        fingerprint = _fingerprint("book-template-create", {
            "analysisId": analysis_id,
            "textHash": record.text_hash,
            "name": name,
        })
        cache_key = f"create:{idempotency_key}" if idempotency_key else ""
        with self._lock:
            if cache_key:
                cached = self._idempotency.get(cache_key, fingerprint)
                if cached is not None:
                    return cached
            now = datetime.now(timezone.utc)
            template = BookTemplate(
                id=f"bt-{uuid4().hex[:12]}",
                name=name,
                source_analysis_id=analysis_id,
                source_title=record.title,
                summary=report.summary.strip()[:MAX_TEXT],
                structure=report.structure.strip()[:MAX_TEXT],
                pacing=report.pacing.strip()[:MAX_TEXT],
                characters=_clean_characters(report.characters),
                hooks=_clean_items(report.hooks),
                style=report.style.strip()[:MAX_TEXT],
                techniques=_clean_items(report.techniques),
                advice=_clean_items(report.advice),
                created_at=now,
                updated_at=now,
            )
            if not _has_content(template):
                raise BusinessRuleError("拆书报告内容为空，无法创建结构化模板")
            document = self._store.load_book_templates()
            document.items.append(template)
            self._store.save_book_templates(document)
            if cache_key:
                self._idempotency.remember(cache_key, fingerprint, template)
            return template

    def update(self, template_id: str, payload: BookTemplateUpdateRequest) -> BookTemplate:
        raw = payload.model_dump(exclude_unset=True)
        with self._lock:
            document = self._store.load_book_templates()
            for index, item in enumerate(document.items):
                if item.id != template_id:
                    continue
                updates: dict = {"updated_at": datetime.now(timezone.utc)}
                if "name" in raw and raw["name"] is not None:
                    updates["name"] = _normalize_name(str(raw["name"]))
                for field in ("summary", "structure", "pacing", "style"):
                    if field in raw and raw[field] is not None:
                        updates[field] = str(raw[field]).strip()[:MAX_TEXT]
                if "characters" in raw and raw["characters"] is not None:
                    updates["characters"] = _clean_characters(payload.characters or [])
                for field in ("hooks", "techniques", "advice"):
                    if field in raw and raw[field] is not None:
                        updates[field] = _clean_items(getattr(payload, field) or [])
                updated = item.model_copy(update=updates)
                if not _has_content(updated):
                    raise BusinessRuleError("拆书模板至少需要保留一项结构内容")
                document.items[index] = updated
                self._store.save_book_templates(document)
                return updated
        raise NotFoundError("拆书模板不存在或已被删除")

    def delete(self, template_id: str, confirmation: str) -> None:
        if confirmation != BOOK_TEMPLATE_DELETE_CONFIRMATION:
            raise BusinessRuleError("删除拆书模板需要明确确认")
        with self._lock:
            document = self._store.load_book_templates()
            remaining = [item for item in document.items if item.id != template_id]
            if len(remaining) == len(document.items):
                raise NotFoundError("拆书模板不存在或已被删除")
            document.items = remaining
            self._store.save_book_templates(document)

    def apply(
        self,
        context: ProjectContext,
        template_id: str,
        payload: BookTemplateApplyRequest,
        idempotency_key: str,
    ) -> BookTemplateApplyResult:
        template = self.get(template_id)
        fingerprint = _fingerprint("book-template-apply", {
            "projectId": str(context.project_id),
            "templateId": template_id,
            "updatedAt": template.updated_at.isoformat(),
            "targets": list(payload.targets),
        })
        cache_key = f"apply:{context.project_id}:{idempotency_key}" if idempotency_key else ""
        with self._lock:
            if cache_key:
                cached = self._idempotency.get(cache_key, fingerprint)
                if cached is not None:
                    return cached
            result = self._apply(context, template, payload, idempotency_key)
            if cache_key:
                self._idempotency.remember(cache_key, fingerprint, result)
            return result

    def _apply(
        self,
        context: ProjectContext,
        template: BookTemplate,
        payload: BookTemplateApplyRequest,
        idempotency_key: str,
    ) -> BookTemplateApplyResult:
        existing = self._settings.get_bible(context).entries
        setting_names = {entry.name for entry in existing if entry.type == "worldview"}
        character_names = {entry.name for entry in existing if entry.type == "character"}
        new_entries: list[SettingEntryCreateRequest] = []
        settings_created: list[str] = []
        characters_created: list[str] = []
        skipped: list[str] = []

        if "settings" in payload.targets:
            name = template_setting_name(template.name)
            if name in setting_names:
                skipped.append(f"设定「{name}」已存在")
            else:
                new_entries.append(SettingEntryCreateRequest(
                    type="worldview", name=name, body=build_template_setting_body(template),
                ))
                settings_created.append(name)

        if "characters" in payload.targets:
            for character in template.characters:
                raw_name = character.name.strip()
                if not raw_name:
                    continue
                name = f"{TEMPLATE_CHARACTER_PREFIX}{raw_name}"[:MAX_NAME]
                if name in character_names:
                    skipped.append(f"角色「{name}」已存在")
                    continue
                character_names.add(name)
                new_entries.append(SettingEntryCreateRequest(
                    type="character", name=name,
                    body=build_template_character_body(template, character),
                ))
                characters_created.append(name)
            if not template.characters:
                skipped.append("拆书模板未包含人物原型")

        if new_entries:
            self._settings.append_entries(context, new_entries, f"{idempotency_key}:bible")

        outline_created = False
        outline_title = ""
        outline_chapters = 0
        if "outline" in payload.targets:
            volume = build_template_outline(template)
            outline_title = volume.title
            document = self._outline.get_outline(context)
            if any(item.title == volume.title for item in document.volumes):
                skipped.append(f"大纲卷「{volume.title}」已存在")
            else:
                updated = OutlineDocument(volumes=[*document.volumes, volume])
                self._outline.update_outline(
                    context, OutlineUpdateRequest(volumes=updated.volumes),
                    f"{idempotency_key}:outline",
                )
                outline_created = True
                outline_chapters = len(volume.chapters)

        note = "模板套用只写入当前作品；反复套用会自动跳过已存在的设定、角色、大纲卷。"
        if not settings_created and not characters_created and not outline_created:
            note = "没有新增内容：目标项已存在或拆书模板缺少可复用结构。"
        return BookTemplateApplyResult(
            template_id=template.id,
            template_name=template.name,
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
        {"operation": operation, "payload": payload}, ensure_ascii=False, sort_keys=True,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()