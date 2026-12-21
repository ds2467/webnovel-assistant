"""Application workflows for the S1 bible single-source setting domain."""

import json
import threading
from uuid import uuid4

from app.domain.bible import (
    bible_source_hash,
    serialize_bible,
    validate_bible,
)
from app.domain.text import hash_bytes, split_frontmatter
from app.models import (
    BibleDocumentResponse,
    BusinessRuleError,
    ConflictError,
    DerivativeInfo,
    HealthIssue,
    HealthReport,
    NotFoundError,
    ProjectContext,
    SettingEntry,
    SettingEntryCreateRequest,
    SettingEntryUpdateRequest,
)
from app.storage.bible_repository import BibleRepository
from app.storage.journal import JournalStore
from app.storage.repositories import DERIVATIVE_PATHS
from app.use_cases.bounded_cache import BoundedIdempotencyCache


DELETE_CONFIRMATION = "确认删除"


class SettingService:
    """Edit the bible and rebuild every derivative in one journal transaction."""

    def __init__(self, repository: BibleRepository | None = None):
        self._bible = repository or BibleRepository()
        self._idempotency = BoundedIdempotencyCache()
        self._lock = threading.RLock()

    def get_bible(self, context: ProjectContext) -> BibleDocumentResponse:
        document = self._load_document(context)
        return self._to_response(document)

    def get_bible_document(self, context: ProjectContext):
        """Return the parsed authoritative document for read-only inspection."""

        return self._load_document(context)

    def create_entry(
        self,
        context: ProjectContext,
        payload: SettingEntryCreateRequest,
        idempotency_key: str,
    ) -> BibleDocumentResponse:
        fingerprint = _fingerprint("create-entry", payload.model_dump(mode="json"))
        def operation():
            document = self._load_document(context)
            entry = SettingEntry(
                id=f"s-{uuid4().hex[:12]}",
                type=payload.type,
                name=payload.name,
                aliases=list(payload.aliases),
                fields=dict(payload.fields),
                refs=list(payload.refs),
                body=payload.body,
            )
            document.entries.append(entry)
            return self._commit(context, document)

        return self._execute(context, idempotency_key, fingerprint, operation)

    def append_entries(
        self,
        context: ProjectContext,
        payloads: list[SettingEntryCreateRequest],
        idempotency_key: str,
    ) -> BibleDocumentResponse:
        """Append several new entries in one bible journal transaction."""

        fingerprint = _fingerprint(
            "append-entries",
            {"payloads": [item.model_dump(mode="json") for item in payloads]},
        )

        def operation():
            document = self._load_document(context)
            if not payloads:
                return self._to_response(document)
            for payload in payloads:
                document.entries.append(SettingEntry(
                    id=f"s-{uuid4().hex[:12]}",
                    type=payload.type,
                    name=payload.name,
                    aliases=list(payload.aliases),
                    fields=dict(payload.fields),
                    refs=list(payload.refs),
                    body=payload.body,
                ))
            return self._commit(context, document)

        return self._execute(context, idempotency_key, fingerprint, operation)

    def update_entry(
        self,
        context: ProjectContext,
        entry_id: str,
        payload: SettingEntryUpdateRequest,
        idempotency_key: str,
    ) -> BibleDocumentResponse:
        fingerprint = _fingerprint(
            "update-entry", {"entryId": entry_id, "payload": payload.model_dump(mode="json")}
        )
        def operation():
            document = self._load_document(context)
            entry = self._find_entry(document, entry_id)
            updates = payload.model_dump(exclude_none=True)
            updated = entry.model_copy(update=updates)
            if updated == entry:
                return self._to_response(document)
            document.entries = [updated if item.id == entry_id else item for item in document.entries]
            return self._commit(context, document)

        return self._execute(context, idempotency_key, fingerprint, operation)

    def delete_entry(
        self,
        context: ProjectContext,
        entry_id: str,
        confirmation: str,
        idempotency_key: str,
    ) -> BibleDocumentResponse:
        fingerprint = _fingerprint(
            "delete-entry", {"entryId": entry_id, "confirmation": confirmation}
        )
        def operation():
            if confirmation != DELETE_CONFIRMATION:
                raise BusinessRuleError("Deleting a setting entry requires explicit confirmation")
            document = self._load_document(context)
            self._find_entry(document, entry_id)
            document.entries = [item for item in document.entries if item.id != entry_id]
            return self._commit(context, document)

        return self._execute(context, idempotency_key, fingerprint, operation)

    def get_derivatives(self, context: ProjectContext) -> list[DerivativeInfo]:
        document = self._load_document(context)
        current_hash = self._source_hash(document)
        result: list[DerivativeInfo] = []
        for kind, relative in DERIVATIVE_PATHS.items():
            source_hash = self._read_derivative_hash(context, relative)
            stale = bool(source_hash) and source_hash != current_hash
            result.append(
                DerivativeInfo(path=relative, kind=kind, source_hash=source_hash, stale=stale)
            )
        return result

    def regenerate_derivatives(
        self, context: ProjectContext, idempotency_key: str
    ) -> list[DerivativeInfo]:
        def operation():
            document = self._load_document(context)
            self._commit(context, document)
            return self.get_derivatives(context)

        return self._execute(
            context, idempotency_key, _fingerprint("regenerate", {}), operation
        )

    def health_check(self, context: ProjectContext) -> HealthReport:
        try:
            document = self._load_document(context)
            issues = list(validate_bible(document))
        except ConflictError:
            return HealthReport(
                issues=[
                    HealthIssue(
                        severity="error",
                        code="BIBLE_INVALID",
                        message="圣经.md 格式损坏，无法解析",
                    )
                ]
            )
        current_hash = self._source_hash(document)
        for kind, relative in DERIVATIVE_PATHS.items():
            source_hash = self._read_derivative_hash(context, relative)
            if source_hash and source_hash != current_hash:
                issues.append(
                    HealthIssue(
                        severity="warning",
                        code="DERIVATIVE_STALE",
                        message=f"派生物已过期（被外部修改）: {relative}",
                    )
                )
        return HealthReport(issues=issues)

    def _load_document(self, context: ProjectContext):
        return self._bible.get(context.root)

    def _find_entry(self, document, entry_id: str) -> SettingEntry:
        for entry in document.entries:
            if entry.id == entry_id:
                return entry
        raise NotFoundError("Setting entry not found")

    def _execute(self, context, idempotency_key: str, fingerprint: str, operation):
        cache_key = (str(context.project_id), idempotency_key)
        with self._lock:
            if idempotency_key:
                cached = self._idempotency.get(cache_key, fingerprint)
                if cached is not None:
                    return cached
            value = operation()
            if idempotency_key:
                self._idempotency.remember(cache_key, fingerprint, value)
            return value

    def _commit(self, context, document) -> BibleDocumentResponse:
        self._reject_duplicate_ids(document)
        operations = self._bible.operations_for(context.root, document)
        JournalStore(context.root, f"bible-{context.page_session_id}").execute(operations)
        return self._to_response(document)

    def _reject_duplicate_ids(self, document) -> None:
        issues = validate_bible(document)
        for issue in issues:
            if issue.severity == "error" and issue.code == "DUPLICATE_ENTRY_ID":
                raise BusinessRuleError(issue.message)

    def _to_response(self, document) -> BibleDocumentResponse:
        return BibleDocumentResponse(
            entries=list(document.entries),
            source_hash=self._source_hash(document),
        )

    def _source_hash(self, document) -> str:
        return bible_source_hash(serialize_bible(document))

    def _read_derivative_hash(self, context: ProjectContext, relative: str) -> str:
        path = context.root / relative
        if not path.is_file():
            return ""
        try:
            metadata = split_frontmatter(path.read_text("utf-8")).metadata
        except (OSError, UnicodeError, ValueError):
            return ""
        value = metadata.get("sourceHash")
        return value if isinstance(value, str) else ""


def _fingerprint(operation: str, payload: dict) -> str:
    """Bind a process-local idempotency result to its complete request."""

    serialized = json.dumps(
        {"operation": operation, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hash_bytes(serialized.encode("utf-8"))
