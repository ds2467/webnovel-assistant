"""Authoritative Markdown and JSON repositories."""

import json
import os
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
    BackupSettings,
    CURRENT_SCHEMA_VERSION,
    ChapterMetadata,
    ChapterProvenance,
    ChapterRecord,
    ConflictError,
    FileState,
    JournalOperation,
    NotFoundError,
    Platform,
    ProjectConfig,
)
from app.storage.atomic import AtomicFileWriter
from app.storage.paths import PathGuard


# S1 setting-domain paths. 圣经.md is the single source of truth; everything
# below DERIVATIVE_PATHS is read-only and rebuilt in the same journal transaction.
BIBLE_PATH = "圣经.md"
BIBLE_DOC_PATH = "bible.md"
WORLDVIEW_PATH = "01-设定/01-世界观.md"
STORYLINE_PATH = "01-设定/02-故事线.md"
ENDING_PATH = "01-设定/03-结局.md"
CHARACTER_LIBRARY_PATH = "02-人物/01-人物库.md"
RELATIONSHIP_PATH = "02-人物/02-关系.md"
TIMELINE_PATH = "03-时间线/01-时间线.md"
RULES_PATH = "04-铁律.md"
NAME_DICT_PATH = "12-索引/name-dict.json"

# S1 outline & chapter-card paths (#5). outline.md is the single authoritative
# outline document; each chapter card lives at cards/{chapterId}.md.
OUTLINE_PATH = "08-大纲/outline.md"
OUTLINE_CARDS_DIR = "08-大纲/cards"
EMERGENCE_PATH = "09-涌现/涌现状态.json"

DERIVATIVE_PATHS = {
    "worldview": WORLDVIEW_PATH,
    "storyline": STORYLINE_PATH,
    "ending": ENDING_PATH,
    "character": CHARACTER_LIBRARY_PATH,
    "relationship": RELATIONSHIP_PATH,
    "timeline": TIMELINE_PATH,
    "rule": RULES_PATH,
    "bible": BIBLE_DOC_PATH,
}


PROJECT_DIRECTORIES = (
    "01-设定",
    "02-人物",
    "03-时间线",
    "05-正文",
    "06-审稿",
    "07-收章",
    "08-大纲",
    "08-大纲/cards",
    "09-涌现",
    "08-素材",
    "09-伏笔",
    "10-版本/snapshots",
    "11-提示词",
    "12-索引",
    "13-投稿",
    ".recovery",
    "export",
)

CHAPTERS_DIR = "05-正文"


def chapter_relative_path(volume: str, order: int) -> str:
    """Canonical on-disk path derived from a chapter's volume and order."""

    return f"{CHAPTERS_DIR}/{volume}/第{order:02d}章.md"


class ProjectRegistry:
    """Persist only user-selected roots; project.json remains authoritative."""

    def __init__(self, path: Path):
        self._path = path

    def load_roots(self) -> list[Path]:
        """Read known roots from the rebuildable discovery cache."""

        try:
            payload = json.loads(self._path.read_text("utf-8"))
            roots = payload["roots"]
            if not isinstance(roots, list):
                return []
            return [Path(value) for value in roots if isinstance(value, str) and Path(value).is_absolute()]
        except (FileNotFoundError, OSError, ValueError, KeyError, TypeError):
            return []

    def remember(self, root: Path) -> None:
        """Atomically add one canonical root to the discovery cache."""

        roots = self.load_roots()
        canonical = root.expanduser().resolve(strict=False)
        if canonical not in roots:
            roots.append(canonical)
            self._save_roots(roots)

    def forget(self, root: Path) -> None:
        """Drop one canonical root from the discovery cache (project removed from shelf)."""

        roots = self.load_roots()
        canonical = root.expanduser().resolve(strict=False)
        remaining = [
            item for item in roots
            if item.expanduser().resolve(strict=False) != canonical
        ]
        if len(remaining) != len(roots):
            self._save_roots(remaining)

    def _save_roots(self, roots: list[Path]) -> None:
        content = json.dumps({"roots": [str(item) for item in roots]}, ensure_ascii=False, indent=2) + "\n"
        before_state = FileState.PRESENT if self._path.is_file() else FileState.ABSENT
        before_hash = file_hash(self._path) if before_state == FileState.PRESENT else None
        AtomicFileWriter().write_text(self._path, content, before_state, before_hash)


