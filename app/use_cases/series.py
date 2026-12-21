"""P2-19: multi-book series grouping and shared worldview synchronization."""

from __future__ import annotations

from datetime import datetime, timezone
import threading
from uuid import uuid4

from app.models import (
    BusinessRuleError,
    NotFoundError,
    ProjectContext,
    ProjectMetadataUpdate,
    SeriesCreateRequest,
    SeriesLibraryDocument,
    SeriesMember,
    SeriesRecord,
    SeriesSharedEntry,
    SeriesSharedEntryCreateRequest,
    SeriesSyncResult,
    SeriesUpdateRequest,
    SeriesView,
    SettingEntryCreateRequest,
)
from app.storage.local_library import LocalLibraryStore
from app.use_cases.projects import ProjectService
from app.use_cases.settings import SettingService

SERIES_DELETE_CONFIRMATION = "确认删除"
SERIES_SETTING_PREFIX = "系列设定·"


def _series_setting_name(name: str) -> str:
    return f"{SERIES_SETTING_PREFIX}{name.strip()}"[:200]


def _series_entry_body(series: SeriesRecord, entry: SeriesSharedEntry) -> str:
    lines = [f"来源：共享世界观系列《{series.name}》"]
    if entry.body.strip():
        lines.append(entry.body.strip())
    if entry.fields:
        lines.append("补充字段：")
        lines.extend(f"- {key}：{value}" for key, value in entry.fields.items())
    if entry.aliases:
        lines.append("别名：" + "、".join(entry.aliases))
    return "\n".join(lines)


