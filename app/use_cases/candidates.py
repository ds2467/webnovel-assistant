"""Application workflows for chapter candidates: propose, adopt, dismiss, roll back.

A candidate is a proposed chapter text that lives outside the manuscript. It is
written to the chapter only after an explicit adoption, which first captures a
snapshot so the author can undo the whole adoption in one step.
"""

from datetime import datetime, timezone
from uuid import uuid4

from app.domain.candidates import (
    ADOPT_CONFIRMATION,
    ROLLBACK_CONFIRMATION,
    build_adoption_body,
    candidate_origin,
    clean_candidate_text,
)
from app.domain.text import (
    body_hash,
    count_words,
    normalize_text,
    normalized_file_hash,
    serialize_markdown,
)
from app.models import (
    BusinessRuleError,
    CandidateAdoptRequest,
    CandidateAdoptResult,
    CandidateAdoption,
    CandidateCreateRequest,
    CandidateRollbackRequest,
    CandidateRollbackResult,
    CandidateView,
    ChapterProvenance,
    ConflictError,
    NotFoundError,
    ProjectContext,
    TextCandidate,
)
from app.storage.candidates import CandidateRepository
from app.storage.emergence import EmergenceRepository, revert_adoption_with_hash
from app.storage.journal import JournalStore
from app.storage.recovery import RecoveryStore
from app.storage.repositories import ChapterRepository, ProvenanceRepository
from app.storage.snapshots import SnapshotStore
from app.use_cases.chapters import ChapterService
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.versions import VersionService


