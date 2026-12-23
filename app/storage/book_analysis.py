"""App-level storage for AI 拆书 references.

Reference TXT files are deliberately kept outside every project root and the
project shelf. The JSON index stores metadata plus the structured report; the
raw reference text lives in a sibling file per analysis so listing never loads
large manuscripts into memory.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from app.models import (
    AuthenticationError,
    BookAnalysisLibraryDocument,
    BookAnalysisRecord,
    ConflictError,
    NotFoundError,
)
from app.storage.atomic import atomic_write_text
from app.storage.local_library import LIBRARY_DIR_NAME, default_app_data_dir
from app.user_context import get_current_user_id

BOOK_ANALYSES_FILE_NAME = "book-analyses.json"
BOOK_ANALYSES_FILES_DIR = "book-analysis-files"
ANALYSIS_ID_PATTERN = re.compile(r"^ba-[0-9a-f]{12}$")


class BookAnalysisStore:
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
    def index_path(self) -> Path:
        return self.root / LIBRARY_DIR_NAME / BOOK_ANALYSES_FILE_NAME

    @property
    def files_dir(self) -> Path:
        return self.root / LIBRARY_DIR_NAME / BOOK_ANALYSES_FILES_DIR

    def list(self) -> list[BookAnalysisRecord]:
        return list(self._load().items)

    def get(self, analysis_id: str) -> BookAnalysisRecord:
        for record in self._load().items:
            if record.id == analysis_id:
                return record
        raise NotFoundError("拆书参考不存在")

    def text_path(self, analysis_id: str) -> Path:
        if not ANALYSIS_ID_PATTERN.fullmatch(analysis_id):
            raise NotFoundError("拆书参考不存在")
        return self.files_dir / f"{analysis_id}.txt"

    def read_text(self, analysis_id: str) -> str:
        path = self.text_path(analysis_id)
        if not path.exists():
            raise NotFoundError("拆书参考正文不存在")
        try:
            return path.read_text("utf-8")
        except (OSError, UnicodeError) as exc:
            raise ConflictError("拆书参考正文读取失败") from exc

    def add(self, record: BookAnalysisRecord, text: str) -> BookAnalysisRecord:
        document = self._load()
        document.items.append(record)
        self._write_text(record.id, text)
        self._write_index(document)
        return record

    def save_report(
        self,
        analysis_id: str,
        *,
        report,
        model: str,
        total_tokens: int,
        estimated_cost_cny: float,
    ) -> BookAnalysisRecord:
        document = self._load()
        for index, record in enumerate(document.items):
            if record.id == analysis_id:
                updated = record.model_copy(update={
                    "report": report,
                    "model": model,
                    "total_tokens": total_tokens,
                    "estimated_cost_cny": estimated_cost_cny,
                    "updated_at": datetime.now(timezone.utc),
                })
                document.items[index] = updated
                self._write_index(document)
                return updated
        raise NotFoundError("拆书参考不存在")

    def delete(self, analysis_id: str) -> None:
        document = self._load()
        kept = [record for record in document.items if record.id != analysis_id]
        if len(kept) == len(document.items):
            raise NotFoundError("拆书参考不存在")
        document.items = kept
        path = self.text_path(analysis_id)
        # Remove the payload first: if the index write then fails, the record
        # still points at a readable file instead of a dangling missing one.
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise ConflictError("拆书参考正文删除失败") from exc
        try:
            self._write_index(document)
        except ConflictError:
            # Best effort restore of the text is impossible once deleted;
            # surface the index error so the caller can retry safely.
            raise

    def _load(self) -> BookAnalysisLibraryDocument:
        path = self.index_path
        if not path.exists():
            return BookAnalysisLibraryDocument()
        try:
            return BookAnalysisLibraryDocument.model_validate_json(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("拆书索引文件损坏，请备份后修复或删除重试") from exc

    def _write_index(self, document: BookAnalysisLibraryDocument) -> None:
        self._atomic_write(
            self.index_path,
            json.dumps(document.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2) + "\n",
        )

    def _write_text(self, analysis_id: str, text: str) -> None:
        self._atomic_write(self.text_path(analysis_id), text)

    @staticmethod
    def _atomic_write(path: Path, content: str) -> None:
        atomic_write_text(path, content, "拆书数据写入失败")