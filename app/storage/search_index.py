"""Disposable SQLite FTS5 cache and authoritative name-dictionary reader."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3

from app.domain.embeddings import (
    EMBEDDING_DIMS,
    cosine,
    embed_text,
    pack_vector,
    unpack_vector,
)
from app.domain.search import SearchDocument, SearchHit, search_tokens
from app.models import ConflictError, SettingEntryType
from app.storage.paths import PathGuard
from app.storage.repositories import NAME_DICT_PATH


@dataclass(frozen=True)
class SourceFingerprint:
    """Cheap stat fingerprint of one authoritative file feeding the cache."""

    path: str
    mtime_ns: int
    size: int
    kind: str
    document_keys: tuple[str, ...]


LEXICAL_WEIGHT = 0.5
VECTOR_WEIGHT = 0.5


@dataclass(frozen=True)
class HybridHit:
    """One fused FTS5 + local-vector hit with both component scores."""

    document: SearchDocument
    score: float
    lexical_score: float
    vector_score: float


class SearchIndex:
    """Mirror authoritative projections into a disposable SQLite cache.

    ``documents``/``search_fts`` hold indexed content; ``sources`` maps each
    authoritative file to its ``(mtime_ns, size)`` and the document keys it
    produced. Queries probe ``sources`` first and only re-read files whose
    stat fingerprint changed, so steady-state latency no longer grows with
    manuscript length.
    """

    def __init__(self, root: Path):
        self._root = root
        self._path = PathGuard.resolve_relative(root, ".index.db")

    def synchronize(self, documents: list[SearchDocument]) -> None:
        """Full prune-and-upsert sync used by rebuilds and unit tests."""

        with self._connect() as connection:
            self._ensure_schema(connection)
            existing = self._existing_documents(connection)
            wanted = {document.key: document for document in documents}
            self._delete_stale(connection, existing, wanted)
            for document in documents:
                self._upsert(connection, existing.get(document.key), document)

    def rebuild(self, documents: list[SearchDocument]) -> int:
        """Delete only cache files and reconstruct every row from authority DTOs."""

        for suffix in ("", "-wal", "-shm"):
            Path(f"{self._path}{suffix}").unlink(missing_ok=True)
        self.synchronize(documents)
        return len(documents)

    def sources(self) -> dict[str, SourceFingerprint]:
        """Return stored per-file fingerprints keyed by project-relative path."""

        with self._connect() as connection:
            self._ensure_schema(connection)
            rows = connection.execute(
                "SELECT path, mtime_ns, size, kind, document_keys FROM sources"
            ).fetchall()
        return {
            row[0]: SourceFingerprint(
                row[0], row[1], row[2], row[3], tuple(json.loads(row[4]))
            )
            for row in rows
        }

    def apply_changes(
        self,
        upserts: list[SearchDocument],
        deletes: list[str],
        source_upserts: list[SourceFingerprint] | tuple = (),
        source_deletes: list[str] | tuple = (),
    ) -> None:
        """Apply one incremental plan inside a single SQLite transaction."""

        with self._connect() as connection:
            self._ensure_schema(connection)
            existing = self._existing_documents(connection)
            for key in deletes:
                row = existing.pop(key, None)
                if row is None:
                    continue
                connection.execute(
                    "DELETE FROM search_fts WHERE document_id = ?", (str(row[0]),)
                )
                connection.execute("DELETE FROM documents WHERE id = ?", (row[0],))
                connection.execute("DELETE FROM vectors WHERE document_key = ?", (key,))
            for document in upserts:
                self._upsert(connection, existing.get(document.key), document)
            for path in source_deletes:
                connection.execute("DELETE FROM sources WHERE path = ?", (path,))
            for source in source_upserts:
                self._write_source(connection, source)

    def replace_sources(self, sources: list[SourceFingerprint]) -> None:
        """Replace the whole fingerprint manifest after a full rebuild."""

        with self._connect() as connection:
            self._ensure_schema(connection)
            connection.execute("DELETE FROM sources")
            for source in sources:
                self._write_source(connection, source)

    def search(
        self,
        query: str,
        kind: str | None,
        volume: str | None,
        limit: int,
    ) -> list[SearchHit]:
        """Run a parameterized FTS query with optional kind and volume filters."""

        with self._connect() as connection:
            self._ensure_schema(connection)
            rows = self._fts_rows(connection, query, kind, volume, limit)
        return [_hit(row) for row in rows]

    def hybrid_search(
        self,
        query: str,
        kind: str | tuple[str, ...] | None,
        volume: str | None,
        limit: int,
    ) -> list[HybridHit]:
        """Fuse FTS5 relevance with local-vector cosine similarity.

        Documents missing a stored vector (for example an index created before
        vectors existed) are backfilled on the fly inside the same connection.
        """

        query_vector = embed_text(query)
        if not any(query_vector):
            return []
        with self._connect() as connection:
            self._ensure_schema(connection)
            candidates = self._candidate_rows(connection, kind, volume)
            if not candidates:
                return []
            vectors = self._vectors_for(connection, candidates)
            lexical_rows = self._fts_rows(
                connection, query, kind, volume, max(limit * 4, 40)
            )

        score_by_key: dict[str, float] = {}
        for row in lexical_rows:
            key = row[0]
            score_by_key[key] = max(0.0, -float(row[7]))
        best_lexical = max(score_by_key.values()) if score_by_key else 0.0

        fused: list[HybridHit] = []
        for document in candidates:
            lexical_raw = score_by_key.get(document.key, 0.0)
            lexical_score = lexical_raw / best_lexical if best_lexical > 0 else 0.0
            vector_score = cosine(query_vector, vectors.get(document.key, []))
            score = LEXICAL_WEIGHT * lexical_score + VECTOR_WEIGHT * vector_score
            if score <= 0.0:
                continue
            fused.append(HybridHit(
                document=document,
                score=round(score, 6),
                lexical_score=round(lexical_score, 6),
                vector_score=round(vector_score, 6),
            ))
        fused.sort(key=lambda hit: (-hit.score, hit.document.key))
        return fused[:limit]

    def _fts_rows(
        self,
        connection: sqlite3.Connection,
        query: str,
        kind: str | tuple[str, ...] | None,
        volume: str | None,
        limit: int,
    ) -> list[tuple]:
        expression = " AND ".join(search_tokens(query))
        if not expression:
            return []
        sql = (
            "SELECT d.document_key, d.kind, d.resource_id, d.title, d.volume, "
            "d.content_hash, d.body, bm25(search_fts) "
            "FROM search_fts JOIN documents d ON d.id = CAST(search_fts.document_id AS INTEGER) "
            "WHERE search_fts MATCH ?"
        )
        parameters: list[object] = [expression]
        if isinstance(kind, (tuple, list, set)):
            kinds = list(kind)
            sql += " AND d.kind IN (" + ", ".join("?" for _ in kinds) + ")"
            parameters.extend(kinds)
        elif kind is not None:
            sql += " AND d.kind = ?"
            parameters.append(kind)
        if volume is not None:
            sql += " AND d.volume = ?"
            parameters.append(volume)
        sql += " ORDER BY bm25(search_fts), d.document_key LIMIT ?"
        parameters.append(limit)
        return connection.execute(sql, parameters).fetchall()

    def _candidate_rows(
        self,
        connection: sqlite3.Connection,
        kind: str | tuple[str, ...] | None,
        volume: str | None,
    ) -> list[SearchDocument]:
        sql = (
            "SELECT document_key, kind, resource_id, title, volume, content_hash, body "
            "FROM documents"
        )
        clauses: list[str] = []
        parameters: list[object] = []
        if isinstance(kind, (tuple, list, set)):
            kinds = list(kind)
            clauses.append("kind IN (" + ", ".join("?" for _ in kinds) + ")")
            parameters.extend(kinds)
        elif kind is not None:
            clauses.append("kind = ?")
            parameters.append(kind)
        if volume is not None:
            clauses.append("volume = ?")
            parameters.append(volume)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY document_key"
        return [SearchDocument(*row) for row in connection.execute(sql, parameters).fetchall()]

    def _vectors_for(
        self, connection: sqlite3.Connection, documents: list[SearchDocument]
    ) -> dict[str, list[float]]:
        stored = {
            row[0]: unpack_vector(row[1], int(row[2]))
            for row in connection.execute(
                "SELECT document_key, vector, dims FROM vectors"
            ).fetchall()
        }
        result: dict[str, list[float]] = {}
        for document in documents:
            vector = stored.get(document.key)
            if vector is None or len(vector) != EMBEDDING_DIMS:
                vector = embed_text(f"{document.title} {document.body}")
                connection.execute(
                    "INSERT OR REPLACE INTO vectors (document_key, dims, vector) VALUES (?, ?, ?)",
                    (document.key, len(vector), pack_vector(vector)),
                )
            result[document.key] = vector
        return result

    @contextmanager
    def _connect(self):
        """Close every cache connection so an explicit rebuild cannot be locked."""

        connection = sqlite3.connect(self._path, timeout=5)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _ensure_schema(self, connection: sqlite3.Connection) -> None:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS documents ("
            "id INTEGER PRIMARY KEY, document_key TEXT UNIQUE NOT NULL, kind TEXT NOT NULL, "
            "resource_id TEXT NOT NULL, title TEXT NOT NULL, volume TEXT NOT NULL, "
            "content_hash TEXT NOT NULL, body TEXT NOT NULL)"
        )
        connection.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS search_fts "
            "USING fts5(document_id UNINDEXED, tokens)"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS sources ("
            "path TEXT PRIMARY KEY, mtime_ns INTEGER NOT NULL, size INTEGER NOT NULL, "
            "kind TEXT NOT NULL, document_keys TEXT NOT NULL)"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS vectors ("
            "document_key TEXT PRIMARY KEY, dims INTEGER NOT NULL, vector BLOB NOT NULL)"
        )

    def _existing_documents(self, connection: sqlite3.Connection) -> dict[str, tuple]:
        return {
            row[1]: row
            for row in connection.execute(
                "SELECT id, document_key, kind, resource_id, title, volume, content_hash, body "
                "FROM documents"
            )
        }

    def _delete_stale(self, connection, existing: dict, wanted: dict) -> None:
        for key, row in existing.items():
            if key in wanted:
                continue
            connection.execute("DELETE FROM search_fts WHERE document_id = ?", (str(row[0]),))
            connection.execute("DELETE FROM documents WHERE id = ?", (row[0],))
            connection.execute("DELETE FROM vectors WHERE document_key = ?", (key,))

    def _upsert(self, connection, existing, document: SearchDocument) -> None:
        values = _document_values(document)
        if existing is None:
            cursor = connection.execute(
                "INSERT INTO documents "
                "(document_key, kind, resource_id, title, volume, content_hash, body) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                values,
            )
            self._write_tokens(connection, cursor.lastrowid, document)
            self._write_vector(connection, document)
            return
        document_id = existing[0]
        # Compare every indexed field, not only content_hash: renaming a chapter
        # or retagging a material keeps the body hash but must refresh the index.
        if tuple(existing[2:]) == values[1:]:
            return
        connection.execute(
            "UPDATE documents SET kind = ?, resource_id = ?, title = ?, volume = ?, "
            "content_hash = ?, body = ? WHERE id = ?",
            (*values[1:], document_id),
        )
        connection.execute("DELETE FROM search_fts WHERE document_id = ?", (str(document_id),))
        self._write_tokens(connection, document_id, document)
        self._write_vector(connection, document)

    def _write_vector(self, connection, document: SearchDocument) -> None:
        vector = embed_text(f"{document.title} {document.body}")
        connection.execute(
            "INSERT OR REPLACE INTO vectors (document_key, dims, vector) VALUES (?, ?, ?)",
            (document.key, len(vector), pack_vector(vector)),
        )

    def _write_tokens(self, connection, document_id: int, document: SearchDocument) -> None:
        tokens = " ".join(search_tokens(f"{document.title} {document.body}"))
        connection.execute(
            "INSERT INTO search_fts (document_id, tokens) VALUES (?, ?)",
            (str(document_id), tokens),
        )

    def _write_source(self, connection, source: SourceFingerprint) -> None:
        connection.execute(
            "INSERT OR REPLACE INTO sources (path, mtime_ns, size, kind, document_keys) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                source.path,
                source.mtime_ns,
                source.size,
                source.kind,
                json.dumps(list(source.document_keys)),
            ),
        )


class NameDictionaryRepository:
    """Read the generated dictionary strictly; never treat it as setting authority."""

    def list(self, root: Path) -> list[dict]:
        path = PathGuard.resolve_relative(root, NAME_DICT_PATH)
        if not path.exists():
            return []
        try:
            payload = json.loads(path.read_text("utf-8"))
            entries = payload["entries"]
            if not isinstance(entries, list):
                raise ValueError("Invalid name dictionary")
            return [_validate_entry(entry) for entry in entries]
        except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
            raise ConflictError("Name dictionary is invalid") from exc


def _validate_entry(entry: dict) -> dict:
    if not isinstance(entry, dict):
        raise ValueError("Invalid name dictionary entry")
    result = {key: entry[key] for key in ("id", "type", "name", "aliases")}
    if not all(isinstance(result[key], str) and result[key] for key in ("id", "name")):
        raise ValueError("Invalid name dictionary identity")
    SettingEntryType(result["type"])
    if not isinstance(result["aliases"], list) or not all(
        isinstance(alias, str) for alias in result["aliases"]
    ):
        raise ValueError("Invalid name dictionary aliases")
    return result


def _document_values(document: SearchDocument) -> tuple:
    return (
        document.key,
        document.kind,
        document.resource_id,
        document.title,
        document.volume,
        document.content_hash,
        document.body,
    )


def _hit(row: tuple) -> SearchHit:
    document = SearchDocument(*row[:7])
    return SearchHit(document=document, score=-float(row[7]))
