"""Memo use case: thin service over the locked atomic repository."""

from __future__ import annotations

from app.models import (
    MemoCreateRequest,
    MemoDeleteRequest,
    MemoDocument,
    MemoItemUpdateRequest,
    MemoListDocument,
    MemoUpdateRequest,
    ProjectContext,
)
from app.storage.memo_repository import MemoRepository


class MemoService:
    def __init__(self) -> None:
        self._memo = MemoRepository()

    def get(self, context: ProjectContext) -> MemoDocument:
        return self._memo.read(context.root)

    def update(self, context: ProjectContext, payload: MemoUpdateRequest) -> MemoDocument:
        return self._memo.write(context.root, payload.content, payload.source_hash)

    def list_items(self, context: ProjectContext) -> MemoListDocument:
        return self._memo.list_items(context.root)

    def create(self, context: ProjectContext, payload: MemoCreateRequest) -> MemoListDocument:
        return self._memo.create(context.root, payload.title, payload.content, payload.source_hash)

    def update_item(
        self,
        context: ProjectContext,
        memo_id: str,
        payload: MemoItemUpdateRequest,
    ) -> MemoListDocument:
        return self._memo.update_item(
            context.root, memo_id, payload.title, payload.content, payload.source_hash,
        )

    def delete_item(
        self,
        context: ProjectContext,
        memo_id: str,
        payload: MemoDeleteRequest,
    ) -> MemoListDocument:
        return self._memo.delete_item(
            context.root, memo_id, payload.confirmation, payload.source_hash,
        )