class ProjectRepository:
    """Create or reopen a project without changing its immutable UUID."""

    def create_or_load(self, root: Path, name: str, platform: Platform) -> ProjectConfig:
        root = root.expanduser().resolve(strict=False)
        project_path = root / "project.json"
        if project_path.exists():
            return self.load(root)
        if root.exists() and not root.is_dir():
            raise ConflictError("Project root is not a directory")

        root.mkdir(parents=True, exist_ok=True)
        for directory in PROJECT_DIRECTORIES:
            (root / directory).mkdir(parents=True, exist_ok=True)
        config = ProjectConfig(
            project_id=uuid4(),
            name=name,
            platform=platform,
            created_at=_utc_now(),
            schema_version=CURRENT_SCHEMA_VERSION,
            paths={"chapters": "05-正文", "recovery": ".recovery"},
        )
        _write_new_json(project_path, config.model_dump(mode="json", by_alias=True))
        return config

    def load(self, root: Path) -> ProjectConfig:
        """Load and validate the only authoritative project configuration."""

        project_path = root.expanduser().resolve(strict=False) / "project.json"
        if project_path.is_symlink():
            raise ConflictError("Project configuration cannot be a symbolic link")
        try:
            config = ProjectConfig.model_validate_json(project_path.read_text("utf-8"))
        except FileNotFoundError as exc:
            raise ConflictError("Project configuration is missing") from exc
        except ValueError as exc:
            raise ConflictError("Project configuration is invalid") from exc
        if config.schema_version > CURRENT_SCHEMA_VERSION:
            raise ConflictError("Project schema requires a newer application")
        return config

    def ensure_layout(self, root: Path) -> None:
        """Create any missing project directories (idempotent) for legacy projects."""

        root = root.expanduser().resolve(strict=False)
        for directory in PROJECT_DIRECTORIES:
            (root / directory).mkdir(parents=True, exist_ok=True)

    def save_backup_settings(
        self, root: Path, grant, settings: BackupSettings
    ) -> ProjectConfig:
        """Persist the last successful backup summary inside project.json."""

        root = root.expanduser().resolve(strict=False)
        config = self.load(root)
        updated = config.model_copy(update={"backup": settings})
        path = PathGuard.resolve(root, "project.json", grant)
        payload = (
            json.dumps(updated.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2)
            + "\n"
        )
        AtomicFileWriter().write_text(
            path, payload, FileState.PRESENT, file_hash(path)
        )
        return updated

    def save_cloud_sync_settings(self, root: Path, grant, settings) -> ProjectConfig:
        """Persist cloud-sync folder and last-sync marker inside project.json."""

        root = root.expanduser().resolve(strict=False)
        config = self.load(root)
        updated = config.model_copy(update={"cloud_sync": settings})
        path = PathGuard.resolve(root, "project.json", grant)
        payload = (
            json.dumps(updated.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2)
            + "\n"
        )
        AtomicFileWriter().write_text(
            path, payload, FileState.PRESENT, file_hash(path)
        )
        return updated

    def save_fields(self, root: Path, fields: dict) -> ProjectConfig:
        """Persist validated metadata fields inside project.json atomically."""

        root = root.expanduser().resolve(strict=False)
        config = self.load(root)
        updated = config.model_copy(update=fields)
        path = root / "project.json"
        payload = (
            json.dumps(updated.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2)
            + "\n"
        )
        AtomicFileWriter().write_text(
            path, payload, FileState.PRESENT, file_hash(path)
        )
        return updated

    def save_name(self, root: Path, name: str) -> ProjectConfig:
        """Persist a new display name inside project.json (root folder unchanged)."""

        return self.save_fields(root, {"name": name})


def _write_new_json(path: Path, value: dict) -> None:
    """Create a new JSON file durably without overwriting an existing file."""

    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


def _utc_now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)


