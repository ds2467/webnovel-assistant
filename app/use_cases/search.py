"""Application workflows for materials, name matching, and rebuildable FTS."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from stat import S_ISREG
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
    ChapterRecord,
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
from app.storage.materials import MATERIAL_INDEX_PATH, MaterialRepository
from app.storage.memory import MemoryRepository
from app.storage.repositories import BIBLE_PATH, MEMORY_PATH, ChapterRepository
from app.storage.search_index import (
    HybridHit,
    NameDictionaryRepository,
    SearchIndex,
    SourceFingerprint,
)
from app.storage.summaries import SUMMARY_PATH, SummaryRepository
from app.use_cases.execution import IdempotentExecutor, request_fingerprint
from app.use_cases.settings import DELETE_CONFIRMATION


@dataclass
class _SyncPlan:
    """Documents and source fingerprints one incremental sync must apply."""

    upserts: list[SearchDocument] = field(default_factory=list)
    deletes: list[str] = field(default_factory=list)
    source_upserts: list[SourceFingerprint] = field(default_factory=list)
    source_deletes: list[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.upserts or self.deletes or self.source_upserts or self.source_deletes)


class SearchService:
    """Own material writes and project-scoped search-cache synchronization."""

    def __init__(self):
        self._materials = MaterialRepository()
        self._chapters = ChapterRepository()
        self._bible = BibleRepository()
        self._memory = MemoryRepository()
        self._summaries = SummaryRepository()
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
        semantic: bool = False,
    ) -> list[SearchResult]:
        """Probe changed sources, then run FTS or the fused hybrid recall query."""

        if not search_tokens(query):
            return []
        with self._index_lock:
            self._synchronize_with_recovery(context)
            try:
                index = SearchIndex(context.root)
                if semantic:
                    hybrid_hits = index.hybrid_search(query, kind, volume, limit)
                else:
                    hybrid_hits = [
                        HybridHit(
                            hit.document, hit.score,
                            round(max(0.0, -float(hit.score)), 6), 0.0,
                        )
                        for hit in index.search(query, kind, volume, limit)
                    ]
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
                lexical_score=hit.lexical_score,
                vector_score=hit.vector_score,
            )
            for hit in hybrid_hits
        ]

    def hybrid_recall(
        self,
        context: ProjectContext,
        query: str,
        kinds: tuple[str, ...] = ("memory", "summary", "setting"),
        limit: int = 5,
    ) -> list[HybridHit]:
        """Fuse FTS5 and local-vector hits over recall-scoped document kinds."""

        if not query.strip() or not search_tokens(query):
            return []
        with self._index_lock:
            self._synchronize_with_recovery(context)
            try:
                return SearchIndex(context.root).hybrid_search(query, kinds, None, limit)
            except sqlite3.DatabaseError as exc:
                raise BusinessRuleError("Search index is unavailable; rebuild it explicitly") from exc

    def rebuild_index(self, context: ProjectContext, key: str) -> SearchIndexStatus:
        """Explicitly discard only .index.db and rebuild it from authoritative files."""

        def apply() -> SearchIndexStatus:
            with self._index_lock:
                try:
                    documents, sources = self._full_documents(context)
                    index = SearchIndex(context.root)
                    count = index.rebuild(documents)
                    index.replace_sources(sources)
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

    def _full_documents(
        self, context: ProjectContext
    ) -> tuple[list[SearchDocument], list[SourceFingerprint]]:
        """Read every authoritative source; used for cold rebuilds and profiling."""

        root = context.root
        documents: list[SearchDocument] = []
        sources: list[SourceFingerprint] = []
        seen_chapters: set[str] = set()
        for relative, (mtime_ns, size) in self._chapter_files(root).items():
            record = self._chapters.read(root, relative)
            if record.metadata.id in seen_chapters:
                raise ConflictError("Duplicate chapter ID detected")
            seen_chapters.add(record.metadata.id)
            document = _chapter_document(record)
            documents.append(document)
            sources.append(
                SourceFingerprint(relative, mtime_ns, size, "chapter", (document.key,))
            )
        index_stat = _file_stat(root, MATERIAL_INDEX_PATH)
        if index_stat is not None:
            material_keys: list[str] = []
            for record in self._materials.list(root):
                view = self._materials.get(root, record.id)
                document = _material_document(record, view.body)
                documents.append(document)
                material_keys.append(document.key)
                stat = _file_stat(root, record.path)
                if stat is not None:
                    sources.append(
                        SourceFingerprint(record.path, stat[0], stat[1], "material", (document.key,))
                    )
            sources.append(
                SourceFingerprint(
                    MATERIAL_INDEX_PATH, index_stat[0], index_stat[1], "material", tuple(material_keys)
                )
            )
        bible_stat = _file_stat(root, BIBLE_PATH)
        if bible_stat is not None:
            setting_documents = self._setting_documents(context)
            documents.extend(setting_documents)
            sources.append(
                SourceFingerprint(
                    BIBLE_PATH,
                    bible_stat[0],
                    bible_stat[1],
                    "bible",
                    tuple(document.key for document in setting_documents),
                )
            )
        for path, kind, builder in (
            (MEMORY_PATH, "memory", self._memory_documents),
            (SUMMARY_PATH, "summary", self._summary_documents),
        ):
            stat = _file_stat(root, path)
            if stat is None:
                continue
            extra_documents = builder(context)
            documents.extend(extra_documents)
            sources.append(
                SourceFingerprint(
                    path, stat[0], stat[1], kind,
                    tuple(document.key for document in extra_documents),
                )
            )
        return documents, sources

    def _documents(self, context: ProjectContext) -> list[SearchDocument]:
        """Return every document from authoritative files (cold path only)."""

        return self._full_documents(context)[0]

    def _setting_documents(self, context: ProjectContext) -> list[SearchDocument]:
        documents: list[SearchDocument] = []
        for entry in self._bible.get(context.root).entries:
            body = f"{' '.join([entry.name, *entry.aliases])}\n{entry.body}\n{entry.fields}"
            documents.append(SearchDocument(
                key=f"setting:{entry.id}", kind="setting", resource_id=entry.id,
                title=entry.name, volume="", content_hash=body_hash(entry.model_dump_json()),
                body=body,
            ))
        return documents

    def _memory_documents(self, context: ProjectContext) -> list[SearchDocument]:
        """Project only confirmed memory items: pending output is never recalled."""

        document = self._memory.get(context.root)
        documents: list[SearchDocument] = []
        for item in document.items.values():
            if item.status != "confirmed":
                continue
            label = MEMORY_KIND_LABELS.get(item.kind, "记忆")
            subject = item.subject
            if item.subject and item.counterpart:
                subject = f"{item.subject}→{item.counterpart}"
            title = f"{label}·{subject or item.summary[:20]}"
            body = "\n".join(part for part in (
                f"{label}：{item.summary}",
                item.detail,
                f"依据：{item.evidence}" if item.evidence else "",
                f"出自章节：{item.chapter_id}",
            ) if part)
            documents.append(SearchDocument(
                key=f"memory:{item.item_id}", kind="memory", resource_id=item.item_id,
                title=title[:200], volume="",
                content_hash=body_hash(item.model_dump_json()),
                body=body[:4000],
            ))
        return documents

    def _summary_documents(self, context: ProjectContext) -> list[SearchDocument]:
        """Project summaries so far-back chapters can be recalled semantically."""

        document = self._summaries.get(context.root)
        documents: list[SearchDocument] = []
        for item in document.items.values():
            label = SUMMARY_KIND_LABELS.get(item.kind, "摘要")
            documents.append(SearchDocument(
                key=f"summary:{item.summary_id}", kind="summary",
                resource_id=item.summary_id,
                title=f"{label}·{item.parent_id}"[:200], volume="",
                content_hash=body_hash(f"{item.text}\n{item.updated_at.isoformat()}"),
                body=item.text[:4000],
            ))
        return documents

    def _plan_json_documents(
        self,
        context: ProjectContext,
        stored: dict[str, SourceFingerprint],
        plan: _SyncPlan,
        *,
        path: str,
        kind: str,
        builder,
    ) -> None:
        """Plan incremental updates for one JSON authority file (memory/summary)."""

        previous = stored.get(path)
        stat = _file_stat(context.root, path)
        if stat is None:
            if previous is not None:
                plan.deletes.extend(previous.document_keys)
                plan.source_deletes.append(path)
            return
        if previous is not None and (previous.mtime_ns, previous.size) == stat:
            return
        documents = builder(context)
        old_keys = previous.document_keys if previous is not None else ()
        new_keys = {document.key for document in documents}
        plan.deletes.extend(key for key in old_keys if key not in new_keys)
        plan.upserts.extend(documents)
        if previous is not None:
            plan.source_deletes.append(path)
        plan.source_upserts.append(
            SourceFingerprint(path, stat[0], stat[1], kind, tuple(d.key for d in documents))
        )

    def _chapter_files(self, root: Path) -> dict[str, tuple[int, int]]:
        """Stat chapter files without reading them, keyed by project-relative path.

        No per-file PathGuard resolution here: probing only reads filesystem
        metadata, while every actual read goes through ChapterRepository.read,
        which still enforces path containment.
        """

        chapter_root = root / "05-正文"
        if not chapter_root.exists():
            return {}
        files: dict[str, tuple[int, int]] = {}
        for path in chapter_root.rglob("*.md"):
            try:
                stat = path.stat()
            except OSError:
                continue
            if not S_ISREG(stat.st_mode):
                continue
            relative = path.relative_to(root).as_posix()
            files[relative] = (stat.st_mtime_ns, stat.st_size)
        return files

    def _plan_changes(
        self, context: ProjectContext, stored: dict[str, SourceFingerprint]
    ) -> _SyncPlan:
        """Compare stat fingerprints with the manifest and plan minimal work."""

        plan = _SyncPlan()
        self._plan_chapter_changes(context.root, stored, plan)
        self._plan_material_changes(context, stored, plan)
        self._plan_bible_changes(context, stored, plan)
        self._plan_json_documents(
            context, stored, plan, path=MEMORY_PATH, kind="memory",
            builder=self._memory_documents,
        )
        self._plan_json_documents(
            context, stored, plan, path=SUMMARY_PATH, kind="summary",
            builder=self._summary_documents,
        )
        return plan

    def _plan_chapter_changes(
        self, root: Path, stored: dict[str, SourceFingerprint], plan: _SyncPlan
    ) -> None:
        chapter_files = self._chapter_files(root)
        stored_chapters = {
            path: source for path, source in stored.items() if source.kind == "chapter"
        }
        owners = {
            key: path
            for path, source in stored_chapters.items()
            for key in source.document_keys
        }
        for relative, (mtime_ns, size) in chapter_files.items():
            previous = stored_chapters.get(relative)
            if previous and previous.mtime_ns == mtime_ns and previous.size == size:
                continue
            record = self._chapters.read(root, relative)
            document = _chapter_document(record)
            owner = owners.get(document.key)
            if owner is not None and owner != relative:
                raise ConflictError("Duplicate chapter ID detected")
            owners[document.key] = relative
            plan.upserts.append(document)
            plan.source_upserts.append(
                SourceFingerprint(relative, mtime_ns, size, "chapter", (document.key,))
            )
            if previous and previous.document_keys != (document.key,):
                plan.deletes.extend(previous.document_keys)
        for relative, previous in stored_chapters.items():
            if relative in chapter_files:
                continue
            plan.deletes.extend(previous.document_keys)
            plan.source_deletes.append(relative)

    def _plan_material_changes(
        self, context: ProjectContext, stored: dict[str, SourceFingerprint], plan: _SyncPlan
    ) -> None:
        root = context.root
        material_sources = {
            path: source for path, source in stored.items() if source.kind == "material"
        }
        index_stat = _file_stat(root, MATERIAL_INDEX_PATH)
        dirty = False
        if index_stat is None:
            dirty = bool(material_sources)
        else:
            index_source = material_sources.get(MATERIAL_INDEX_PATH)
            if index_source is None or (index_source.mtime_ns, index_source.size) != index_stat:
                dirty = True
            else:
                for path, source in material_sources.items():
                    if path == MATERIAL_INDEX_PATH:
                        continue
                    stat = _file_stat(root, path)
                    if stat is None or stat != (source.mtime_ns, source.size):
                        dirty = True
                        break
        if not dirty:
            return
        old_keys = [
            key for source in material_sources.values() for key in source.document_keys
        ]
        documents: list[SearchDocument] = []
        new_sources: list[SourceFingerprint] = []
        if index_stat is not None:
            for record in self._materials.list(root):
                view = self._materials.get(root, record.id)
                document = _material_document(record, view.body)
                documents.append(document)
                stat = _file_stat(root, record.path)
                if stat is not None:
                    new_sources.append(
                        SourceFingerprint(record.path, stat[0], stat[1], "material", (document.key,))
                    )
            new_sources.append(
                SourceFingerprint(
                    MATERIAL_INDEX_PATH,
                    index_stat[0],
                    index_stat[1],
                    "material",
                    tuple(document.key for document in documents),
                )
            )
        new_keys = {document.key for document in documents}
        plan.deletes.extend(key for key in old_keys if key not in new_keys)
        plan.upserts.extend(documents)
        plan.source_deletes.extend(material_sources.keys())
        plan.source_upserts.extend(new_sources)

    def _plan_bible_changes(
        self, context: ProjectContext, stored: dict[str, SourceFingerprint], plan: _SyncPlan
    ) -> None:
        previous = stored.get(BIBLE_PATH)
        stat = _file_stat(context.root, BIBLE_PATH)
        if stat is None:
            if previous is None:
                return
        elif previous is not None and (previous.mtime_ns, previous.size) == stat:
            return
        documents = self._setting_documents(context)
        old_keys = previous.document_keys if previous is not None else ()
        new_keys = {document.key for document in documents}
        plan.deletes.extend(key for key in old_keys if key not in new_keys)
        plan.upserts.extend(documents)
        if previous is not None:
            plan.source_deletes.append(BIBLE_PATH)
        if stat is not None:
            plan.source_upserts.append(
                SourceFingerprint(
                    BIBLE_PATH, stat[0], stat[1], "bible",
                    tuple(document.key for document in documents),
                )
            )

    def _synchronize_with_recovery(self, context: ProjectContext) -> None:
        """Probe stat fingerprints first; only changed sources are re-read."""

        index = SearchIndex(context.root)
        try:
            plan = self._plan_changes(context, index.sources())
            if not plan.is_empty:
                index.apply_changes(
                    plan.upserts, plan.deletes, plan.source_upserts, plan.source_deletes
                )
        except sqlite3.DatabaseError:
            try:
                documents, sources = self._full_documents(context)
                index.rebuild(documents)
                index.replace_sources(sources)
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


def _file_stat(root: Path, relative: str) -> tuple[int, int] | None:
    """Return (mtime_ns, size) for a project-relative file, or None when absent.

    Uses a plain stat (no PathGuard resolution) because the probe only touches
    metadata; full reads keep validating containment in the repositories.
    """

    candidate = Path(relative)
    if not relative or candidate.is_absolute() or ".." in candidate.parts:
        return None
    try:
        stat = (root / candidate).stat()
    except OSError:
        return None
    if not S_ISREG(stat.st_mode):
        return None
    return stat.st_mtime_ns, stat.st_size


MEMORY_KIND_LABELS = {
    "character_state": "人物状态",
    "relationship": "关系",
    "foreshadow": "伏笔变化",
}

SUMMARY_KIND_LABELS = {
    "chapter": "章节摘要",
    "volume": "卷摘要",
    "book": "全书记忆",
}


def _chapter_document(record: ChapterRecord) -> SearchDocument:
    return SearchDocument(
        key=f"chapter:{record.metadata.id}", kind="chapter",
        resource_id=record.metadata.id, title=record.metadata.title,
        volume=record.metadata.volume, content_hash=body_hash(record.body),
        body=record.body,
    )


def _material_document(record: MaterialRecord, body: str) -> SearchDocument:
    return SearchDocument(
        key=f"material:{record.id}", kind="material", resource_id=record.id,
        title=record.title, volume="", content_hash=record.content_hash,
        body=f"{' '.join(record.tags)}\n{body}",
    )
