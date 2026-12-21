"""Author memo storage: one authoritative Markdown file per project."""

from __future__ import annotations

from pathlib import Path

from app.domain.text import file_hash, hash_bytes, normalize_text
from app.models import ConflictError, FileState, MemoDocument
from app.storage.atomic import AtomicFileWriter
from app.storage.locks import LockManager
from app.storage.paths import PathGuard


MEMO_PATH = "01-设定/备忘录.md"


class MemoRepository:
    """Read and atomically replace the author's memo with optimistic hashing."""

    def read(self, root: Path) -> MemoDocument:
        path = PathGuard.resolve_relative(root, MEMO_PATH)
        if not path.exists():
            return MemoDocument(content="", source_hash=hash_bytes(b""))
        try:
            content = normalize_text(path.read_text("utf-8"))
        except (OSError, UnicodeError) as exc:
            raise ConflictError("备忘录文件无法读取") from exc
        return MemoDocument(content=content, source_hash=file_hash(path))

    def write(self, root: Path, content: str, expected_hash: str | None = None) -> MemoDocument:
        path = PathGuard.resolve_relative(root, MEMO_PATH)
        normalized = normalize_text(content)
        with LockManager(root).transaction([path]):
            exists = path.is_file()
            current_hash = file_hash(path) if exists else hash_bytes(b"")
            if expected_hash is not None and expected_hash != current_hash:
                raise ConflictError("备忘录已在别处更新，请刷新后再保存")
            AtomicFileWriter().write_text(
                path,
                normalized,
                FileState.PRESENT if exists else FileState.ABSENT,
                file_hash(path) if exists else None,
            )
            return MemoDocument(content=normalized, source_hash=file_hash(path))