class CandidateService:
    """Keep suggestions off the manuscript until an explicit, reversible adoption."""

    def __init__(self, chapter_service: ChapterService, version_service: VersionService):
        self._chapter_service = chapter_service
        self._versions = version_service
        self._chapters = ChapterRepository()
        self._provenance = ProvenanceRepository()
        self._candidates = CandidateRepository()
        self._emergence = EmergenceRepository()
        self._snapshots = SnapshotStore()
        self._executor = IdempotentExecutor()

    def list(self, context: ProjectContext, chapter_id: str) -> list[CandidateView]:
        """List one chapter's candidates newest first, flagging stale ones."""

        record = self._chapters.get(context.root, chapter_id)
        document = self._candidates.get(context.root)
        views = [
            CandidateView(candidate=item, stale=_is_stale(item, record.file_hash))
            for item in document.candidates.values()
            if item.chapter_id == chapter_id
        ]
        return sorted(views, key=lambda view: view.candidate.created_at, reverse=True)

    def create(
        self,
        context: ProjectContext,
        chapter_id: str,
        payload: CandidateCreateRequest,
        key: str,
        truncated: bool = False,
    ) -> CandidateView:
        """Store a candidate bound to the chapter's current saved version.

        ``truncated`` records that the source model hit its output-token limit,
        so the UI can keep the author from replacing a chapter with cut-off text.
        """

        fingerprint = request_fingerprint(
            "candidate-create",
            {
                "chapterId": chapter_id,
                "payload": payload.model_dump(mode="json"),
                "truncated": truncated,
            },
        )

        def apply() -> CandidateView:
            record = self._chapters.get(context.root, chapter_id)
            text = clean_candidate_text(payload.text)
            if not text:
                raise BusinessRuleError("候选正文不能为空")
            now = datetime.now(timezone.utc)
            candidate = TextCandidate(
                candidate_id=f"cand-{uuid4().hex}",
                chapter_id=chapter_id,
                title=payload.title.strip(),
                source=payload.source,
                text=text,
                base_file_hash=record.file_hash,
                created_at=now,
                updated_at=now,
                truncated=truncated,
            )
            document, candidates_hash = self._candidates.get_with_hash(context.root)
            document.candidates[candidate.candidate_id] = candidate
            self._commit(
                context,
                document,
                f"candidate-{chapter_id}",
                expected_before_hash=candidates_hash,
            )
            return CandidateView(candidate=candidate, stale=False)

        return self._executor.execute(
            context.project_id, "candidate-create", key, fingerprint, apply
        )

    def adopt(
        self,
        context: ProjectContext,
        chapter_id: str,
        candidate_id: str,
        payload: CandidateAdoptRequest,
        expected_file_hash: str,
        key: str,
    ) -> CandidateAdoptResult:
        """Write a pending candidate into the chapter after a snapshot is secured.

        The chapter, its provenance and the candidate manifest change in one
        journal transaction, so a crash leaves either the old body with a
        pending candidate or the new body with an adopted one.
        """

        fingerprint = request_fingerprint(
            "candidate-adopt",
            {
                "chapterId": chapter_id,
                "candidateId": candidate_id,
                "payload": payload.model_dump(mode="json"),
                "expectedFileHash": expected_file_hash,
            },
        )

        def apply() -> CandidateAdoptResult:
            if payload.confirmation != ADOPT_CONFIRMATION:
                raise BusinessRuleError("采纳候选需要显式确认")
            document, candidates_hash = self._candidates.get_with_hash(context.root)
            candidate = self._require(document, chapter_id, candidate_id)
            if candidate.status != "pending":
                raise BusinessRuleError("只有待定的候选可以采纳")
            record = self._chapters.get(context.root, chapter_id)
            if record.file_hash != expected_file_hash:
                raise ConflictError("Chapter has changed on disk")
            if candidate.base_file_hash != record.file_hash:
                raise ConflictError("候选基于旧版正文，已过期；请忽略它或重新生成")
            if self._chapter_service.recovery_candidate(context, chapter_id):
                raise ConflictError("Chapter has an unresolved recovery candidate")
            provenance = self._provenance.get(context.root, chapter_id)
            body, spans = build_adoption_body(
                record.body,
                provenance.spans,
                candidate.text,
                candidate_origin(candidate.source),
                candidate.candidate_id,
                payload.mode,
            )
            now = datetime.now(timezone.utc)
            last_seq = record.metadata.last_applied_seq
            metadata = record.metadata.model_copy(
                update={
                    "word_count": count_words(body),
                    "content_hash": body_hash(body),
                    "last_applied_seq": last_seq,
                    "updated_at": now,
                }
            )
            updated_record = record.model_copy(update={"metadata": metadata, "body": body})
            new_provenance = ChapterProvenance(
                chapter_id=chapter_id,
                spans=spans,
                last_applied_seq=last_seq,
                updated_at=now,
            )
            after_hash = normalized_file_hash(
                serialize_markdown(metadata.model_dump(mode="json", by_alias=True), body)
            )
            snapshot = self._snapshots.create(
                context.root, record, provenance, _snapshot_reason(candidate),
            )
            adoption = CandidateAdoption(
                mode=payload.mode,
                adopted_at=now,
                snapshot_id=snapshot.snapshot_id,
                before_file_hash=record.file_hash,
                after_file_hash=after_hash,
                before_body_hash=body_hash(record.body),
                after_body_hash=body_hash(body),
            )
            adopted = candidate.model_copy(
                update={
                    "status": "adopted",
                    "adoption": adoption,
                    "updated_at": now,
                    "rolled_back_at": None,
                }
            )
            document.candidates[candidate_id] = adopted
            transaction = JournalStore(context.root, f"candidate-{chapter_id}").execute(
                [
                    self._chapters.operation_for(
                        context.root, updated_record, expected_before_hash=record.file_hash
                    ),
                    self._provenance.operation_for(context.root, new_provenance),
                    self._candidates.operation_for(
                        context.root, document, expected_before_hash=candidates_hash
                    ),
                ]
            )
            self._chapter_service.invalidate_buffer(context, chapter_id)
            RecoveryStore(context.root).compact(chapter_id, last_seq)
            return CandidateAdoptResult(
                candidate=adopted,
                snapshot_id=snapshot.snapshot_id,
                file_hash=transaction.after_hashes[record.relative_path] or after_hash,
                content_hash=body_hash(body),
            )

        return self._executor.execute(
            context.project_id, "candidate-adopt", key, fingerprint, apply
        )

    def dismiss(
        self,
        context: ProjectContext,
        chapter_id: str,
        candidate_id: str,
        key: str,
    ) -> CandidateView:
        """Mark a pending candidate as ignored without touching the chapter."""

        fingerprint = request_fingerprint(
            "candidate-dismiss",
            {"chapterId": chapter_id, "candidateId": candidate_id},
        )

        def apply() -> CandidateView:
            document, candidates_hash = self._candidates.get_with_hash(context.root)
            candidate = self._require(document, chapter_id, candidate_id)
            if candidate.status != "pending":
                raise BusinessRuleError("只有待定的候选可以忽略")
            emergence, emergence_hash = revert_adoption_with_hash(
                context.root, candidate_id, "candidate_dismissed"
            )
            now = datetime.now(timezone.utc)
            dismissed = candidate.model_copy(
                update={"status": "dismissed", "updated_at": now}
            )
            document.candidates[candidate_id] = dismissed
            operations = [
                self._candidates.operation_for(
                    context.root, document, expected_before_hash=candidates_hash
                )
            ]
            if emergence is not None:
                operations.append(
                    self._emergence.operation_for(
                        context.root, emergence, expected_before_hash=emergence_hash
                    )
                )
            JournalStore(context.root, f"candidate-{chapter_id}").execute(operations)
            record = self._chapters.get(context.root, chapter_id)
            return CandidateView(
                candidate=dismissed, stale=_is_stale(dismissed, record.file_hash)
            )

        return self._executor.execute(
            context.project_id, "candidate-dismiss", key, fingerprint, apply
        )

    def rollback(
        self,
        context: ProjectContext,
        chapter_id: str,
        candidate_id: str,
        payload: CandidateRollbackRequest,
        expected_file_hash: str,
        key: str,
    ) -> CandidateRollbackResult:
        """Undo an adoption by restoring the snapshot taken right before it.

        Refuses when the chapter changed after adoption: restoring then would
        silently drop later edits, so the author must use the snapshot panel
        (which shows both versions) instead.
        """

        fingerprint = request_fingerprint(
            "candidate-rollback",
            {
                "chapterId": chapter_id,
                "candidateId": candidate_id,
                "payload": payload.model_dump(mode="json"),
                "expectedFileHash": expected_file_hash,
            },
        )

        def apply() -> CandidateRollbackResult:
            if payload.confirmation != ROLLBACK_CONFIRMATION:
                raise BusinessRuleError("回滚候选需要显式确认")
            document, candidates_hash = self._candidates.get_with_hash(context.root)
            candidate = self._require(document, chapter_id, candidate_id)
            if candidate.status != "adopted" or not candidate.adoption:
                raise BusinessRuleError("只有已采纳的候选可以回滚")
            record = self._chapters.get(context.root, chapter_id)
            if record.file_hash != expected_file_hash:
                raise ConflictError("Chapter has changed on disk")
            if record.file_hash != candidate.adoption.after_file_hash:
                raise ConflictError("采纳后正文又有改动，请到版本快照中回滚")
            emergence, emergence_hash = revert_adoption_with_hash(
                context.root, candidate_id, "candidate_rolled_back"
            )
            restored = self._versions.rollback(
                context,
                candidate.adoption.snapshot_id,
                expected_file_hash,
                ROLLBACK_CONFIRMATION,
                f"{key}:candidate-snapshot" if key else "",
            )
            now = datetime.now(timezone.utc)
            rolled_back = candidate.model_copy(
                update={"status": "rolled_back", "updated_at": now, "rolled_back_at": now}
            )
            document.candidates[candidate_id] = rolled_back
            operations = [
                self._candidates.operation_for(
                    context.root, document, expected_before_hash=candidates_hash
                )
            ]
            if emergence is not None:
                operations.append(
                    self._emergence.operation_for(
                        context.root, emergence, expected_before_hash=emergence_hash
                    )
                )
            JournalStore(context.root, f"candidate-{chapter_id}").execute(operations)
            return CandidateRollbackResult(
                candidate=rolled_back,
                file_hash=restored.file_hash,
                content_hash=restored.content_hash,
            )

        return self._executor.execute(
            context.project_id, "candidate-rollback", key, fingerprint, apply
        )

    def _require(self, document, chapter_id: str, candidate_id: str) -> TextCandidate:
        candidate = document.candidates.get(candidate_id)
        if not candidate or candidate.chapter_id != chapter_id:
            raise NotFoundError("Candidate not found")
        return candidate

    def _commit(
        self,
        context: ProjectContext,
        document,
        journal_name: str,
        expected_before_hash: str | None,
    ) -> None:
        JournalStore(context.root, journal_name).execute(
            [
                self._candidates.operation_for(
                    context.root, document, expected_before_hash=expected_before_hash
                )
            ]
        )


def _is_stale(candidate: TextCandidate, current_file_hash: str) -> bool:
    """Only pending candidates can go stale; adopted ones are already in effect."""

    return candidate.status == "pending" and candidate.base_file_hash != current_file_hash


def _snapshot_reason(candidate: TextCandidate) -> str:
    label = normalize_text(candidate.title).strip() or candidate.candidate_id[:9]
    return f"采纳候选前：{label}"[:200]
