"""World emergence use case: linked characters, rolling ledger and staged previews.

Generation never touches the manuscript or the ledger. Explicit adoption writes
an AI candidate and commits the ledger delta in the same journal transaction;
dismissing or rolling back that candidate restores the saved ledger snapshot.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.domain.candidates import clean_candidate_text
from app.domain.emergence import (
    EMERGENCE_ADOPT_CONFIRMATION,
    apply_ledger_delta,
    build_action_messages,
    build_collision_messages,
    build_write_messages,
    parse_action,
    parse_collision,
    parse_write,
)
from app.llm_gateway import LLMCallContext, LLMRequest, LLMResponse, LLMUnavailableError, ModelGateway
from app.models import (
    BusinessRuleError,
    CandidateCreateRequest,  # noqa: F401  # kept for API parity/readability
    ConflictError,
    EmergenceAction,
    EmergenceAdoptionRecord,
    EmergenceAdoptRequest,
    EmergenceAdoptResult,
    EmergenceCharacterState,
    EmergenceDiscardRequest,
    EmergenceGenerateRequest,
    EmergenceLibraryCharacter,
    EmergencePreview,
    EmergenceRun,
    EmergenceState,
    EmergenceStateUpdateRequest,
    EmergenceSyncRequest,
    EmergenceView,
    ProjectContext,
    SettingEntry,
    SettingEntryType,
    TextCandidate,
)
from app.storage.bible_repository import BibleRepository
from app.storage.candidates import CandidateRepository
from app.storage.emergence import EmergenceRepository
from app.storage.file_operations import UNSET_EXPECTED_HASH
from app.storage.journal import JournalStore
from app.storage.repositories import EMERGENCE_PATH, ChapterRepository
from app.use_cases.execution import IdempotentExecutor, request_fingerprint


class EmergenceService:
    def __init__(self, gateway: ModelGateway):
        self._gateway = gateway
        self._repo = EmergenceRepository()
        self._bible = BibleRepository()
        self._chapters = ChapterRepository()
        self._candidates = CandidateRepository()
        self._executor = IdempotentExecutor()

    # ---- reads and edits --------------------------------------------------- #
    def get(self, context: ProjectContext) -> EmergenceView:
        return self._view(context, self._repo.get(context.root))

    def sync_characters(
        self, context: ProjectContext, payload: EmergenceSyncRequest
    ) -> EmergenceView:
        document, base_hash = self._repo.get_with_hash(context.root)
        if document.revision != payload.expected_revision:
            raise ConflictError("涌现状态已在别处更新，请刷新后再同步角色库")
        entries = [
            entry for entry in self._bible.get(context.root).entries
            if entry.type == SettingEntryType.CHARACTER
        ]
        existing = {item.entry_id: item for item in document.characters if item.entry_id}
        merged: list[EmergenceCharacterState] = []
        seen: set[str] = set()
        for entry in entries:
            seen.add(entry.id)
            current = existing.get(entry.id)
            if current is not None:
                updated = current.model_copy(update={
                    "name": entry.name,
                    "role": _entry_role(entry) or current.role,
                })
            else:
                updated = EmergenceCharacterState(
                    entry_id=entry.id,
                    name=entry.name,
                    role=_entry_role(entry),
                )
            merged.append(updated)
        # Keep states whose library entry was deleted so secrets are never silently lost.
        for current in document.characters:
            if not current.entry_id or current.entry_id not in seen:
                merged.append(current.model_copy(deep=True))
        changed = _characters_signature(merged) != _characters_signature(document.characters)
        if changed:
            document = document.model_copy(deep=True)
            document.characters = merged
            document.pending_preview = None
            document.active_run = None
            document.revision += 1
            self._commit(context, document, expected_before_hash=base_hash)
        return self._view(context, document)

    def update_state(
        self, context: ProjectContext, payload: EmergenceStateUpdateRequest
    ) -> EmergenceView:
        document, base_hash = self._repo.get_with_hash(context.root)
        if document.revision != payload.expected_revision:
            raise ConflictError("涌现状态已在别处更新，请刷新后再保存")
        characters = _normalize_characters(payload.characters)
        ledger = _normalize_ledger(payload.ledger)
        if (
            _characters_signature(characters) == _characters_signature(document.characters)
            and _ledger_signature(ledger) == _ledger_signature(document.ledger)
        ):
            return self._view(context, document)
        updated = document.model_copy(deep=True)
        updated.characters = characters
        updated.ledger = ledger
        updated.pending_preview = None
        updated.active_run = None
        updated.revision += 1
        self._commit(context, updated, expected_before_hash=base_hash)
        return self._view(context, updated)

    # ---- staged generation preview ---------------------------------------- #
    def generate_preview(
        self, context: ProjectContext, payload: EmergenceGenerateRequest, key: str
    ) -> EmergenceView:
        if not payload.consent_send_context:
            raise BusinessRuleError("需确认发送本次角色状态、账本与章节信息给 AI")
        if not key:
            raise BusinessRuleError("缺少 Idempotency-Key")
        fingerprint = request_fingerprint(
            "emergence-preview", payload.model_dump(mode="json")
        )
        return self._executor.execute(
            context.project_id, "emergence-preview", key, fingerprint,
            lambda: self._run_preview(context, payload, fingerprint),
        )

    def _run_preview(
        self, context: ProjectContext, payload: EmergenceGenerateRequest, fingerprint: str
    ) -> EmergenceView:
        document, state_hash = self._repo.get_with_hash(context.root)
        if document.revision != payload.expected_revision:
            raise ConflictError("涌现状态已变化，请刷新后再生成")
        if not document.characters:
            raise BusinessRuleError("还没有涌现角色，请先从角色库同步或添加角色")
        chapter = self._chapters.get(context.root, payload.chapter_id)
        chapter_no = max(1, int(chapter.metadata.order or 1))

        reuse = (
            document.active_run is not None
            and document.active_run.fingerprint == fingerprint
            and document.active_run.base_revision == document.revision
            and document.active_run.chapter_id == payload.chapter_id
        )
        if reuse:
            run = document.active_run.model_copy(deep=True)
        else:
            run = EmergenceRun(
                fingerprint=fingerprint,
                chapter_id=payload.chapter_id,
                chapter_number=chapter_no,
                hint=payload.hint,
                base_revision=document.revision,
            )
            document.pending_preview = None
        document.active_run = run

        actions, state_hash = self._run_actions(
            context, document, run, chapter_no, chapter.metadata.title, payload, state_hash
        )
        state_hash = self._ensure_collision(
            context, document, run, chapter_no, chapter.metadata.title, actions, state_hash
        )
        state_hash = self._ensure_draft(
            context, document, run, chapter_no, chapter.metadata.title, actions, state_hash
        )
        document.pending_preview = self._make_preview(
            document, run, chapter_no, chapter.metadata.title, actions
        )
        document.active_run = None
        self._commit(context, document, expected_before_hash=state_hash)
        return self._view(context, document)

    def _run_actions(
        self,
        context: ProjectContext,
        document: EmergenceState,
        run: EmergenceRun,
        chapter_no: int,
        chapter_title: str,
        payload: EmergenceGenerateRequest,
        state_hash: str,
    ) -> tuple[list[EmergenceAction], str]:
        """Generate or reuse each character action, committing every completed step."""

        existing_actions = {item.character_id: item for item in run.actions}
        actions: list[EmergenceAction] = []
        for character in document.characters:
            character_key = character.entry_id or character.name
            existing_action = existing_actions.get(character_key)
            if existing_action is not None:
                actions.append(existing_action)
                continue
            messages = build_action_messages(
                character, chapter_no, chapter_title, document.ledger, payload.hint
            )
            response = self._invoke(
                context, document, run, payload.chapter_id, messages,
                temperature=0.35, max_tokens=700, expected_before_hash=state_hash,
            )
            try:
                action = parse_action(response.text, character)
            except (ValueError, TypeError) as exc:
                state_hash = self._commit(context, document, expected_before_hash=state_hash)
                raise LLMUnavailableError(
                    "E_LLM_FORMAT", "模型返回的角色行动格式无效，请重试"
                ) from exc
            actions.append(action.model_copy(update={"character_id": character_key}))
            run.actions = list(actions)
            document.active_run = run
            state_hash = self._commit(context, document, expected_before_hash=state_hash)
        run.actions = actions
        run.stage = "write" if run.collision is not None else "collision"
        document.active_run = run
        return actions, state_hash

    def _ensure_collision(
        self,
        context: ProjectContext,
        document: EmergenceState,
        run: EmergenceRun,
        chapter_no: int,
        chapter_title: str,
        actions: list[EmergenceAction],
        state_hash: str,
    ) -> str:
        """Arbitrate public character actions when no cached collision exists."""

        if run.collision is not None:
            return state_hash
        messages = build_collision_messages(chapter_no, chapter_title, actions, document.ledger)
        response = self._invoke(
            context, document, run, run.chapter_id, messages,
            temperature=0.25, max_tokens=1500, expected_before_hash=state_hash,
        )
        try:
            collision = parse_collision(response.text, chapter_no)
        except (ValueError, TypeError) as exc:
            state_hash = self._commit(context, document, expected_before_hash=state_hash)
            raise LLMUnavailableError(
                "E_LLM_FORMAT", "模型返回的碰撞裁决格式无效，请重试"
            ) from exc
        run.collision = collision
        run.stage = "write"
        document.active_run = run
        return self._commit(context, document, expected_before_hash=state_hash)

    def _ensure_draft(
        self,
        context: ProjectContext,
        document: EmergenceState,
        run: EmergenceRun,
        chapter_no: int,
        chapter_title: str,
        actions: list[EmergenceAction],
        state_hash: str,
    ) -> str:
        """Generate prose from collision facts when no cached draft exists."""

        if run.draft_prose:
            return state_hash
        messages = build_write_messages(
            chapter_no, chapter_title, document.characters, actions, run.collision, document.ledger,
        )
        response = self._invoke(
            context, document, run, run.chapter_id, messages,
            temperature=0.8, max_tokens=4096, expected_before_hash=state_hash,
        )
        try:
            title, prose = parse_write(response.text)
        except (ValueError, TypeError) as exc:
            state_hash = self._commit(context, document, expected_before_hash=state_hash)
            raise LLMUnavailableError(
                "E_LLM_FORMAT", "模型返回的章节正文格式无效，请重试"
            ) from exc
        run.draft_title = title or f"第{chapter_no}章"
        run.draft_prose = prose
        run.stage = "write"
        document.active_run = run
        return self._commit(context, document, expected_before_hash=state_hash)

    @staticmethod
    def _make_preview(
        document: EmergenceState,
        run: EmergenceRun,
        chapter_no: int,
        chapter_title: str,
        actions: list[EmergenceAction],
    ) -> EmergencePreview:
        """Normalize the ledger delta and build the final staged preview."""

        ledger_after, normalized = apply_ledger_delta(
            document.ledger, run.collision.ledger_delta, chapter_no
        )
        collision = run.collision.model_copy(update={"ledger_delta": normalized})
        return EmergencePreview(
            preview_id=f"emp-{uuid4().hex}",
            chapter_id=run.chapter_id,
            chapter_number=chapter_no,
            chapter_title=chapter_title,
            hint=run.hint,
            base_revision=document.revision,
            actions=actions,
            collision=collision,
            title=run.draft_title,
            prose=run.draft_prose,
            ledger_delta=normalized,
            ledger_after=ledger_after,
            truncated=run.truncated,
            model=run.model,
            total_tokens=run.total_tokens,
            estimated_cost_cny=round(run.estimated_cost_cny, 6),
            created_at=datetime.now(timezone.utc),
        )

    def discard_preview(
        self, context: ProjectContext, payload: EmergenceDiscardRequest
    ) -> EmergenceView:
        document, base_hash = self._repo.get_with_hash(context.root)
        if document.pending_preview is None or document.pending_preview.preview_id != payload.preview_id:
            raise ConflictError("预览已失效或已被新的生成替换")
        updated = document.model_copy(deep=True)
        updated.pending_preview = None
        updated.active_run = None
        updated.updated_at = datetime.now(timezone.utc)
        self._commit(context, updated, expected_before_hash=base_hash)
        return self._view(context, updated)

    # ---- explicit adoption: candidate + ledger in one journal transaction -- #
    def adopt(
        self, context: ProjectContext, payload: EmergenceAdoptRequest, key: str
    ) -> EmergenceAdoptResult:
        if payload.confirmation != EMERGENCE_ADOPT_CONFIRMATION:
            raise BusinessRuleError("采纳本章需要显式确认")
        if not key:
            raise BusinessRuleError("缺少 Idempotency-Key")
        fingerprint = request_fingerprint(
            "emergence-adopt", payload.model_dump(mode="json")
        )
        return self._executor.execute(
            context.project_id, "emergence-adopt", key, fingerprint,
            lambda: self._adopt(context, payload),
        )

    def _adopt(self, context: ProjectContext, payload: EmergenceAdoptRequest) -> EmergenceAdoptResult:
        document, state_hash = self._repo.get_with_hash(context.root)
        preview = document.pending_preview
        if preview is None or preview.preview_id != payload.preview_id:
            raise BusinessRuleError("没有可采纳的涌现预览，请先生成")
        if document.revision != payload.expected_revision or preview.base_revision != document.revision:
            raise ConflictError("涌现状态已变化，请重新生成预览后再采纳")
        record = self._chapters.get(context.root, preview.chapter_id)
        text = clean_candidate_text(preview.prose)
        if not text:
            raise BusinessRuleError("涌现正文为空，无法采纳")
        now = datetime.now(timezone.utc)
        candidate = TextCandidate(
            candidate_id=f"cand-{uuid4().hex}",
            chapter_id=preview.chapter_id,
            title=(preview.title or f"世界涌现 · {record.metadata.title}")[:200],
            source="ai",
            text=text,
            base_file_hash=record.file_hash,
            created_at=now,
            updated_at=now,
            truncated=preview.truncated,
        )
        candidate_document, candidates_hash = self._candidates.get_with_hash(context.root)
        candidate_document.candidates[candidate.candidate_id] = candidate

        new_ledger, applied = apply_ledger_delta(
            document.ledger, preview.ledger_delta, preview.chapter_number
        )
        adoption = EmergenceAdoptionRecord(
            adoption_id=f"ema-{uuid4().hex}",
            candidate_id=candidate.candidate_id,
            chapter_id=preview.chapter_id,
            chapter_number=preview.chapter_number,
            title=candidate.title,
            adopted_at=now,
            before_ledger=[item.model_copy(deep=True) for item in document.ledger],
            after_ledger=[item.model_copy(deep=True) for item in new_ledger],
            applied_deltas=applied,
        )
        updated = document.model_copy(deep=True)
        updated.ledger = new_ledger
        updated.adoptions.append(adoption)
        updated.pending_preview = None
        updated.active_run = None
        updated.revision += 1
        updated.updated_at = now
        JournalStore(context.root, f"candidate-{preview.chapter_id}").execute([
            self._candidates.operation_for(
                context.root, candidate_document, expected_before_hash=candidates_hash
            ),
            self._repo.operation_for(
                context.root, updated, expected_before_hash=state_hash
            ),
        ])
        return EmergenceAdoptResult(
            candidate=candidate,
            adoption=adoption,
            ledger=new_ledger,
            revision=updated.revision,
        )

    # ---- internals --------------------------------------------------------- #
    def _invoke(
        self,
        context: ProjectContext,
        document: EmergenceState,
        run: EmergenceRun,
        chapter_id: str,
        messages: list[dict],
        *,
        temperature: float,
        max_tokens: int,
        expected_before_hash: str | None | object = UNSET_EXPECTED_HASH,
    ) -> LLMResponse:
        response = self._gateway.generate(LLMRequest(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            call=LLMCallContext(
                root=context.root,
                project_id=str(context.project_id),
                operation="emergence",
                chapter_id=chapter_id,
            ),
        ))
        run.total_tokens += response.total_tokens
        run.estimated_cost_cny = round(run.estimated_cost_cny + response.estimated_cost_cny, 6)
        if response.model:
            run.model = response.model
        document.active_run = run
        if response.truncated:
            self._commit(context, document, expected_before_hash=expected_before_hash)
            raise LLMUnavailableError(
                "E_LLM_TRUNCATED", "模型输出达到长度上限，本次世界涌现已中止，请重试"
            )
        return response

    def _commit(
        self,
        context: ProjectContext,
        document: EmergenceState,
        expected_before_hash: str | None | object = UNSET_EXPECTED_HASH,
    ) -> str:
        """Persist the state document against its read-time baseline.

        Returns the new file hash so multi-step flows can chain commits while
        still rejecting an unrelated concurrent write with a conflict.
        """

        document.updated_at = datetime.now(timezone.utc)
        transaction = JournalStore(context.root, "emergence-state").execute([
            self._repo.operation_for(
                context.root, document, expected_before_hash=expected_before_hash
            )
        ])
        return transaction.after_hashes.get(EMERGENCE_PATH) or ""

    def _view(self, context: ProjectContext, document: EmergenceState) -> EmergenceView:
        return EmergenceView(
            revision=document.revision,
            characters=document.characters,
            ledger=document.ledger,
            pending_preview=document.pending_preview,
            adoptions=document.adoptions,
            library_characters=self._library_characters(context.root, document),
            updated_at=document.updated_at,
        )

    def _library_characters(
        self, root, document: EmergenceState
    ) -> list[EmergenceLibraryCharacter]:
        imported = {item.entry_id for item in document.characters if item.entry_id}
        result: list[EmergenceLibraryCharacter] = []
        for entry in self._bible.get(root).entries:
            if entry.type != SettingEntryType.CHARACTER:
                continue
            result.append(EmergenceLibraryCharacter(
                entry_id=entry.id,
                name=entry.name,
                role=_entry_role(entry),
                aliases=list(entry.aliases),
                imported=entry.id in imported,
            ))
        return result


def _entry_role(entry: SettingEntry) -> str:
    for key in ("role", "身份", "定位", "职位", "身份定位"):
        value = entry.fields.get(key)
        if value:
            return str(value).strip()[:200]
    return ""


def _normalize_characters(rows: list[EmergenceCharacterState]) -> list[EmergenceCharacterState]:
    result: list[EmergenceCharacterState] = []
    seen: set[str] = set()
    for row in rows:
        name = row.name.strip()
        if not name:
            raise BusinessRuleError("角色名称不能为空")
        entry_id = row.entry_id.strip()
        if not entry_id or entry_id in seen:
            entry_id = f"emg-{uuid4().hex[:16]}"
        seen.add(entry_id)
        result.append(row.model_copy(update={
            "entry_id": entry_id,
            "name": name[:100],
            "role": row.role.strip()[:200],
            "want": row.want.strip()[:2000],
            "plan": row.plan.strip()[:2000],
            "secret": row.secret.strip()[:2000],
        }))
    return result


def _normalize_ledger(rows) -> list:
    result = []
    seen: set[str] = set()
    for row in rows:
        entry_id = row.entry_id.strip()
        if not entry_id or entry_id in seen:
            entry_id = f"led-{uuid4().hex}"
        seen.add(entry_id)
        result.append(row.model_copy(update={
            "entry_id": entry_id,
            "subject": row.subject.strip()[:100],
            "counterparty": row.counterparty.strip()[:100],
            "description": row.description.strip()[:500],
            "amount": row.amount.strip()[:100],
        }))
    return result


def _characters_signature(rows: list[EmergenceCharacterState]) -> list[tuple]:
    return [
        (row.entry_id, row.name, row.role, row.want, row.plan, row.secret)
        for row in rows
    ]


def _ledger_signature(rows) -> list[tuple]:
    return [
        (row.entry_id, row.subject, row.counterparty, row.kind,
         row.description, row.amount, row.chapter, row.status)
        for row in rows
    ]