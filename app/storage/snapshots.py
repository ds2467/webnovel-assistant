"""Single-chapter snapshots, segment hashes, and provenance companions."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from app.domain.text import (
    body_hash,
    file_hash,
    normalize_text,
    normalized_file_hash,
    serialize_markdown,
    split_frontmatter,
)
from app.models import (
    ChapterMetadata,
    ChapterProvenance,
    ChapterRecord,
    ConflictError,
    FileState,
    JournalOperation,
    NotFoundError,
    Snapshot,
)
from app.storage.journal import JournalStore
from app.storage.paths import PathGuard


SNAPSHOT_MANIFEST = "10-版本/快照清单.json"


@dataclass(frozen=True)
class LoadedSnapshot:
    snapshot: Snapshot
    metadata: ChapterMetadata
    body: str
    provenance: ChapterProvenance


class SnapshotStore:
    """Persist immutable chapter snapshots and their provenance metadata."""

    def create(
        self,
        root: Path,
        chapter: ChapterRecord,
        provenance: ChapterProvenance,
        reason: str,
    ) -> Snapshot:
        tx_id = str(uuid4())
        snapshot_id = f"snapshot-{uuid4().hex}"
        relative_path = f"10-版本/snapshots/{snapshot_id}.md"
        companion_path = f"10-版本/snapshots/{snapshot_id}.provenance.json"
        content = serialize_markdown(chapter.metadata.model_dump(mode="json", by_alias=True), chapter.body)
        snapshot = Snapshot(
            snapshot_id=snapshot_id,
            timestamp=datetime.now(timezone.utc),
            chapter_id=chapter.metadata.id,
            reason=reason,
            file_hash=chapter.file_hash,
            segment_hashes=_segment_hashes(chapter.body),
            path=relative_path,
            tx_id=tx_id,
        )
        manifest = self._load_manifest(root)
        manifest["snapshots"].append(snapshot.model_dump(mode="json", by_alias=True))
        operations = [
            _content_operation(root, relative_path, content),
            _content_operation(
                root,
                companion_path,
                json.dumps(provenance.model_dump(mode="json", by_alias=True), ensure_ascii=False) + "\n",
            ),
            _content_operation(
                root,
                SNAPSHOT_MANIFEST,
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            ),
        ]
        JournalStore(root, f"snapshot-{chapter.metadata.id}").execute(operations, tx_id)
        return snapshot

    def load(self, root: Path, snapshot_id: str) -> LoadedSnapshot:
        """Load and validate an immutable snapshot and its provenance companion."""

        manifest = self._load_manifest(root)
        raw = next(
            (item for item in manifest["snapshots"] if item.get("snapshotId") == snapshot_id),
            None,
        )
        if not raw:
            raise NotFoundError("Snapshot not found")
        snapshot = Snapshot.model_validate(raw)
        path = PathGuard.resolve_relative(root, snapshot.path)
        try:
            document = split_frontmatter(path.read_text("utf-8"))
            metadata = ChapterMetadata.model_validate(document.metadata)
        except (OSError, ValueError) as exc:
            raise ConflictError("Snapshot content is invalid") from exc
        if metadata.content_hash != body_hash(document.body):
            raise ConflictError("Snapshot body hash mismatch")
        if _segment_hashes(document.body) != snapshot.segment_hashes:
            raise ConflictError("Snapshot segment hash mismatch")
        companion_path = PathGuard.resolve_relative(
            root,
            snapshot.path.removesuffix(".md") + ".provenance.json",
        )
        provenance = ChapterProvenance.model_validate_json(companion_path.read_text("utf-8"))
        if metadata.id != snapshot.chapter_id or provenance.chapter_id != snapshot.chapter_id:
            raise ConflictError("Snapshot chapter ownership mismatch")
        return LoadedSnapshot(snapshot, metadata, normalize_text(document.body), provenance)

    def rename(self, root: Path, snapshot_id: str, name: str) -> Snapshot:
        """Update only the display name of one snapshot in the manifest."""

        manifest = self._load_manifest(root)
        raw = next(
            (item for item in manifest["snapshots"] if item.get("snapshotId") == snapshot_id),
            None,
        )
        if not raw:
            raise NotFoundError("Snapshot not found")
        raw["name"] = name
        snapshot = Snapshot.model_validate(raw)
        content = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        JournalStore(root, f"snapshot-rename-{snapshot_id}").execute(
            [_content_operation(root, SNAPSHOT_MANIFEST, content)]
        )
        return snapshot

    def list(self, root: Path) -> list[Snapshot]:
        """Return every validated snapshot manifest entry without loading bodies."""

        manifest = self._load_manifest(root)
        return [Snapshot.model_validate(item) for item in manifest["snapshots"]]

    def _load_manifest(self, root: Path) -> dict:
        path = PathGuard.resolve_relative(root, SNAPSHOT_MANIFEST)
        if not path.exists():
            return {"snapshots": []}
        try:
            manifest = json.loads(path.read_text("utf-8"))
            if not isinstance(manifest.get("snapshots"), list):
                raise ValueError("Invalid snapshots")
            for item in manifest["snapshots"]:
                Snapshot.model_validate(item)
            return manifest
        except (OSError, ValueError) as exc:
            raise ConflictError("Snapshot manifest is invalid") from exc


def _segment_hashes(body: str) -> list[str]:
    return [body_hash(segment) for segment in normalize_text(body).split("\n\n") if segment]


def _content_operation(root: Path, relative_path: str, content: str) -> JournalOperation:
    path = PathGuard.resolve_relative(root, relative_path)
    before_state = FileState.PRESENT if path.exists() else FileState.ABSENT
    return JournalOperation(
        op="update" if before_state == FileState.PRESENT else "create",
        path=relative_path,
        before_state=before_state,
        after_state=FileState.PRESENT,
        before_hash=file_hash(path) if before_state == FileState.PRESENT else None,
        after_content=content,
        after_hash=normalized_file_hash(content),
    )
