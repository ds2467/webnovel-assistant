"""Book import use case: persist parsed chapters as normal, fully covered manuscripts."""

from datetime import datetime, timezone
import hashlib
import re
import threading

from app.domain.provenance import initial_spans
from app.domain.text import body_hash, count_words, normalize_text
from app.domain.txt_import import (
    TXT_IMPORT_VOLUME,
    ImportedChapter,
    parse_document,
    parse_txt_chapters,
)
from app.models import (
    ChapterMetadata,
    ChapterProvenance,
    ChapterRecord,
    DocumentImportChapterPreview,
    DocumentImportPreview,
    DocumentImportRequest,
    ProjectContext,
    TxtImportRequest,
    TxtImportResult,
)
from app.storage.journal import JournalStore
from app.storage.repositories import ChapterRepository, ProvenanceRepository
from app.use_cases.bounded_cache import BoundedIdempotencyCache

PREVIEW_EXCERPT_CHARS = 80
_WHITESPACE = re.compile(r"\s+")


def _char_count(text: str) -> int:
    return len(_WHITESPACE.sub("", text))


class TxtImportService:
    """Create chapters straight from an imported manuscript without an edit-session round trip."""

    def __init__(self):
        self._chapters = ChapterRepository()
        self._provenance = ProvenanceRepository()
        self._idempotency = BoundedIdempotencyCache()
        self._lock = threading.RLock()

    def preview_document(self, payload: DocumentImportRequest) -> DocumentImportPreview:
        """Parse without writing anything; returns the chapter split for preview."""

        parsed = parse_document(payload.filename, payload.content, payload.content_base64)
        total_chars = sum(_char_count(item.body) for item in parsed.chapters)
        previews = []
        for item in parsed.chapters:
            body = item.body.strip()
            excerpt = body[:PREVIEW_EXCERPT_CHARS]
            if len(body) > PREVIEW_EXCERPT_CHARS:
                excerpt += "…"
            previews.append(DocumentImportChapterPreview(
                title=item.title,
                char_count=_char_count(body),
                preview=excerpt,
            ))
        notes = {
            "txt": "TXT 按独占一行的「第 X 章」标题分章。",
            "markdown": "Markdown 按 # 标题分章，开头的书名标题会自动跳过。",
            "docx": "DOCX 读取正文段落，按标题样式或「第 X 章」标题分章。",
        }
        return DocumentImportPreview(
            filename=payload.filename,
            format=parsed.format,
            chapter_count=len(parsed.chapters),
            total_chars=total_chars,
            chapters=previews,
            note=notes.get(parsed.format, ""),
        )

    def import_txt(
        self,
        context: ProjectContext,
        payload: TxtImportRequest,
        idempotency_key: str = "",
    ) -> TxtImportResult:
        chapters = parse_txt_chapters(payload.filename, payload.content)
        fingerprint = hashlib.sha256(
            f"{payload.filename}\0{payload.content}".encode("utf-8")
        ).hexdigest()
        return self._persist(context, chapters, fingerprint, idempotency_key)

    def import_document(
        self,
        context: ProjectContext,
        payload: DocumentImportRequest,
        idempotency_key: str = "",
    ) -> TxtImportResult:
        parsed = parse_document(payload.filename, payload.content, payload.content_base64)
        source = payload.content if payload.content else payload.content_base64
        fingerprint = hashlib.sha256(
            f"{payload.filename}\0{parsed.format}\0{source}".encode("utf-8")
        ).hexdigest()
        return self._persist(context, parsed.chapters, fingerprint, idempotency_key)

    def _prepare_chapter(
        self,
        context: ProjectContext,
        item: ImportedChapter,
        now: datetime,
        reserved_paths: set[str],
    ) -> tuple[ChapterRecord, ChapterProvenance]:
        record = self._chapters.create_record(
            context.root, item.title, TXT_IMPORT_VOLUME, reserved_paths
        )
        body = normalize_text(item.body)
        metadata = record.metadata.model_copy(update={
            "word_count": count_words(body),
            "content_hash": body_hash(body),
            "last_applied_seq": 0,
            "updated_at": now,
        })
        updated = record.model_copy(update={"metadata": metadata, "body": body})
        provenance = ChapterProvenance(
            chapter_id=record.metadata.id,
            spans=initial_spans(body, "unknown"),
            last_applied_seq=0,
            updated_at=now,
        )
        return updated, provenance

    def _persist(
        self,
        context: ProjectContext,
        chapters: list[ImportedChapter],
        fingerprint: str,
        idempotency_key: str,
    ) -> TxtImportResult:
        cache_key = f"{context.project_id}:{idempotency_key}" if idempotency_key else ""
        with self._lock:
            if cache_key:
                cached = self._idempotency.get(cache_key, fingerprint)
                if cached is not None:
                    return cached
            imported: list[ChapterMetadata] = []
            operations = []
            provenances: list[ChapterProvenance] = []
            reserved_paths: set[str] = set()
            now = datetime.now(timezone.utc)
            for item in chapters:
                record, provenance = self._prepare_chapter(
                    context, item, now, reserved_paths
                )
                reserved_paths.add(record.relative_path)
                imported.append(record.metadata)
                provenances.append(provenance)
                operations.append(self._chapters.operation_for(context.root, record))
            operations.append(
                self._provenance.operation_for_many(context.root, provenances)
            )
            JournalStore(context.root, "document-import").execute(operations)
            result = TxtImportResult(
                volume=TXT_IMPORT_VOLUME,
                chapter_count=len(imported),
                total_words=sum(item.word_count for item in imported),
                chapters=imported,
            )
            if cache_key:
                self._idempotency.remember(cache_key, fingerprint, result)
            return result
