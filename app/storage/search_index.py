"""Disposable SQLite FTS5 cache and authoritative name-dictionary reader."""

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3

from app.domain.search import SearchDocument, SearchHit, search_tokens
from app.models import ConflictError, SettingEntryType
from app.storage.paths import PathGuard
from app.storage.repositories import NAME_DICT_PATH


class SearchIndex:
    """Mirror authoritative projections into a delete-and-rebuild SQLite cache."""

    def __init__(self, root: Path):
        self._root = root
        self._path = PathGuard.resolve_relative(root, ".index.db")

    def synchronize(self, documents: list[SearchDocument]) -> None:
        """Apply changed hashes inside one SQLite transaction after authority commits."""

        with self._connect() as connection:
            self._ensure_schema(connection)
            existing = {
                row[0]: (row[1], row[2])
                for row in connection.execute("SELECT id, document_key, content_hash FROM documents")
            }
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

    def search(
        self,
        query: str,
        kind: str | None,
        volume: str | None,
        limit: int,
    ) -> list[SearchHit]:
        """Run a parameterized FTS query with optional kind and volume filters."""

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
        if kind is not None:
            sql += " AND d.kind = ?"
            parameters.append(kind)
        if volume is not None:
            sql += " AND d.volume = ?"
            parameters.append(volume)
        sql += " ORDER BY bm25(search_fts), d.document_key LIMIT ?"
        parameters.append(limit)
        with self._connect() as connection:
            self._ensure_schema(connection)
            rows = connection.execute(sql, parameters).fetchall()
        return [_hit(row) for row in rows]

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

    def _delete_stale(self, connection, existing: dict, wanted: dict) -> None:
        for key, (document_id, _) in existing.items():
            if key in wanted:
                continue
            connection.execute("DELETE FROM search_fts WHERE document_id = ?", (str(document_id),))
            connection.execute("DELETE FROM documents WHERE id = ?", (document_id,))

    def _upsert(self, connection, existing, document: SearchDocument) -> None:
        tokens = " ".join(search_tokens(f"{document.title} {document.body}"))
        if existing is None:
            cursor = connection.execute(
                "INSERT INTO documents "
                "(document_key, kind, resource_id, title, volume, content_hash, body) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                _document_values(document),
            )
            document_id = cursor.lastrowid
        else:
            document_id, previous_hash = existing
            if previous_hash == document.content_hash:
                return
            connection.execute(
                "UPDATE documents SET kind = ?, resource_id = ?, title = ?, volume = ?, "
                "content_hash = ?, body = ? WHERE id = ?",
                (*_document_values(document)[1:], document_id),
            )
            connection.execute("DELETE FROM search_fts WHERE document_id = ?", (str(document_id),))
        connection.execute(
            "INSERT INTO search_fts (document_id, tokens) VALUES (?, ?)",
            (str(document_id), tokens),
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
