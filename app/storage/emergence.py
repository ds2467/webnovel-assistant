"""World emergence storage and candidate-linked ledger rollback helpers."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from app.domain.text import hash_bytes
from app.models import (
    ConflictError,
    EmergenceState,
    JournalOperation,
)
from app.storage.file_operations import UNSET_EXPECTED_HASH, content_operation
from app.storage.paths import PathGuard
from app.storage.repositories import EMERGENCE_PATH


class EmergenceRepository:
    """Load and atomically persist the project's 09-涌现/涌现状态.json document."""

    def get(self, root: Path) -> EmergenceState:
        document, _ = self.get_with_hash(root)
        return document

    def get_with_hash(self, root: Path) -> tuple[EmergenceState, str | None]:
        """Read the document together with the exact file hash it came from.

        Callers thread that hash back into ``operation_for`` so the journal
        rejects a write when another actor changed the document in between.
        """

        path = PathGuard.resolve_relative(root, EMERGENCE_PATH)
        if not path.exists():
            return EmergenceState(), None
        try:
            raw = path.read_bytes()
            document = EmergenceState.model_validate_json(raw.decode("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("世界涌现状态文件无效") from exc
        return document, hash_bytes(raw)

    def operation_for(
        self,
        root: Path,
        document: EmergenceState,
        expected_before_hash: str | None | object = UNSET_EXPECTED_HASH,
    ) -> JournalOperation:
        path = PathGuard.resolve_relative(root, EMERGENCE_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(
            document.model_dump(mode="json", by_alias=True),
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        return content_operation(
            root, EMERGENCE_PATH, content, expected_before_hash=expected_before_hash
        )


def _ledger_signature(entries) -> list[tuple]:
    return [
        (
            item.entry_id,
            item.subject,
            item.counterparty,
            item.kind,
            item.description,
            item.amount,
            item.chapter,
            item.status,
        )
        for item in entries
    ]


def revert_adoption_with_hash(
    root: Path, candidate_id: str, reason: str
) -> tuple[EmergenceState | None, str | None]:
    """Like ``revert_adoption_for_candidate`` but also returns the read baseline."""

    document, base_hash = EmergenceRepository().get_with_hash(root)
    index = next(
        (
            i
            for i, item in enumerate(document.adoptions)
            if item.candidate_id == candidate_id and item.rolled_back_at is None
        ),
        None,
    )
    if index is None:
        return None, base_hash
    adoption = document.adoptions[index]
    if any(item.rolled_back_at is None for item in document.adoptions[index + 1:]):
        raise ConflictError("后续章节仍在使用这份账本，请先回滚后续章节的涌现采纳")
    if _ledger_signature(document.ledger) != _ledger_signature(adoption.after_ledger):
        raise ConflictError("账本在采纳后被手动修改，无法自动回滚，请先在「世界涌现」中调整账本")

    updated = document.model_copy(deep=True)
    updated.ledger = [item.model_copy(deep=True) for item in adoption.before_ledger]
    now = datetime.now(timezone.utc)
    updated.adoptions[index].rolled_back_at = now
    updated.adoptions[index].rollback_reason = reason
    updated.pending_preview = None
    updated.active_run = None
    updated.revision += 1
    updated.updated_at = now
    return updated, base_hash


def revert_adoption_for_candidate(
    root: Path, candidate_id: str, reason: str
) -> EmergenceState | None:
    """Restore the ledger snapshot linked to a candidate, if this candidate caused one.

    Returns the updated document without writing it, or ``None`` when the
    candidate has no active emergence adoption. CandidateService includes the
    returned operation in the same journal transaction as the candidate change.
    """

    updated, _ = revert_adoption_with_hash(root, candidate_id, reason)
    return updated