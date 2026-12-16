"""TXT import use case: persist parsed chapters as normal, fully covered manuscripts."""

from datetime import datetime, timezone
import hashlib
import threading

from app.domain.provenance import initial_spans
from app.domain.text import body_hash, count_words, normalize_text
from app.domain.txt_import import TXT_IMPORT_VOLUME, parse_txt_chapters
from app.models import (
    ChapterMetadata,
    ChapterProvenance,
    ProjectContext,
    TxtImportRequest,
    TxtImportResult,
)
from app.storage.journal import JournalStore
from app.storage.repositories import ChapterRepository, ProvenanceRepository
from app.use_cases.bounded_cache import BoundedIdempotencyCache


class TxtImportService:
    """Create chapters straight from a TXT manuscript without an edit-session round trip."""

    def __init__(self):
        self._chapters = ChapterRepository()
        self._provenance = ProvenanceRepository()
        self._idempotency = BoundedIdempotencyCache()
        self._lock = threading.RLock()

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
        cache_key = f"{context.project_id}:{idempotency_key}" if idempotency_key else ""
        with self._lock:
            if cache_key:
                cached = self._idempotency.get(cache_key, fingerprint)
                if cached is not None:
                    return cached
            imported: list[ChapterMetadata] = []
            now = datetime.now(timezone.utc)
            for item in chapters:
                record = self._chapters.create_record(context.root, item.title, TXT_IMPORT_VOLUME)
                body = normalize_text(item.body)
                metadata = record.metadata.model_copy(
                    update={
                        "word_count": count_words(body),
                        "content_hash": body_hash(body),
                        "last_applied_seq": 0,
                        "updated_at": now,
                    }
                )
                updated = record.model_copy(update={"metadata": metadata, "body": body})
                # Imported text was never typed in this app: mark it unknown, mirroring
                # external disk edits, so provenance never miscredits it as in-app typing.
                provenance = ChapterProvenance(
                    chapter_id=record.metadata.id,
                    spans=initial_spans(body, "unknown"),
                    last_applied_seq=0,
                    updated_at=now,
                )
                operations = [
                    self._chapters.operation_for(context.root, updated),
                    self._provenance.operation_for(context.root, provenance),
                ]
                JournalStore(context.root, f"chapter-{record.metadata.id}").execute(operations)
                imported.append(metadata)
            result = TxtImportResult(
                volume=TXT_IMPORT_VOLUME,
                chapter_count=len(imported),
                total_words=sum(item.word_count for item in imported),
                chapters=imported,
            )
            if cache_key:
                self._idempotency.remember(cache_key, fingerprint, result)
            return result