class ChapterRepository:
    """Read chapters and build transaction operations without direct writes."""

    def create_record(self, root: Path, title: str, volume: str) -> ChapterRecord:
        """Build a stable-ID chapter with the next free volume-local order."""

        _validate_volume(volume)
        root = root.expanduser().resolve(strict=False)
        chapters = [chapter for chapter in self.list(root) if chapter.metadata.volume == volume]
        order = max((chapter.metadata.order for chapter in chapters), default=0) + 1
        # A stray or legacy file may already occupy the computed name (for
        # example a chapter moved to another volume whose file still lives
        # under this folder). Never hand out a path that is already taken.
        while (root / chapter_relative_path(volume, order)).exists():
            order += 1
        chapter_id = f"c-{uuid4().int}"
        metadata = ChapterMetadata(
            id=chapter_id,
            title=title,
            volume=volume,
            order=order,
            content_hash=body_hash(""),
            updated_at=_utc_now(),
        )
        relative_path = chapter_relative_path(volume, order)
        markdown = serialize_markdown(metadata.model_dump(mode="json", by_alias=True), "")
        return ChapterRecord(
            metadata=metadata,
            body="",
            relative_path=relative_path,
            file_hash=normalized_file_hash(markdown),
        )

    def get(self, root: Path, chapter_id: str) -> ChapterRecord:
        """Resolve a stable chapter ID by scanning authoritative frontmatter."""

        for chapter in self.list(root):
            if chapter.metadata.id == chapter_id:
                return chapter
        raise NotFoundError("Chapter not found")

    def list(self, root: Path) -> list[ChapterRecord]:
        """Read all chapter files and reject duplicate stable IDs."""

        chapters = []
        seen_ids = set()
        chapter_root = root / "05-正文"
        if not chapter_root.exists():
            return []
        for path in chapter_root.rglob("*.md"):
            relative = path.relative_to(root).as_posix()
            PathGuard.resolve_relative(root, relative)
            chapter = self.read(root, relative)
            if chapter.metadata.id in seen_ids:
                raise ConflictError("Duplicate chapter ID detected")
            seen_ids.add(chapter.metadata.id)
            chapters.append(chapter)
        volume_order = _volume_order(root)
        positions = {name: index for index, name in enumerate(volume_order)}

        def sort_key(item: ChapterRecord):
            name = item.metadata.volume
            if name in positions:
                return (0, positions[name], item.metadata.order, item.metadata.id)
            return (1, name, item.metadata.order, item.metadata.id)

        return sorted(chapters, key=sort_key)

    def operation_for(self, root: Path, chapter: ChapterRecord) -> JournalOperation:
        """Build a create/update operation with complete normalized after content."""

        path = PathGuard.resolve_relative(root, chapter.relative_path)
        before_state = FileState.PRESENT if path.is_file() else FileState.ABSENT
        before_hash = file_hash(path) if before_state == FileState.PRESENT else None
        markdown = serialize_markdown(chapter.metadata.model_dump(mode="json", by_alias=True), chapter.body)
        return JournalOperation(
            op="update" if before_state == FileState.PRESENT else "create",
            path=chapter.relative_path,
            before_state=before_state,
            after_state=FileState.PRESENT,
            before_hash=before_hash,
            after_content=markdown,
            after_hash=normalized_file_hash(markdown),
        )

    def read(self, root: Path, relative_path: str) -> ChapterRecord:
        """Read and validate one chapter file by project-relative path."""

        path = PathGuard.resolve_relative(root, relative_path)
        try:
            raw = path.read_text("utf-8")
            document = split_frontmatter(raw)
            metadata = ChapterMetadata.model_validate(document.metadata)
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("Chapter file is invalid") from exc
        return ChapterRecord(
            metadata=metadata,
            body=normalize_text(document.body),
            relative_path=relative_path,
            file_hash=file_hash(path),
        )


class ProvenanceRepository:
    """Read and prepare the single authoritative AI provenance JSON file."""

    relative_path = "12-索引/ai-provenance.json"

    def get(self, root: Path, chapter_id: str) -> ChapterProvenance:
        document = self._load(root)
        if chapter_id not in document["chapters"]:
            return ChapterProvenance(chapter_id=chapter_id, updated_at=_utc_now())
        return ChapterProvenance.model_validate(document["chapters"][chapter_id])

    def operation_for(self, root: Path, value: ChapterProvenance) -> JournalOperation:
        """Build a serialized whole-file update for the changed chapter entry."""

        document = self._load(root)
        document["chapters"][value.chapter_id] = value.model_dump(mode="json", by_alias=True)
        return self._operation_for_document(root, document)

    def delete_operation_for(self, root: Path, chapter_id: str) -> JournalOperation | None:
        """Remove one chapter entry, or return None when nothing is indexed."""

        document = self._load(root)
        if chapter_id not in document["chapters"]:
            return None
        del document["chapters"][chapter_id]
        return self._operation_for_document(root, document)

    def _operation_for_document(self, root: Path, document: dict) -> JournalOperation:
        after_content = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
        path = PathGuard.resolve_relative(root, self.relative_path)
        before_state = FileState.PRESENT if path.is_file() else FileState.ABSENT
        return JournalOperation(
            op="update" if before_state == FileState.PRESENT else "create",
            path=self.relative_path,
            before_state=before_state,
            after_state=FileState.PRESENT,
            before_hash=file_hash(path) if before_state == FileState.PRESENT else None,
            after_content=after_content,
            after_hash=normalized_file_hash(after_content),
        )

    def _load(self, root: Path) -> dict:
        path = PathGuard.resolve_relative(root, self.relative_path)
        if not path.exists():
            return {"chapters": {}}
        try:
            document = json.loads(path.read_text("utf-8"))
            if not isinstance(document, dict) or not isinstance(document.get("chapters"), dict):
                raise ValueError("Invalid provenance root")
            for value in document["chapters"].values():
                ChapterProvenance.model_validate(value)
            return document
        except (OSError, ValueError) as exc:
            raise ConflictError("AI provenance file is invalid") from exc


def _validate_volume(volume: str) -> None:
    if volume in (".", "..") or any(character in volume for character in '\\/:*?"<>|'):
        raise ValueError("Volume contains invalid path characters")


def _volume_order(root: Path) -> list[str]:
    """Read the persisted display order without failing on legacy projects."""

    path = root.expanduser().resolve(strict=False) / "project.json"
    try:
        payload = json.loads(path.read_text("utf-8"))
        order = payload.get("volumeOrder") if isinstance(payload, dict) else None
        if isinstance(order, list):
            return [item for item in order if isinstance(item, str) and item.strip()]
    except (OSError, ValueError, TypeError):
        pass
    return []
