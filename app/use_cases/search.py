"""Application workflows for materials, name matching, and rebuildable FTS."""

from datetime import datetime, timezone
import sqlite3
import threading
from uuid import uuid4

from app.domain.search import (
    SearchDocument,
    match_name_entries,
    search_tokens,
    snippet_for,
)
from app.domain.text import body_hash, normalize_text
from app.models import (
    BusinessRuleError,
    ConflictError,
    HealthIssue,
    MaterialCreateRequest,
    MaterialDeleteResult,
    MaterialRecord,
    MaterialUpdateRequest,
    MaterialView,
    MaterialWriteResult,
    NameMatch,
    ProjectContext,
    SearchIndexStatus,
    SearchResult,
)
from app.storage.bible_repository import BibleRepository
from app.storage.journal import JournalStore
from app.storage.materials import MaterialRepository
from app.storage.repositories import ChapterRepository
from app.storage.search_index import NameDictionaryRepository, SearchIndex
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.settings import DELETE_CONFIRMATION


class SearchService:
    """Own material writes and project-scoped search-cache synchronization."""

    def __init__(self):
        self._materials = MaterialRepository()
        self._chapters = ChapterRepository()
        self._bible = BibleRepository()
        self._names = NameDictionaryRepository()
        self._executor = IdempotentExecutor()
        self._index_lock = threading.RLock()

    def list_materials(self, context: ProjectContext) -> list[MaterialRecord]:
        return self._materials.list(context.root)

    def get_material(self, context: ProjectContext, material_id: str) -> MaterialView:
        return self._materials.get(context.root, material_id)

    def create_material(
        self,
        context: ProjectContext,
        payload: MaterialCreateRequest,
        key: str,
    ) -> MaterialWriteResult:
        """Commit a new material before making a best-effort cache update."""

        fingerprint = request_fingerprint("material-create", payload.model_dump(mode="json"))

        def apply() -> MaterialWriteResult:
            body = normalize_text(payload.body)
            material_id = f"m-{uuid4().hex[:12]}"
            record = MaterialRecord(
                id=material_id,
                title=payload.title,
                path=f"08-素材/files/{material_id}.md",
                tags=payload.tags,
                content_hash=body_hash(body),
                updated_at=datetime.now(timezone.utc),
            )
            records = self._materials.list(context.root)
            operations = self._materials.write_operations(context.root, records, record, body)
            JournalStore(context.root, f"material-{context.page_session_id}").execute(operations)
            return self._write_result(context, record.id)

        return self._executor.execute(context.project_id, "material-create", key, fingerprint, apply)

    def update_material(
        self,
        context: ProjectContext,
        material_id: str,
        payload: MaterialUpdateRequest,
        expected_file_hash: str,
        key: str,
    ) -> MaterialWriteResult:
        """Use If-Match to prevent an old material editor from overwriting changes."""

        fingerprint = request_fingerprint(
            "material-update",
            {"materialId": material_id, "expectedFileHash": expected_file_hash,
             "payload": payload.model_dump(mode="json")},
        )

        def apply() -> MaterialWriteResult:
            current = self._materials.get(context.root, material_id)
            self._require_current_hash(current, expected_file_hash)
            body = normalize_text(payload.body if payload.body is not None else current.body)
            record = MaterialRecord(
                id=current.id,
                title=payload.title if payload.title is not None else current.title,
                path=current.path,
                tags=payload.tags if payload.tags is not None else current.tags,
                content_hash=body_hash(body),
                updated_at=datetime.now(timezone.utc),
            )
            records = self._materials.list(context.root)
            operations = self._materials.write_operations(context.root, records, record, body)
            JournalStore(context.root, f"material-{context.page_session_id}").execute(operations)
            return self._write_result(context, material_id)

        return self._executor.execute(context.project_id, "material-update", key, fingerprint, apply)

    def delete_material(
        self,
        context: ProjectContext,
        material_id: str,
        expected_file_hash: str,
        confirmation: str,
        key: str,
    ) -> MaterialDeleteResult:
        """Delete body and metadata atomically after hash and phrase confirmation."""

        fingerprint = request_fingerprint(
            "material-delete",
            {"materialId": material_id, "expectedFileHash": expected_file_hash,
             "confirmation": confirmation},
        )

        def apply() -> MaterialDeleteResult:
            if confirmation != DELETE_CONFIRMATION:
                raise BusinessRuleError("Deleting a material requires explicit confirmation")
            current = self._materials.get(context.root, material_id)
            self._require_current_hash(current, expected_file_hash)
            records = self._materials.list(context.root)
            operations = self._materials.delete_operations(context.root, records, material_id)
            JournalStore(context.root, f"material-{context.page_session_id}").execute(operations)
            return MaterialDeleteResult(
                material_id=material_id,
                index_updated=self._try_synchronize(context),
            )

        return self._executor.execute(context.project_id, "material-delete", key, fingerprint, apply)

    def search(
        self,
        context: ProjectContext,
        query: str,
        kind: str | None = None,
        volume: str | None = None,
        limit: int = 20,
    ) -> list[SearchResult]:
        """Synchronize committed sources, then execute a parameterized local FTS query."""

        if not search_tokens(query):
            return []
        with self._index_lock:
            self._synchronize_with_recovery(context)
            try:
                hits = SearchIndex(context.root).search(query, kind, volume, limit)
            except sqlite3.DatabaseError as exc:
                raise BusinessRuleError("Search index is unavailable; rebuild it explicitly") from exc
        return [
            SearchResult(
                kind=hit.document.kind,
                resource_id=hit.document.resource_id,
                title=hit.document.title,
                volume=hit.document.volume,
                snippet=snippet_for(hit.document.body, query),
                score=hit.score,
                content_hash=hit.document.content_hash,
            )
            for hit in hits
        ]

    def rebuild_index(self, context: ProjectContext, key: str) -> SearchIndexStatus:
        """Explicitly discard only .index.db and rebuild it from authoritative files."""

        def apply() -> SearchIndexStatus:
            with self._index_lock:
                try:
                    count = SearchIndex(context.root).rebuild(self._documents(context))
                except (sqlite3.DatabaseError, OSError) as exc:
                    raise BusinessRuleError("Search index rebuild failed") from exc
            return SearchIndexStatus(document_count=count, rebuilt_at=datetime.now(timezone.utc))

        return self._executor.execute(
            context.project_id, "search-rebuild", key, request_fingerprint("search-rebuild", {}), apply
        )

    def match_names(self, context: ProjectContext, text: str) -> list[NameMatch]:
        """Consume the generated dictionary without treating it as setting authority."""

        return match_name_entries(self._names.list(context.root), text)

    def health_issues(self, context: ProjectContext) -> list[HealthIssue]:
        """Report cache corruption as a warning because the cache is never authoritative."""

        path = context.root / ".index.db"
        if not path.exists():
            return []
        try:
            with SearchIndex(context.root)._connect() as connection:
                connection.execute("SELECT count(*) FROM documents").fetchone()
        except sqlite3.DatabaseError:
            return [HealthIssue(
                severity="warning", code="INDEX_REBUILD_REQUIRED",
                message="检索缓存损坏，可从权威文件重建",
            )]
        return []

    def _documents(self, context: ProjectContext) -> list[SearchDocument]:
        documents = [
            SearchDocument(
                key=f"chapter:{record.metadata.id}", kind="chapter",
                resource_id=record.metadata.id, title=record.metadata.title,
                volume=record.metadata.volume, content_hash=body_hash(record.body),
                body=record.body,
            )
            for record in self._chapters.list(context.root)
        ]
        for record in self._materials.list(context.root):
            material = self._materials.get(context.root, record.id)
            documents.append(SearchDocument(
                key=f"material:{record.id}", kind="material", resource_id=record.id,
                title=record.title, volume="", content_hash=record.content_hash,
                body=f"{' '.join(record.tags)}\n{material.body}",
            ))
        for entry in self._bible.get(context.root).entries:
            body = f"{' '.join([entry.name, *entry.aliases])}\n{entry.body}\n{entry.fields}"
            documents.append(SearchDocument(
                key=f"setting:{entry.id}", kind="setting", resource_id=entry.id,
                title=entry.name, volume="", content_hash=body_hash(entry.model_dump_json()),
                body=body,
            ))
        return documents

    def _synchronize_with_recovery(self, context: ProjectContext) -> None:
        documents = self._documents(context)
        try:
            SearchIndex(context.root).synchronize(documents)
        except sqlite3.DatabaseError:
            try:
                SearchIndex(context.root).rebuild(documents)
            except (sqlite3.DatabaseError, OSError) as exc:
                raise BusinessRuleError("Search index is unavailable; rebuild it explicitly") from exc

    def _try_synchronize(self, context: ProjectContext) -> bool:
        with self._index_lock:
            try:
                self._synchronize_with_recovery(context)
                return True
            except (BusinessRuleError, ConflictError, OSError):
                return False

    def _write_result(self, context: ProjectContext, material_id: str) -> MaterialWriteResult:
        material = self._materials.get(context.root, material_id)
        return MaterialWriteResult(material=material, index_updated=self._try_synchronize(context))

    def _require_current_hash(self, current: MaterialView, expected_file_hash: str) -> None:
        if current.file_hash != expected_file_hash:
            raise ConflictError("Material file hash is stale")