class SeriesService:
    def __init__(
        self,
        store: LocalLibraryStore,
        project_service: ProjectService,
        setting_service: SettingService,
    ):
        self._store = store
        self._projects = project_service
        self._settings = setting_service
        self._lock = threading.RLock()

    def _members_for(self, series_id: str) -> list[SeriesMember]:
        members: list[SeriesMember] = []
        for summary in self._projects.list_projects():
            if summary.series_id == series_id:
                members.append(SeriesMember(project_id=summary.project_id, name=summary.name))
        return members

    def _view(self, record: SeriesRecord) -> SeriesView:
        return SeriesView(
            id=record.id,
            name=record.name,
            description=record.description,
            members=self._members_for(record.id),
            shared_entries=list(record.shared_entries),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    def list_views(self) -> list[SeriesView]:
        with self._lock:
            items = self._store.load_series().items
        views = [self._view(item) for item in items]
        return sorted(views, key=lambda item: item.updated_at, reverse=True)

    def require_exists(self, series_id: str) -> SeriesRecord:
        with self._lock:
            for item in self._store.load_series().items:
                if item.id == series_id:
                    return item
        raise NotFoundError("系列不存在或已被删除")

    def create(self, payload: SeriesCreateRequest) -> SeriesView:
        name = payload.name.strip()
        if not name:
            raise BusinessRuleError("系列名称不能为空")
        with self._lock:
            document = self._store.load_series()
            if any(item.name == name for item in document.items):
                raise BusinessRuleError("已存在同名系列")
            now = datetime.now(timezone.utc)
            record = SeriesRecord(
                id=f"series-{uuid4().hex[:12]}",
                name=name,
                description=payload.description.strip(),
                created_at=now,
                updated_at=now,
            )
            document.items.append(record)
            self._store.save_series(document)
            return self._view(record)

    def update(self, series_id: str, payload: SeriesUpdateRequest) -> SeriesView:
        raw = payload.model_dump(exclude_unset=True)
        with self._lock:
            document = self._store.load_series()
            for index, item in enumerate(document.items):
                if item.id != series_id:
                    continue
                updates: dict = {"updated_at": datetime.now(timezone.utc)}
                if "name" in raw and raw["name"] is not None:
                    name = str(raw["name"]).strip()
                    if not name:
                        raise BusinessRuleError("系列名称不能为空")
                    if any(other.id != series_id and other.name == name for other in document.items):
                        raise BusinessRuleError("已存在同名系列")
                    updates["name"] = name
                if "description" in raw and raw["description"] is not None:
                    updates["description"] = str(raw["description"]).strip()[:1000]
                updated = item.model_copy(update=updates)
                document.items[index] = updated
                self._store.save_series(document)
                return self._view(updated)
        raise NotFoundError("系列不存在或已被删除")

    def delete(self, series_id: str, confirmation: str) -> None:
        if confirmation != SERIES_DELETE_CONFIRMATION:
            raise BusinessRuleError("删除系列需要明确确认")
        with self._lock:
            document = self._store.load_series()
            remaining = [item for item in document.items if item.id != series_id]
            if len(remaining) == len(document.items):
                raise NotFoundError("系列不存在或已被删除")
            document.items = remaining
            self._store.save_series(document)
            # Detach member works without touching their folders or other metadata.
            for summary in self._projects.list_projects():
                if summary.series_id == series_id:
                    self._projects.update_metadata(
                        summary.project_id, ProjectMetadataUpdate(series_id=None)
                    )

    def add_shared_entry(self, series_id: str, payload: SeriesSharedEntryCreateRequest) -> SeriesView:
        name = payload.name.strip()
        if not name:
            raise BusinessRuleError("共享设定名称不能为空")
        with self._lock:
            document = self._store.load_series()
            for index, item in enumerate(document.items):
                if item.id != series_id:
                    continue
                if any(entry.name == name and entry.type == payload.type for entry in item.shared_entries):
                    raise BusinessRuleError("该系列已存在同名共享设定")
                aliases = [alias.strip()[:100] for alias in payload.aliases if alias.strip()]
                fields = {
                    str(key).strip()[:100]: str(value).strip()[:1000]
                    for key, value in payload.fields.items() if str(key).strip()
                }
                entry = SeriesSharedEntry(
                    id=f"ss-{uuid4().hex[:12]}",
                    type=payload.type,
                    name=name,
                    aliases=list(dict.fromkeys(aliases))[:20],
                    fields=fields,
                    body=payload.body.strip()[:8000],
                )
                updated = item.model_copy(update={
                    "shared_entries": [*item.shared_entries, entry],
                    "updated_at": datetime.now(timezone.utc),
                })
                document.items[index] = updated
                self._store.save_series(document)
                return self._view(updated)
        raise NotFoundError("系列不存在或已被删除")

    def delete_shared_entry(self, series_id: str, entry_id: str) -> SeriesView:
        with self._lock:
            document = self._store.load_series()
            for index, item in enumerate(document.items):
                if item.id != series_id:
                    continue
                remaining = [entry for entry in item.shared_entries if entry.id != entry_id]
                if len(remaining) == len(item.shared_entries):
                    raise NotFoundError("共享设定不存在或已被删除")
                updated = item.model_copy(update={
                    "shared_entries": remaining,
                    "updated_at": datetime.now(timezone.utc),
                })
                document.items[index] = updated
                self._store.save_series(document)
                return self._view(updated)
        raise NotFoundError("系列不存在或已被删除")

    def sync_to_project(
        self, context: ProjectContext, series_id: str, idempotency_key: str
    ) -> SeriesSyncResult:
        series = self.require_exists(series_id)
        summary = self._projects.summary_for(context.project_id)
        if summary.series_id != series_id:
            raise BusinessRuleError("当前作品尚未加入该系列，请先把作品加入系列")
        with self._lock:
            existing = self._settings.get_bible(context).entries
            existing_keys = {(entry.type, entry.name) for entry in existing}
            new_entries: list[SettingEntryCreateRequest] = []
            created: list[str] = []
            skipped: list[str] = []
            for entry in series.shared_entries:
                setting_name = _series_setting_name(entry.name)
                if (entry.type, setting_name) in existing_keys:
                    skipped.append(f"{entry.name}（已存在）")
                    continue
                existing_keys.add((entry.type, setting_name))
                new_entries.append(SettingEntryCreateRequest(
                    type=entry.type,
                    name=setting_name,
                    aliases=list(entry.aliases),
                    fields=dict(entry.fields),
                    body=_series_entry_body(series, entry),
                ))
                created.append(setting_name)
            if new_entries:
                self._settings.append_entries(context, new_entries, idempotency_key)
            if not series.shared_entries:
                note = "该系列还没有共享设定，请先添加共享世界观条目。"
            elif not created:
                note = "共享设定已全部存在于当前作品，无需重复写入。"
            else:
                note = "共享设定已写入当前作品设定库；后续系列更新可再次同步补齐。"
            return SeriesSyncResult(
                series_id=series.id,
                series_name=series.name,
                project_id=context.project_id,
                entries_created=created,
                skipped=skipped,
                note=note,
            )