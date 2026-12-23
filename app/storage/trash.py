"""App-level recoverable trash storage under the local app data directory."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from uuid import uuid4

from app.models import AuthenticationError, ConflictError, TrashDocument, TrashEntry
from app.storage.atomic import atomic_write_text
from app.storage.local_library import LIBRARY_DIR_NAME, default_app_data_dir
from app.user_context import get_current_user_id

TRASH_INDEX_NAME = "trash.json"
TRASH_DIR_NAME = "trash"
TRASH_ID_PATTERN = re.compile(r"^trash-[0-9a-f]{32}$")


class TrashStore:
    """Index + payload folders; never stores anything inside a project root."""

    def __init__(self, root: Path | None = None, per_user: bool = False):
        self._base_root = Path(root) if root is not None else default_app_data_dir()
        self._per_user = per_user

    @property
    def root(self) -> Path:
        if self._per_user:
            user_id = get_current_user_id()
            if not user_id:
                raise AuthenticationError("请先登录")
            return self._base_root / "users" / user_id
        return self._base_root

    @property
    def library_dir(self) -> Path:
        return self.root / LIBRARY_DIR_NAME

    @property
    def index_path(self) -> Path:
        return self.library_dir / TRASH_INDEX_NAME

    @property
    def payload_root(self) -> Path:
        return self.library_dir / TRASH_DIR_NAME

    def payload_dir(self, trash_id: str) -> Path:
        if not TRASH_ID_PATTERN.fullmatch(trash_id):
            raise ValueError("Invalid trash id")
        return self.payload_root / trash_id

    def load_index(self) -> TrashDocument:
        if not self.index_path.exists():
            return TrashDocument()
        try:
            return TrashDocument.model_validate_json(self.index_path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("回收站索引损坏，请备份该文件后修复或删除重试") from exc

    def save_index(self, document: TrashDocument) -> None:
        atomic_write_text(
            self.index_path,
            json.dumps(document.model_dump(mode="json", by_alias=True),
                       ensure_ascii=False, indent=2) + "\n",
            "回收站索引写入失败",
        )

    def write_chapter_payload(self, trash_id: str, payload: dict) -> None:
        directory = self.payload_dir(trash_id)
        atomic_write_text(
            directory / "chapter.json",
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            "章节暂存到回收站失败，未删除原章节",
        )

    def read_chapter_payload(self, trash_id: str) -> dict:
        path = self.payload_dir(trash_id) / "chapter.json"
        try:
            return json.loads(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("回收站中的章节数据损坏，无法恢复") from exc

    def move_directory(self, source: Path, target: Path) -> None:
        """Move a directory into or out of the trash, crossing volumes if needed.

        Same-volume moves are one atomic rename. Cross-volume moves copy into a
        hidden staging sibling, publish it at ``target``, then detach ``source``
        before best-effort cleanup. A failed cleanup can therefore never delete
        the only complete copy of the directory.
        """

        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.rename(source, target)
            return
        except OSError:
            pass
        if not source.exists():
            raise ConflictError("移动书库目录失败：源目录不存在")

        staging = target.with_name(f".{target.name}.{uuid4().hex}.staging")
        copy_published = False
        try:
            shutil.copytree(source, staging, symlinks=True)
            os.rename(staging, target)
            copy_published = True
        except OSError as exc:
            shutil.rmtree(staging, ignore_errors=True)
            if copy_published and target.exists():
                shutil.rmtree(target, ignore_errors=True)
            raise ConflictError("移动书库目录失败，请关闭占用目录的程序后重试") from exc

        # The target now holds a complete copy. Detach the source path atomically
        # first so a partially-failed cleanup cannot leave a half-deleted shelf
        # entry; leftover tombstone cleanup is best-effort.
        tombstone = source.with_name(f".{source.name}.{uuid4().hex}.trash")
        try:
            os.rename(source, tombstone)
        except OSError as exc:
            shutil.rmtree(target, ignore_errors=True)
            raise ConflictError("移动书库目录失败，本地书库未改动") from exc
        shutil.rmtree(tombstone, ignore_errors=True)

    def remove_payload(self, trash_id: str) -> None:
        directory = self.payload_dir(trash_id)
        if directory.exists():
            shutil.rmtree(directory, ignore_errors=True)

    def discard_unindexed(self, trash_id: str) -> None:
        """Best-effort cleanup used when a delete transaction rolls back."""

        try:
            self.remove_payload(trash_id)
        except (OSError, ValueError):
            pass


__all__ = ["TrashStore", "TRASH_ID_PATTERN", "TrashEntry"]