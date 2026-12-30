"""B4: application orchestration for the one-click chapter checkup."""

from __future__ import annotations

from datetime import datetime, timezone

from app.contracts.checkup import CheckupReport
from app.domain.checkup import CHECKUP_NOTE, build_checkup
from app.domain.text import body_hash
from app.models import NotFoundError, ProjectContext
from app.storage.repositories import ChapterRepository
from app.storage.style_profile import StyleProfileRepository


class CheckupService:
    """Compute a deterministic, advisory checkup report from the saved chapter."""

    def __init__(self):
        self._chapters = ChapterRepository()
        self._styles = StyleProfileRepository()

    def run(self, context: ProjectContext, chapter_id: str) -> CheckupReport:
        record = next(
            (
                item for item in self._chapters.list(context.root)
                if item.metadata.id == chapter_id
            ),
            None,
        )
        if record is None:
            raise NotFoundError("章节不存在")
        document = self._styles.get(context.root)
        banned = [item.term for item in document.banned.values()]
        outcome = build_checkup(
            record.body, banned_terms=banned, targets=document.targets
        )
        return CheckupReport(
            chapter_id=record.metadata.id,
            chapter_title=record.metadata.title,
            word_count=record.metadata.word_count,
            source_hash=body_hash(record.body),
            generated_at=datetime.now(timezone.utc),
            verdict=outcome.verdict,
            counts=outcome.counts,
            items=outcome.items,
            applied_targets=outcome.applied_targets,
            note=CHECKUP_NOTE,
        )


__all__ = ["CheckupService"]
