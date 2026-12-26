"""Studio local library use cases: prompts, knowledge cards and UI preferences.

Data lives in the app data directory (see ``app.storage.local_library``); this
service serializes read-modify-write and hands typed contracts to the API.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from uuid import uuid4

from app.domain.prompt_templates import builtin_prompt_cards
from app.models import (
    BusinessRuleError,
    ConflictError,
    KnowledgeCard,
    KnowledgeCardInput,
    NotFoundError,
    ProjectSummary,
    PromptCard,
    PromptCardInput,
    PromptLibraryDocument,
    RAIL_PREFERENCE_TABS,
    RAIL_WIDTH_MAX,
    RAIL_WIDTH_MIN,
    ShelfEntry,
    ShelfStateUpdate,
    UiPreferences,
    UiPreferencesUpdate,
)
from app.storage.local_library import LocalLibraryStore
from app.use_cases.library_seed import ensure_builtin_library

DELETE_CONFIRMATION = "确认删除"


def _newest_first(items: list) -> list:
    return sorted(items, key=lambda item: item.updated_at, reverse=True)


class LocalLibraryService:
    """Author-owned prompt templates and knowledge cards on the local disk."""

    def __init__(self, store: LocalLibraryStore | None = None):
        self._store = store or LocalLibraryStore()
        self._lock = threading.RLock()

    # --- prompts ---------------------------------------------------------

    def list_prompts(self) -> list[PromptCard]:
        with self._lock:
            ensure_builtin_library(self._store)
            return _newest_first(self._load_prompt_document().items)

    def ensure_builtin_prompts(self) -> PromptLibraryDocument:
        """Merge shipped prompt templates into the prompts file without touching packs."""

        with self._lock:
            return self._load_prompt_document()

    def restore_builtin_prompts(self) -> list[PromptCard]:
        """Add back any missing shipped templates without touching existing ones."""

        with self._lock:
            ensure_builtin_library(self._store)
            state = self._store.load_state()
            if state.removed_builtin_ids:
                state = state.model_copy(update={"removed_builtin_ids": []})
                self._store.save_state(state)
            document = self._load_prompt_document()
            existing = {item.id for item in document.items}
            added = [card for card in builtin_prompt_cards() if card.id not in existing]
            if added:
                document.items.extend(added)
                self._store.save_prompts(document)
            return _newest_first(document.items)

    def _load_prompt_document(self) -> PromptLibraryDocument:
        """Load prompts and merge shipped templates this account has never seen.

        Old accounts already own a prompts file, so new built-ins added in later
        versions would otherwise never show up. Built-ins the author explicitly
        deleted are remembered in ``library-state.json`` (removedBuiltinIds) and
        stay deleted until they choose 「恢复内置模板」.
        """

        exists = self._store.prompts_path.exists()
        document = self._store.load_prompts()
        removed = set(self._store.load_state().removed_builtin_ids)
        present = {item.id for item in document.items}
        missing = [card for card in builtin_prompt_cards() if card.id not in present and card.id not in removed]
        if missing:
            document.items.extend(missing)
        if missing or not exists:
            self._store.save_prompts(document)
        return document

    def create_prompt(self, payload: PromptCardInput) -> PromptCard:
        with self._lock:
            document = self._load_prompt_document()
            card = PromptCard(
                id=f"prompt-{uuid4().hex}",
                title=payload.title.strip(),
                category=payload.category.strip(),
                content=payload.content.strip(),
                updated_at=datetime.now(timezone.utc),
            )
            document.items.append(card)
            self._store.save_prompts(document)
            return card

    def update_prompt(self, prompt_id: str, payload: PromptCardInput) -> PromptCard:
        with self._lock:
            document = self._load_prompt_document()
            for index, item in enumerate(document.items):
                if item.id == prompt_id:
                    updated = item.model_copy(
                        update={
                            "title": payload.title.strip(),
                            "category": payload.category.strip(),
                            "content": payload.content.strip(),
                            "updated_at": datetime.now(timezone.utc),
                        }
                    )
                    document.items[index] = updated
                    self._store.save_prompts(document)
                    return updated
            raise NotFoundError("提示词不存在或已被删除")

    def delete_prompt(self, prompt_id: str, confirmation: str) -> None:
        if confirmation != DELETE_CONFIRMATION:
            raise BusinessRuleError("删除提示词需要明确确认")
        with self._lock:
            document = self._load_prompt_document()
            target = next((item for item in document.items if item.id == prompt_id), None)
            if target is None:
                raise NotFoundError("提示词不存在或已被删除")
            document.items = [item for item in document.items if item.id != prompt_id]
            if target.builtin:
                state = self._store.load_state()
                if prompt_id not in state.removed_builtin_ids:
                    state = state.model_copy(update={
                        "removed_builtin_ids": [*state.removed_builtin_ids, prompt_id],
                    })
                    self._store.save_state(state)
            self._store.save_prompts(document)

    # --- knowledge cards -------------------------------------------------

    def list_knowledge_cards(self) -> list[KnowledgeCard]:
        with self._lock:
            ensure_builtin_library(self._store)
            return _newest_first(self._store.load_knowledge().items)

    def create_knowledge_card(self, payload: KnowledgeCardInput) -> KnowledgeCard:
        with self._lock:
            document = self._store.load_knowledge()
            card = KnowledgeCard(
                id=f"card-{uuid4().hex}",
                title=payload.title.strip(),
                tag=payload.tag.strip(),
                content=payload.content.strip(),
                updated_at=datetime.now(timezone.utc),
            )
            document.items.append(card)
            self._store.save_knowledge(document)
            return card

    def update_knowledge_card(self, card_id: str, payload: KnowledgeCardInput) -> KnowledgeCard:
        with self._lock:
            document = self._store.load_knowledge()
            for index, item in enumerate(document.items):
                if item.id == card_id:
                    updated = item.model_copy(
                        update={
                            "title": payload.title.strip(),
                            "tag": payload.tag.strip(),
                            "content": payload.content.strip(),
                            "updated_at": datetime.now(timezone.utc),
                        }
                    )
                    document.items[index] = updated
                    self._store.save_knowledge(document)
                    return updated
            raise NotFoundError("知识卡不存在或已被删除")

    def delete_knowledge_card(self, card_id: str, confirmation: str) -> None:
        if confirmation != DELETE_CONFIRMATION:
            raise BusinessRuleError("删除知识卡需要明确确认")
        with self._lock:
            document = self._store.load_knowledge()
            remaining = [item for item in document.items if item.id != card_id]
            if len(remaining) == len(document.items):
                raise NotFoundError("知识卡不存在或已被删除")
            document.items = remaining
            self._store.save_knowledge(document)

    # --- UI preferences --------------------------------------------------

    def get_preferences(self) -> UiPreferences:
        return self._store.load_preferences()

    def update_preferences(self, payload: UiPreferencesUpdate) -> UiPreferences:
        with self._lock:
            current = self._store.load_preferences()
            update: dict = {}
            if "nav_collapsed" in payload.model_fields_set and payload.nav_collapsed is not None:
                update["nav_collapsed"] = payload.nav_collapsed
            if "guide_dismissed" in payload.model_fields_set and payload.guide_dismissed is not None:
                update["guide_dismissed"] = payload.guide_dismissed
            if "rail_widths" in payload.model_fields_set and payload.rail_widths is not None:
                widths = dict(current.rail_widths)
                for tab, width in payload.rail_widths.items():
                    if tab not in RAIL_PREFERENCE_TABS or not (RAIL_WIDTH_MIN <= width <= RAIL_WIDTH_MAX):
                        raise BusinessRuleError("界面偏好参数不合法")
                    widths[tab] = int(width)
                update["rail_widths"] = widths
            if not update:
                return current
            updated = current.model_copy(update=update)
            self._store.save_preferences(updated)
            return updated

    # --- shelf state (pin / archive per project) -------------------------

    def annotate_projects(self, projects: list[ProjectSummary]) -> list[ProjectSummary]:
        """Merge app-level shelf state into summaries; pinned works come first."""

        try:
            entries = self._store.load_shelf().entries
        except ConflictError:
            # 书架索引损坏不应让作品列表打不开；回退到默认展示状态。
            entries = {}
        annotated = []
        for item in projects:
            entry = entries.get(str(item.project_id))
            annotated.append(item.model_copy(update={
                "pinned": bool(entry and entry.pinned),
                "archived": bool(entry and entry.archived),
            }))

        def sort_key(item: ProjectSummary):
            entry = entries.get(str(item.project_id))
            if entry and entry.pinned:
                pinned_at = entry.pinned_at.timestamp() if entry.pinned_at else 0.0
                return (0, -pinned_at, item.name, str(item.project_id))
            return (1, 0.0, item.name, str(item.project_id))

        return sorted(annotated, key=sort_key)

    def set_shelf_state(self, project_id: str, payload: ShelfStateUpdate) -> ShelfEntry:
        with self._lock:
            document = self._store.load_shelf()
            current = document.entries.get(project_id) or ShelfEntry()
            update: dict = {}
            if "pinned" in payload.model_fields_set and payload.pinned is not None:
                update["pinned"] = payload.pinned
                if payload.pinned and not current.pinned:
                    update["pinned_at"] = datetime.now(timezone.utc)
                elif not payload.pinned:
                    update["pinned_at"] = None
            if "archived" in payload.model_fields_set and payload.archived is not None:
                update["archived"] = payload.archived
            if not update:
                return current
            entry = current.model_copy(update=update)
            document.entries[project_id] = entry
            self._store.save_shelf(document)
            return entry

    def forget_shelf(self, project_id: str) -> None:
        """Drop shelf state after a project is removed from the shelf."""

        try:
            with self._lock:
                document = self._store.load_shelf()
                if project_id in document.entries:
                    document.entries.pop(project_id)
                    self._store.save_shelf(document)
        except ConflictError:
            # 书架索引损坏不阻断作品移除本身。
            pass