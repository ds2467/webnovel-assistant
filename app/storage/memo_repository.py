"""Author memo storage: multiple named memos in one JSON store plus legacy migration.

Canonical data lives in ``01-设定/备忘录.json`` as a list of ``{id, title, content,
updatedAt}`` items. Older projects that only have ``01-设定/备忘录.md`` are read as a
single default memo and migrated into the JSON store on first write. The legacy
markdown file stays in sync with the first memo for human-readable backups.
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

from app.domain.text import file_hash, hash_bytes, normalize_text
from app.models import (
    BusinessRuleError,
    ConflictError,
    FileState,
    MemoDocument,
    MemoItem,
    MemoListDocument,
    NotFoundError,
)
from app.storage.atomic import AtomicFileWriter
from app.storage.locks import LockManager
from app.storage.paths import PathGuard


MEMO_PATH = "01-设定/备忘录.md"
MEMO_STORE_PATH = "01-设定/备忘录.json"
MEMO_STORE_VERSION = 1
DEFAULT_MEMO_ID = "memo-default"
DEFAULT_MEMO_TITLE = "默认备忘录"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_title(title: str, fallback: str) -> str:
    cleaned = title.strip()[:100]
    return cleaned or fallback


class MemoRepository:
    """Read and atomically replace memo items with optimistic hashing."""

    def _load(self, root: Path) -> tuple[list[dict], str]:
        store = PathGuard.resolve_relative(root, MEMO_STORE_PATH)
        if store.is_file():
            try:
                raw = json.loads(store.read_text("utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise ConflictError("备忘录文件损坏，请从备份恢复或修复后重试") from exc
            if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
                raise ConflictError("备忘录文件格式无效，请从备份恢复")
            items: list[dict] = []
            for entry in raw["items"]:
                if not isinstance(entry, dict):
                    raise ConflictError("备忘录文件格式无效，请从备份恢复")
                item_id = str(entry.get("id") or "").strip()
                if not item_id:
                    continue
                items.append({
                    "id": item_id,
                    "title": _clean_title(str(entry.get("title") or ""), "备忘录"),
                    "content": normalize_text(str(entry.get("content") or "")),
                    "updatedAt": str(entry.get("updatedAt") or ""),
                })
            return items, file_hash(store)

        legacy = PathGuard.resolve_relative(root, MEMO_PATH)
        if legacy.is_file():
            try:
                content = normalize_text(legacy.read_text("utf-8"))
            except (OSError, UnicodeError) as exc:
                raise ConflictError("备忘录文件无法读取") from exc
            return ([{
                "id": DEFAULT_MEMO_ID,
                "title": DEFAULT_MEMO_TITLE,
                "content": content,
                "updatedAt": "",
            }], file_hash(legacy))

        # 新项目：虚拟出一个默认备忘录，首次保存时落盘。
        return ([{
            "id": DEFAULT_MEMO_ID,
            "title": DEFAULT_MEMO_TITLE,
            "content": "",
            "updatedAt": "",
        }], hash_bytes(b""))

    def _document(self, items: list[dict], source_hash: str) -> MemoListDocument:
        return MemoListDocument(
            items=[MemoItem(**item) for item in items],
            source_hash=source_hash,
        )

    def _aggregate(self, items: list[dict]) -> str:
        nonempty = [item for item in items if item["content"].strip()]
        if not nonempty:
            return ""
        if len(nonempty) == 1:
            return nonempty[0]["content"]
        return "\n\n".join(
            f"【{item['title']}】\n{item['content'].strip()}" for item in nonempty
        )

    def _save(self, root: Path, items: list[dict], expected_hash: str | None) -> str:
        store = PathGuard.resolve_relative(root, MEMO_STORE_PATH)
        legacy = PathGuard.resolve_relative(root, MEMO_PATH)
        with LockManager(root).transaction([store, legacy]):
            current_items, current_hash = self._load(root)
            if expected_hash is not None and expected_hash != current_hash:
                raise ConflictError("备忘录已在别处更新，请刷新后再保存")
            del current_items
            payload = json.dumps(
                {"version": MEMO_STORE_VERSION, "items": items},
                ensure_ascii=False,
                indent=2,
            ) + "\n"
            # 保留可读的 备忘录.md：始终同步第一条备忘录的正文。
            primary = items[0] if items else None
            self._atomic_write(store, payload)
            self._atomic_write(legacy, primary["content"] if primary else "")
            return file_hash(store)

    def _atomic_write(self, path: Path, content: str) -> None:
        exists = path.is_file()
        AtomicFileWriter().write_text(
            path,
            content,
            FileState.PRESENT if exists else FileState.ABSENT,
            file_hash(path) if exists else None,
        )

    def read(self, root: Path) -> MemoDocument:
        """All memos rendered as one text block for AI context injection."""
        items, source_hash = self._load(root)
        return MemoDocument(content=self._aggregate(items), source_hash=source_hash)

    def list_items(self, root: Path) -> MemoListDocument:
        items, source_hash = self._load(root)
        return self._document(items, source_hash)

    def create(self, root: Path, title: str, content: str, expected_hash: str | None = None) -> MemoListDocument:
        items, _ = self._load(root)
        existing_snapshot = [dict(item) for item in items]
        fallback = f"备忘录 {len(existing_snapshot) + 1}"
        items.append({
            "id": f"memo-{secrets.token_hex(6)}",
            "title": _clean_title(title, fallback),
            "content": normalize_text(content),
            "updatedAt": _now(),
        })
        source_hash = self._save(root, items, expected_hash)
        return self._document(items, source_hash)

    def update_item(
        self,
        root: Path,
        memo_id: str,
        title: str | None,
        content: str,
        expected_hash: str | None = None,
    ) -> MemoListDocument:
        items, _ = self._load(root)
        target = next((item for item in items if item["id"] == memo_id), None)
        if target is None:
            raise NotFoundError("备忘录不存在")
        if title is not None:
            target["title"] = _clean_title(title, target["title"] or "备忘录")
        target["content"] = normalize_text(content)
        target["updatedAt"] = _now()
        source_hash = self._save(root, items, expected_hash)
        return self._document(items, source_hash)

    def delete_item(
        self,
        root: Path,
        memo_id: str,
        confirmation: str,
        expected_hash: str | None = None,
    ) -> MemoListDocument:
        if confirmation.strip() != "确认删除":
            raise BusinessRuleError("请输入确认删除以移除备忘录")
        items, _ = self._load(root)
        if len(items) <= 1:
            raise BusinessRuleError("至少保留一个备忘录")
        if not any(item["id"] == memo_id for item in items):
            raise NotFoundError("备忘录不存在")
        remaining = [item for item in items if item["id"] != memo_id]
        source_hash = self._save(root, remaining, expected_hash)
        return self._document(remaining, source_hash)

    def write(self, root: Path, content: str, expected_hash: str | None = None) -> MemoDocument:
        """Legacy single-memo write: update the first memo and return aggregated text."""
        items, _ = self._load(root)
        if not items:
            items = [{
                "id": DEFAULT_MEMO_ID,
                "title": DEFAULT_MEMO_TITLE,
                "content": "",
                "updatedAt": "",
            }]
        items[0]["content"] = normalize_text(content)
        items[0]["updatedAt"] = _now()
        self._save(root, items, expected_hash)
        return self.read(root)