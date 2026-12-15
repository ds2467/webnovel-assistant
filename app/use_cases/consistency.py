"""Application orchestration for ephemeral rules-only consistency reports."""

from datetime import datetime, timezone

from app.domain.consistency import build_readiness, check_rules
from app.domain.text import body_hash
from app.models import (
    ConflictError,
    ConsistencyReport,
    HealthIssue,
    NotFoundError,
    ProjectContext,
)
from app.storage.bible_repository import BibleRepository
from app.storage.foreshadows import ForeshadowRepository
from app.storage.outline_repository import ChapterCardRepository
from app.storage.repositories import ChapterRepository
from app.storage.summaries import SummaryRepository


class ConsistencyService:
    """Read authorized DTOs and evaluate rules without persisting review artifacts."""

    def __init__(self):
        self._chapters = ChapterRepository()
        self._bible = BibleRepository()
        self._cards = ChapterCardRepository()
        self._foreshadows = ForeshadowRepository()
        self._summaries = SummaryRepository()

    def check(self, context: ProjectContext, chapter_id: str | None = None) -> ConsistencyReport:
        """Bind a fresh report to the selected saved chapter content hashes.

        When any of the four inputs is absent, return only the readiness gate with
        an empty issue list so the page can say "依据不足" instead of noisy findings.
        """

        chapters = self._chapters.list(context.root)
        if chapter_id and not any(record.metadata.id == chapter_id for record in chapters):
            raise NotFoundError("Chapter not found")
        settings = self._bible.get(context.root).entries
        cards = self._cards.list(context.root)
        foreshadows = self._foreshadows.list(context.root)
        summaries = self._summaries.get(context.root)
        readiness = build_readiness(settings, cards, foreshadows, summaries)
        issues = (
            check_rules(
                chapters=chapters,
                settings=settings,
                cards=cards,
                foreshadows=foreshadows,
                summaries=summaries,
                focus_chapter_id=chapter_id,
            )
            if readiness.ready
            else []
        )
        selected = [record for record in chapters if not chapter_id or record.metadata.id == chapter_id]
        return ConsistencyReport(
            chapter_id=chapter_id,
            source_hashes={record.metadata.id: body_hash(record.body) for record in selected},
            generated_at=datetime.now(timezone.utc),
            checked_chapter_count=len(selected),
            readiness=readiness,
            issues=issues,
        )

    def health_issues(self, context: ProjectContext) -> list[HealthIssue]:
        """Expose deterministic findings through the existing project health contract."""

        try:
            report = self.check(context)
        except ConflictError:
            return [HealthIssue(
                severity="error", code="CONSISTENCY_CHECK_FAILED",
                message="一致性输入损坏，无法完成规则检查",
            )]
        if not report.readiness.ready:
            return []
        return [
            HealthIssue(
                severity=issue.severity,
                code=issue.code,
                message=issue.message,
                entry_id=issue.entity_id or issue.chapter_id,
            )
            for issue in report.issues
        ]
