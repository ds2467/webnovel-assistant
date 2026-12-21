"""Memo use case: thin service over the locked atomic repository."""

from __future__ import annotations

from app.models import MemoDocument, MemoUpdateRequest, ProjectContext
from app.storage.memo_repository import MemoRepository


class MemoService:
    def __init__(self) -> None:
        self._memo = MemoRepository()

    def get(self, context: ProjectContext) -> MemoDocument:
        return self._memo.read(context.root)

    def update(self, context: ProjectContext, payload: MemoUpdateRequest) -> MemoDocument:
        return self._memo.write(context.root, payload.content, payload.source_hash)