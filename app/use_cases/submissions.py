"""P3-27: per-project submission tracking ledger.

Records live in the work's canonical ``13-投稿/submissions.json`` directory so
they travel with backups/exports and never touch manuscript files.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import threading
from uuid import uuid4

from app.models import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    ProjectContext,
    SubmissionCreateRequest,
    SubmissionDocument,
    SubmissionRecord,
    SubmissionUpdateRequest,
)
from app.storage.locks import LockManager
from app.storage.paths import PathGuard
from app.storage.repositories import ChapterRepository
from app.storage.atomic import atomic_write_text

SUBMISSIONS_RELATIVE = "13-投稿/submissions.json"
MAX_MATERIALS = 30


def _clean_materials(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    for raw in values:
        item = str(raw).strip()[:80]
        if item and item not in cleaned:
            cleaned.append(item)
        if len(cleaned) >= MAX_MATERIALS:
            break
    return cleaned


class SubmissionService:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._chapters = ChapterRepository()

    def _path(self, context: ProjectContext):
        return PathGuard.resolve(context.root, SUBMISSIONS_RELATIVE, context.grant)

    def get(self, context: ProjectContext) -> SubmissionDocument:
        return self._read(context)

    def _read(self, context: ProjectContext) -> SubmissionDocument:
        path = PathGuard.resolve_relative(context.root, SUBMISSIONS_RELATIVE)
        if not path.exists():
            return SubmissionDocument()
        try:
            document = SubmissionDocument.model_validate_json(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("投稿记录文件损坏，请备份后修复再试") from exc
        return SubmissionDocument(
            schema_version=document.schema_version,
            items=sorted(document.items, key=lambda item: item.updated_at, reverse=True),
            updated_at=document.updated_at,
        )

    def _write(self, context: ProjectContext, document: SubmissionDocument) -> None:
        path = self._path(context)
        payload = json.dumps(
            document.model_dump(mode="json", by_alias=True),
            ensure_ascii=False, indent=2,
        ) + "\n"
        atomic_write_text(path, payload, "投稿记录保存失败")

    def _book_word_count(self, context: ProjectContext) -> int:
        try:
            return sum(
                int(getattr(item.metadata, "word_count", 0) or 0)
                for item in self._chapters.list(context.root)
            )
        except Exception:
            return 0

    def create(self, context: ProjectContext, payload: SubmissionCreateRequest) -> SubmissionDocument:
        platform = payload.platform.strip()
        if not platform:
            raise BusinessRuleError("投稿平台不能为空")
        now = datetime.now(timezone.utc)
        word_count = payload.word_count
        if word_count is None:
            book_words = self._book_word_count(context)
            word_count = book_words if book_words > 0 else None
        record = SubmissionRecord(
            id=f"sub-{uuid4().hex[:12]}",
            platform=platform,
            channel=payload.channel.strip(),
            target=payload.target.strip(),
            status=payload.status,
            submitted_at=payload.submitted_at,
            response_at=payload.response_at,
            word_count=word_count,
            materials=_clean_materials(payload.materials),
            notes=payload.notes.strip(),
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            with LockManager(context.root).transaction([self._path(context)]):
                document = self._read(context)
                document.items = [record, *document.items]
                document.updated_at = now
                self._write(context, document)
        return self._read(context)

    def update(
        self, context: ProjectContext, submission_id: str, payload: SubmissionUpdateRequest
    ) -> SubmissionDocument:
        raw = payload.model_dump(exclude_unset=True)
        now = datetime.now(timezone.utc)
        with self._lock:
            with LockManager(context.root).transaction([self._path(context)]):
                document = self._read(context)
                found = next((item for item in document.items if item.id == submission_id), None)
                if found is None:
                    raise NotFoundError("投稿记录不存在或已被删除")
                updates: dict = {"updated_at": now}
                if "platform" in raw and raw["platform"] is not None:
                    platform = str(raw["platform"]).strip()
                    if not platform:
                        raise BusinessRuleError("投稿平台不能为空")
                    updates["platform"] = platform
                if "channel" in raw and raw["channel"] is not None:
                    updates["channel"] = str(raw["channel"]).strip()
                if "target" in raw and raw["target"] is not None:
                    updates["target"] = str(raw["target"]).strip()
                if "status" in raw and raw["status"] is not None:
                    updates["status"] = raw["status"]
                if "submitted_at" in raw:
                    updates["submitted_at"] = raw["submitted_at"]
                if "response_at" in raw:
                    updates["response_at"] = raw["response_at"]
                if "word_count" in raw:
                    updates["word_count"] = raw["word_count"]
                if "materials" in raw and raw["materials"] is not None:
                    updates["materials"] = _clean_materials(raw["materials"])
                if "notes" in raw and raw["notes"] is not None:
                    updates["notes"] = str(raw["notes"]).strip()
                updated = found.model_copy(update=updates)
                if (
                    updated.submitted_at and updated.response_at
                    and updated.response_at < updated.submitted_at
                ):
                    raise BusinessRuleError("回复时间不能早于投稿时间")
                document.items = [
                    updated if item.id == submission_id else item for item in document.items
                ]
                document.updated_at = now
                self._write(context, document)
        return self._read(context)

    def delete(self, context: ProjectContext, submission_id: str) -> SubmissionDocument:
        now = datetime.now(timezone.utc)
        with self._lock:
            with LockManager(context.root).transaction([self._path(context)]):
                document = self._read(context)
                remaining = [item for item in document.items if item.id != submission_id]
                if len(remaining) == len(document.items):
                    raise NotFoundError("投稿记录不存在或已被删除")
                document.items = remaining
                document.updated_at = now
                self._write(context, document)
        return self._read(context)