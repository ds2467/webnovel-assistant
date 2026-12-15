"""Application workflows for the local style profile.

A10 never calls a model and never touches the manuscript. It only maintains the
authoritative 风格档案.json document and derives deterministic parameters for
A11 to bind later. All writes are idempotent and journaled like other S1 tools.
"""

from datetime import datetime, timezone
from uuid import uuid4

from app.domain.style import (
    build_readiness,
    compute_parameters,
    find_banned_hits,
    style_source_hash,
)
from app.domain.text import body_hash, count_words
from app.models import (
    STYLE_DELETE_CONFIRMATION,
    BannedTerm,
    BannedTermCreateRequest,
    BusinessRuleError,
    FilterPreviewRequest,
    FilterPreviewResult,
    NotFoundError,
    ProjectContext,
    StyleDocument,
    StyleProfileView,
    StyleSample,
    StyleSampleCreateRequest,
    StyleTargets,
    StyleTargetsUpdateRequest,
)
from app.storage.journal import JournalStore
from app.storage.repositories import ChapterRepository
from app.storage.style_profile import StyleProfileRepository
from app.use_cases.execution import IdempotentExecutor, request_fingerprint


class StyleProfileService:
    """Keep style data local, deterministic, and separated from the manuscript."""

    def __init__(self):
        self._styles = StyleProfileRepository()
        self._chapters = ChapterRepository()
        self._executor = IdempotentExecutor()

    def view(self, context: ProjectContext) -> StyleProfileView:
        """Return the document with parameters and readiness computed on read."""

        document = self._styles.get(context.root)
        chapters = self._chapters.list(context.root)
        corpus_words = sum(item.metadata.word_count for item in chapters)
        samples = list(document.samples.values())
        params = compute_parameters(samples, style_source_hash(samples))
        readiness = build_readiness(len(samples), corpus_words)
        return StyleProfileView(
            document=document,
            parameters=params,
            readiness=readiness,
            corpus_words=corpus_words,
            corpus_chapters=len(chapters),
        )

    def filter_preview(
        self, context: ProjectContext, payload: FilterPreviewRequest
    ) -> FilterPreviewResult:
        """Scan a given text against banned terms without writing anything."""

        if not payload.text.strip():
            raise BusinessRuleError("待过滤文本不能为空")
        banned = list(self._styles.get(context.root).banned.values())
        hits = find_banned_hits(payload.text, banned)
        return FilterPreviewResult(
            text_length=len(payload.text),
            hit_count=len(hits),
            hits=hits,
        )

    def create_sample(
        self, context: ProjectContext, payload: StyleSampleCreateRequest, key: str
    ) -> StyleProfileView:
        """Store one author-curated excerpt as a style baseline."""

        fingerprint = request_fingerprint(
            "style-sample-create",
            {"payload": payload.model_dump(mode="json")},
        )

        def apply() -> StyleProfileView:
            text = payload.text.strip()
            if not text:
                raise BusinessRuleError("风格样本正文不能为空")
            document = self._styles.get(context.root)
            sample = StyleSample(
                sample_id=f"st-{uuid4().hex[:12]}",
                label=payload.label.strip(),
                text=text,
                source_chapter_id=payload.source_chapter_id,
                word_count=count_words(text),
                text_hash=body_hash(text),
                created_at=datetime.now(timezone.utc),
            )
            document.samples[sample.sample_id] = sample
            document.updated_at = datetime.now(timezone.utc)
            self._commit(context, document)
            return self.view(context)

        return self._executor.execute(
            context.project_id, "style-sample-create", key, fingerprint, apply
        )

    def delete_sample(
        self,
        context: ProjectContext,
        sample_id: str,
        confirmation: str,
        key: str,
    ) -> StyleProfileView:
        """Remove a sample after an explicit confirmation."""

        fingerprint = request_fingerprint(
            "style-sample-delete", {"sampleId": sample_id, "confirmation": confirmation}
        )

        def apply() -> StyleProfileView:
            if confirmation != STYLE_DELETE_CONFIRMATION:
                raise BusinessRuleError("删除风格样本需要显式确认")
            document = self._styles.get(context.root)
            if sample_id not in document.samples:
                raise NotFoundError("Style sample not found")
            del document.samples[sample_id]
            document.updated_at = datetime.now(timezone.utc)
            self._commit(context, document)
            return self.view(context)

        return self._executor.execute(
            context.project_id, "style-sample-delete", key, fingerprint, apply
        )

    def create_banned(
        self, context: ProjectContext, payload: BannedTermCreateRequest, key: str
    ) -> StyleProfileView:
        """Add a banned word or phrase to the local filter list."""

        fingerprint = request_fingerprint(
            "style-banned-create",
            {"payload": payload.model_dump(mode="json")},
        )

        def apply() -> StyleProfileView:
            term = payload.term.strip()
            if not term:
                raise BusinessRuleError("禁用词不能为空")
            document = self._styles.get(context.root)
            if any(item.term.strip() == term for item in document.banned.values()):
                raise BusinessRuleError("该禁用词已存在")
            banned = BannedTerm(
                term_id=f"bt-{uuid4().hex[:12]}",
                term=term,
                note=payload.note.strip(),
                created_at=datetime.now(timezone.utc),
            )
            document.banned[banned.term_id] = banned
            document.updated_at = datetime.now(timezone.utc)
            self._commit(context, document)
            return self.view(context)

        return self._executor.execute(
            context.project_id, "style-banned-create", key, fingerprint, apply
        )

    def delete_banned(
        self,
        context: ProjectContext,
        term_id: str,
        confirmation: str,
        key: str,
    ) -> StyleProfileView:
        """Remove a banned term after an explicit confirmation."""

        fingerprint = request_fingerprint(
            "style-banned-delete", {"termId": term_id, "confirmation": confirmation}
        )

        def apply() -> StyleProfileView:
            if confirmation != STYLE_DELETE_CONFIRMATION:
                raise BusinessRuleError("删除禁用词需要显式确认")
            document = self._styles.get(context.root)
            if term_id not in document.banned:
                raise NotFoundError("Banned term not found")
            del document.banned[term_id]
            document.updated_at = datetime.now(timezone.utc)
            self._commit(context, document)
            return self.view(context)

        return self._executor.execute(
            context.project_id, "style-banned-delete", key, fingerprint, apply
        )

    def update_targets(
        self, context: ProjectContext, payload: StyleTargetsUpdateRequest, key: str
    ) -> StyleProfileView:
        """Patch author-set draft goals; a null field clears that goal."""

        fingerprint = request_fingerprint(
            "style-targets-update",
            {"payload": payload.model_dump(mode="json")},
        )

        def apply() -> StyleProfileView:
            document = self._styles.get(context.root)
            current = document.targets
            updates = {}
            if "avg_sentence_chars" in payload.model_fields_set:
                updates["avg_sentence_chars"] = payload.avg_sentence_chars
            if "dialogue_ratio" in payload.model_fields_set:
                updates["dialogue_ratio"] = payload.dialogue_ratio
            document.targets = StyleTargets(**{
                **current.model_dump(), **updates,
            })
            document.updated_at = datetime.now(timezone.utc)
            self._commit(context, document)
            return self.view(context)

        return self._executor.execute(
            context.project_id, "style-targets-update", key, fingerprint, apply
        )

    def _commit(self, context: ProjectContext, document: StyleDocument) -> None:
        JournalStore(context.root, "style-profile").execute(
            [self._styles.operation_for(context.root, document)]
        )
