"""Authoritative plain-text materials and their JSON metadata index."""

from __future__ import annotations

import json
from pathlib import Path

from app.domain.text import body_hash, file_hash, normalize_text
from app.models import (
    ConflictError,
    JournalOperation,
    MaterialRecord,
    MaterialView,
    NotFoundError,
)
from app.storage.file_operations import content_operation, delete_operation
from app.storage.paths import PathGuard


MATERIAL_INDEX_PATH = "08-素材/index.json"


class MaterialRepository:
    """Read materials and construct two-file journal operations without writing."""

    def list(self, root: Path) -> list[MaterialRecord]:
        """Load and strictly validate every material metadata record."""

        path = PathGuard.resolve_relative(root, MATERIAL_INDEX_PATH)
        if not path.exists():
            return []
        try:
            payload = json.loads(path.read_text("utf-8"))
            raw_items = payload["materials"]
            if not isinstance(raw_items, list):
                raise ValueError("Invalid material list")
            records = [MaterialRecord.model_validate(item) for item in raw_items]
        except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
            raise ConflictError("Material index is invalid") from exc
        ids = [record.id for record in records]
        if len(ids) != len(set(ids)):
            raise ConflictError("Duplicate material ID detected")
        return sorted(records, key=lambda item: item.updated_at, reverse=True)

    def get(self, root: Path, material_id: str) -> MaterialView:
        """Read one material and verify its body against the authoritative hash."""

        record = self._find(self.list(root), material_id)
        path = PathGuard.resolve_relative(root, record.path)
        try:
            body = normalize_text(path.read_text("utf-8"))
        except FileNotFoundError as exc:
            raise NotFoundError("Material body not found") from exc
        except (OSError, UnicodeError) as exc:
            raise ConflictError("Material body is invalid") from exc
        if body_hash(body) != record.content_hash:
            raise ConflictError("Material body hash mismatch")
        return MaterialView(
            **record.model_dump(),
            body=body,
            file_hash=file_hash(path),
        )

    def write_operations(
        self,
        root: Path,
        records: list[MaterialRecord],
        record: MaterialRecord,
        body: str,
    ) -> list[JournalOperation]:
        """Build the material body and whole metadata-index commit operations."""

        remaining = [item for item in records if item.id != record.id]
        document = {"materials": [_serialize(item) for item in [record, *remaining]]}
        return [
            content_operation(root, record.path, normalize_text(body)),
            content_operation(root, MATERIAL_INDEX_PATH, _json(document)),
        ]

    def delete_operations(
        self,
        root: Path,
        records: list[MaterialRecord],
        material_id: str,
    ) -> list[JournalOperation]:
        """Build a transaction that removes both body and metadata together."""

        record = self._find(records, material_id)
        remaining = [item for item in records if item.id != material_id]
        document = {"materials": [_serialize(item) for item in remaining]}
        return [
            delete_operation(root, record.path),
            content_operation(root, MATERIAL_INDEX_PATH, _json(document)),
        ]

    def _find(self, records: list[MaterialRecord], material_id: str) -> MaterialRecord:
        for record in records:
            if record.id == material_id:
                return record
        raise NotFoundError("Material not found")


def _serialize(record: MaterialRecord) -> dict:
    return record.model_dump(mode="json", by_alias=True)


def _json(document: dict) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"
