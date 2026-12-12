"""Application workflows for local chapter, volume, and book summaries."""

from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid4, uuid5

from app.domain.summary import extract_summary
from app.domain.text import body_hash
from app.models import (
    BusinessRuleError,
    ChapterRecord,
    ConflictError,
    HealthIssue,
    NotFoundError,
    ProjectContext,
    SummaryCandidate,
    SummaryCandidateAdoptionRequest,
    SummaryDocument,
    SummaryGenerateRequest,
    SummaryItem,
    SummaryKind,
    SummaryManualUpdateRequest,
    SummaryView,
    SummaryWriteResult,
)
from app.storage.journal import JournalStore
from app.storage.repositories import ChapterRepository
from app.storage.summaries import SummaryRepository
from app.use_cases.execution import IdempotentExecutor, request_fingerprint


ADOPT_CONFIRMATION = "确认采纳"


class SummaryService:
    """Generate deterministic extracts without modifying chapters or manual text."""

    def __init__(self):
        self._summaries = SummaryRepository()
        self._chapters = ChapterRepository()
        self._executor = IdempotentExecutor()

    def list_summaries(self, context: ProjectContext) -> list[SummaryView]:
        """Return current staleness and non-destructive candidates for every item."""

        document = self._summaries.get(context.root)
        chapters = self._chapters.list(context.root)
        views = []
        for item in document.items.values():
            current = self._safe_sources(context, item, document, chapters)
            views.append(SummaryView(
                item=item,
                stale=item.source_hashes != current,
                current_source_hashes=current,
                candidates=self._candidates_for(document, item.summary_id),
            ))
        return sorted(views, key=lambda view: (view.item.kind, view.item.parent_id))

    def generate(
        self,
        context: ProjectContext,
        kind: SummaryKind,
        parent_id: str,
        payload: SummaryGenerateRequest,
        key: str,
    ) -> SummaryWriteResult:
        """Generate a local item or append a candidate when the current item is manual."""

        fingerprint = request_fingerprint(
            "summary-generate",
            {"kind": kind, "parentId": parent_id, "payload": payload.model_dump(mode="json")},
        )

        def apply() -> SummaryWriteResult:
            document = self._summaries.get(context.root)
            chapters = self._chapters.list(context.root)
            source_text, sources = self._input_for(context, kind, parent_id, document, chapters)
            try:
                text = extract_summary(source_text, payload.max_sentences, payload.max_chars)
            except ValueError as exc:
                raise BusinessRuleError("Cannot generate a summary from empty input") from exc
            summary_id = _summary_id(kind, parent_id)
            existing = document.items.get(summary_id)
            if existing and existing.origin == "manual":
                result = self._append_candidate(document, existing, text, sources)
            else:
                result = self._replace_local(document, kind, parent_id, summary_id, text, sources)
            self._commit(context, document)
            return result

        return self._executor.execute(context.project_id, "summary-generate", key, fingerprint, apply)

    def update_manual(
        self,
        context: ProjectContext,
        summary_id: str,
        payload: SummaryManualUpdateRequest,
        key: str,
    ) -> SummaryWriteResult:
        """Bind explicit manual text to current inputs and invalidate old candidates."""

        fingerprint = request_fingerprint(
            "summary-manual", {"summaryId": summary_id, "payload": payload.model_dump(mode="json")}
        )

        def apply() -> SummaryWriteResult:
            document = self._summaries.get(context.root)
            current = document.items.get(summary_id)
            if not current:
                raise NotFoundError("Summary not found")
            chapters = self._chapters.list(context.root)
            _, sources = self._input_for(
                context, current.kind, current.parent_id, document, chapters
            )
            item = current.model_copy(update={
                "text": payload.text.strip(), "source_hashes": sources,
                "origin": "manual", "updated_at": datetime.now(timezone.utc),
            })
            document.items[summary_id] = item
            for candidate in self._candidates_for(document, summary_id):
                document.candidates.pop(candidate.candidate_id, None)
            self._commit(context, document)
            return SummaryWriteResult(item=item, stale=False)

        return self._executor.execute(context.project_id, "summary-manual", key, fingerprint, apply)

    def adopt_candidate(
        self,
        context: ProjectContext,
        candidate_id: str,
        payload: SummaryCandidateAdoptionRequest,
        key: str,
    ) -> SummaryWriteResult:
        """Adopt a candidate only while all of its source hashes remain current."""

        fingerprint = request_fingerprint(
            "summary-adopt", {"candidateId": candidate_id, "payload": payload.model_dump(mode="json")}
        )

        def apply() -> SummaryWriteResult:
            if payload.confirmation != ADOPT_CONFIRMATION:
                raise BusinessRuleError("Adopting a summary candidate requires explicit confirmation")
            document = self._summaries.get(context.root)
            candidate = document.candidates.get(candidate_id)
            if not candidate:
                raise NotFoundError("Summary candidate not found")
            chapters = self._chapters.list(context.root)
            _, sources = self._input_for(
                context, candidate.kind, candidate.parent_id, document, chapters
            )
            if sources != candidate.source_hashes:
                raise ConflictError("Summary candidate is stale")
            item = self._adopt(document, candidate)
            self._commit(context, document)
            return SummaryWriteResult(item=item, stale=False)

        return self._executor.execute(context.project_id, "summary-adopt", key, fingerprint, apply)

    def health_issues(self, context: ProjectContext) -> list[HealthIssue]:
        """Expose corrupt summaries as errors and changed inputs as warnings."""

        try:
            document = self._summaries.get(context.root)
            chapters = self._chapters.list(context.root)
        except ConflictError:
            return [HealthIssue(
                severity="error", code="SUMMARY_INVALID", message="摘要.json 格式损坏，无法解析"
            )]
        issues = []
        for item in document.items.values():
            current = self._safe_sources(context, item, document, chapters)
            if item.source_hashes != current:
                issues.append(HealthIssue(
                    severity="warning", code="SUMMARY_STALE",
                    message=f"摘要输入已变化: {item.summary_id}", entry_id=item.summary_id,
                ))
        return issues

    def _input_for(
        self,
        context: ProjectContext,
        kind: SummaryKind,
        parent_id: str,
        document: SummaryDocument,
        chapters: list[ChapterRecord],
    ) -> tuple[str, dict[str, str]]:
        if kind == "chapter":
            record = next((item for item in chapters if item.metadata.id == parent_id), None)
            if not record:
                raise NotFoundError("Chapter not found")
            return record.body, {record.metadata.id: body_hash(record.body)}
        if kind == "volume":
            return self._volume_input(parent_id, document, chapters)
        if parent_id != str(context.project_id):
            raise NotFoundError("Book summary parent does not match the project")
        return self._book_input(document, chapters)

    def _book_input(
        self, document: SummaryDocument, chapters: list[ChapterRecord]
    ) -> tuple[str, dict[str, str]]:
        volumes = list(dict.fromkeys(record.metadata.volume for record in chapters))
        if not volumes:
            raise BusinessRuleError("Cannot generate a book summary without chapters")
        texts: list[str] = []
        sources: dict[str, str] = {}
        for volume in volumes:
            _, expected = self._volume_input(volume, document, chapters)
            summary_id = _summary_id("volume", volume)
            item = document.items.get(summary_id)
            if not item:
                raise BusinessRuleError("Generate every volume summary before the book summary")
            if item.source_hashes != expected:
                raise BusinessRuleError("Refresh stale volume summaries before the book summary")
            texts.append(item.text)
            sources[item.summary_id] = body_hash(item.text)
        return "\n".join(texts), sources

    def _volume_input(
        self,
        volume: str,
        document: SummaryDocument,
        chapters: list[ChapterRecord],
    ) -> tuple[str, dict[str, str]]:
        records = [record for record in chapters if record.metadata.volume == volume]
        if not records:
            raise NotFoundError("Volume not found")
        texts: list[str] = []
        sources: dict[str, str] = {}
        for record in records:
            item = self._fresh_chapter_summary(record, document)
            texts.append(f"{record.metadata.title}\n{item.text}")
            sources[item.summary_id] = body_hash(item.text)
        return "\n".join(texts), sources

    def _fresh_chapter_summary(
        self, record: ChapterRecord, document: SummaryDocument
    ) -> SummaryItem:
        summary_id = _summary_id("chapter", record.metadata.id)
        item = document.items.get(summary_id)
        expected = {record.metadata.id: body_hash(record.body)}
        if not item:
            raise BusinessRuleError("Generate every chapter summary before its aggregate")
        if item.source_hashes != expected:
            raise BusinessRuleError("Refresh stale chapter summaries before their aggregate")
        return item

    def _replace_local(self, document, kind, parent_id, summary_id, text, sources):
        item = SummaryItem(
            summary_id=summary_id, kind=kind, parent_id=parent_id, text=text,
            source_hashes=sources, origin="local", updated_at=datetime.now(timezone.utc),
        )
        document.items[summary_id] = item
        return SummaryWriteResult(item=item, stale=False)

    def _append_candidate(self, document, existing, text, sources):
        candidate = SummaryCandidate(
            candidate_id=f"candidate-{uuid4().hex}", target_summary_id=existing.summary_id,
            kind=existing.kind, parent_id=existing.parent_id, text=text,
            source_hashes=sources, created_at=datetime.now(timezone.utc),
        )
        document.candidates[candidate.candidate_id] = candidate
        current_sources = dict(sources)
        return SummaryWriteResult(
            item=existing, stale=existing.source_hashes != current_sources, candidate=candidate
        )

    def _adopt(self, document, candidate):
        current = document.items.get(candidate.target_summary_id)
        if not current:
            raise NotFoundError("Summary target not found")
        item = current.model_copy(update={
            "text": candidate.text, "source_hashes": candidate.source_hashes,
            "origin": "manual", "updated_at": datetime.now(timezone.utc),
        })
        document.items[item.summary_id] = item
        document.candidates.pop(candidate.candidate_id, None)
        return item

    def _safe_sources(self, context, item, document, chapters) -> dict[str, str]:
        try:
            _, sources = self._input_for(context, item.kind, item.parent_id, document, chapters)
            return sources
        except (BusinessRuleError, ConflictError, NotFoundError):
            return {}

    def _candidates_for(self, document, summary_id):
        return [item for item in document.candidates.values() if item.target_summary_id == summary_id]

    def _commit(self, context: ProjectContext, document: SummaryDocument) -> None:
        operation = self._summaries.operation_for(context.root, document)
        JournalStore(context.root, f"summary-{context.page_session_id}").execute([operation])


def _summary_id(kind: SummaryKind, parent_id: str) -> str:
    return f"summary-{uuid5(NAMESPACE_URL, f'{kind}:{parent_id}').hex}"
