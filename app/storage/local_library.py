"""App-level studio library storage (prompts, knowledge cards, UI preferences).

These documents belong to the author's workstation, not to any single book, so
they live under ``%LOCALAPPDATA%\\ShimoWritingWorkbench`` beside the model
credential — outside every project root, backup archive and export. The desktop
shell runs its webview in private mode on an ephemeral port, so browser
localStorage cannot be used for anything that must survive a restart.

Writes are atomic (sibling temp file + replace). A damaged file is reported as
a conflict instead of being silently replaced, so the author can back it up.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import threading

from app.storage.atomic import atomic_write_text
from app.user_context import get_current_user_id

from app.models import (
    AuthenticationError,
    BookTemplateLibraryDocument,
    ConflictError,
    KnowledgeLibraryDocument,
    LibraryLocalState,
    MarketplaceDocument,
    PromptLibraryDocument,
    SeriesLibraryDocument,
    ShelfDocument,
    UiPreferences,
)

APP_DATA_DIR_NAME = "ShimoWritingWorkbench"
LIBRARY_DIR_NAME = "library"
PROMPTS_FILE_NAME = "prompts.json"
KNOWLEDGE_FILE_NAME = "knowledge-cards.json"
PREFERENCES_FILE_NAME = "preferences.json"
SHELF_FILE_NAME = "shelf.json"
BOOK_TEMPLATES_FILE_NAME = "book-templates.json"
SERIES_FILE_NAME = "series.json"
MARKETPLACE_FILE_NAME = "marketplace.json"
LIBRARY_STATE_FILE_NAME = "library-state.json"


def default_app_data_dir() -> Path:
    """Resolve the one authoritative app data directory, never project-relative."""

    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    return base / APP_DATA_DIR_NAME


class LocalLibraryStore:
    """Read/write the studio library documents under the app data directory."""

    def __init__(self, root: Path | None = None, per_user: bool = False):
        self._base_root = Path(root) if root is not None else default_app_data_dir()
        self._per_user = per_user
        self.lock = threading.RLock()

    @property
    def root(self) -> Path:
        if self._per_user:
            user_id = get_current_user_id()
            if not user_id:
                raise AuthenticationError("请先登录")
            return self._base_root / "users" / user_id
        return self._base_root

    @property
    def prompts_path(self) -> Path:
        return self.root / LIBRARY_DIR_NAME / PROMPTS_FILE_NAME

    @property
    def knowledge_path(self) -> Path:
        return self.root / LIBRARY_DIR_NAME / KNOWLEDGE_FILE_NAME

    @property
    def preferences_path(self) -> Path:
        return self.root / PREFERENCES_FILE_NAME

    @property
    def shelf_path(self) -> Path:
        return self.root / SHELF_FILE_NAME

    @property
    def book_templates_path(self) -> Path:
        return self.root / LIBRARY_DIR_NAME / BOOK_TEMPLATES_FILE_NAME

    @property
    def series_path(self) -> Path:
        return self.root / LIBRARY_DIR_NAME / SERIES_FILE_NAME

    @property
    def marketplace_path(self) -> Path:
        return self.root / LIBRARY_DIR_NAME / MARKETPLACE_FILE_NAME

    @property
    def state_path(self) -> Path:
        return self.root / LIBRARY_DIR_NAME / LIBRARY_STATE_FILE_NAME

    def load_state(self) -> LibraryLocalState:
        state = self._read(self.state_path, LibraryLocalState, "账号库状态")
        return self._absorb_inline_state(state)

    def save_state(self, state: LibraryLocalState) -> None:
        self._write(self.state_path, state)

    def _absorb_inline_state(self, state: LibraryLocalState) -> LibraryLocalState:
        """把曾内联写在 prompts.json / marketplace.json 里的状态字段挪到 sidecar。

        过渡版本把 removedBuiltinIds 写进了 prompts.json、把 disabledBuiltin 写进了
        marketplace.json；而旧版打包客户端读这两个文件时是 extra="forbid"，会直接
        报「数据损坏」。这里做一次幂等搬迁：字段移入 library-state.json，原文件
        只保留旧模型认识的键。
        """

        removed = list(state.removed_builtin_ids)
        disabled = list(state.disabled_builtin)
        pending: list[tuple[Path, dict]] = []
        for path, key, target in (
            (self.prompts_path, "removedBuiltinIds", removed),
            (self.marketplace_path, "disabledBuiltin", disabled),
        ):
            try:
                raw = json.loads(path.read_text("utf-8"))
            except (OSError, UnicodeError, ValueError):
                # 文件缺失或本身损坏时交给正常读取流程去报错，不在这里吞掉。
                continue
            if not isinstance(raw, dict) or key not in raw:
                continue
            values = raw.pop(key)
            if isinstance(values, list):
                for value in values:
                    if isinstance(value, str) and value not in target:
                        target.append(value)
            pending.append((path, raw))
        if not pending:
            return state
        merged = state.model_copy(update={
            "removed_builtin_ids": removed,
            "disabled_builtin": disabled,
        })
        # Persist the sidecar before removing either inline source field. If a
        # later cleanup fails, the next run can safely repeat the migration.
        self._write(self.state_path, merged)
        for path, raw in pending:
            atomic_write_text(
                path,
                json.dumps(raw, ensure_ascii=False, indent=2) + "\n",
                "本地工作室数据写入失败",
            )
        return merged

    def load_prompts(self) -> PromptLibraryDocument:
        # 先触发一次状态读取：若文件里还留着过渡版本的内联状态字段，会被搬去 sidecar。
        self.load_state()
        return self._read(self.prompts_path, PromptLibraryDocument, "提示词")

    def save_prompts(self, document: PromptLibraryDocument) -> None:
        self._write(self.prompts_path, document)

    def load_knowledge(self) -> KnowledgeLibraryDocument:
        return self._read(self.knowledge_path, KnowledgeLibraryDocument, "知识卡")

    def save_knowledge(self, document: KnowledgeLibraryDocument) -> None:
        self._write(self.knowledge_path, document)

    def load_preferences(self) -> UiPreferences:
        return self._read(self.preferences_path, UiPreferences, "界面偏好")

    def save_preferences(self, preferences: UiPreferences) -> None:
        self._write(self.preferences_path, preferences)

    def load_shelf(self) -> ShelfDocument:
        return self._read(self.shelf_path, ShelfDocument, "书架")

    def save_shelf(self, document: ShelfDocument) -> None:
        self._write(self.shelf_path, document)

    def load_book_templates(self) -> BookTemplateLibraryDocument:
        return self._read(self.book_templates_path, BookTemplateLibraryDocument, "拆书模板")

    def save_book_templates(self, document: BookTemplateLibraryDocument) -> None:
        self._write(self.book_templates_path, document)

    def load_series(self) -> SeriesLibraryDocument:
        return self._read(self.series_path, SeriesLibraryDocument, "系列")

    def save_series(self, document: SeriesLibraryDocument) -> None:
        self._write(self.series_path, document)

    def load_marketplace(self) -> MarketplaceDocument:
        # 同上：先把可能的过渡字段搬到 sidecar，避免旧发布包里 extra="forbid" 报损坏。
        self.load_state()
        return self._read(self.marketplace_path, MarketplaceDocument, "模板与插件市场")

    def save_marketplace(self, document: MarketplaceDocument) -> None:
        self._write(self.marketplace_path, document)

    def _read(self, path: Path, model, label: str):
        if not path.exists():
            return model()
        try:
            raw = json.loads(path.read_text("utf-8"))
            return model.model_validate(raw)
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError(f"{label}数据文件损坏，请备份该文件后修复或删除重试") from exc

    def _write(self, path: Path, document) -> None:
        content = (
            json.dumps(document.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2)
            + "\n"
        )
        atomic_write_text(path, content, "本地工作室数据写入失败")