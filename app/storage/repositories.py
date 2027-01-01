"""Authoritative Markdown and JSON repositories."""

import json
import os
from pathlib import Path
import threading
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
from app.storage.file_operations import UNSET_EXPECTED_HASH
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
MEMORY_PATH = "13-记忆/记忆账本.json"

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
    "13-记忆",
    ".recovery",
    ".sync",
    "export",
)

CHAPTERS_DIR = "05-正文"


def chapter_relative_path(volume: str, order: int) -> str:
    """Canonical on-disk path derived from a chapter's volume and order."""

    return f"{CHAPTERS_DIR}/{volume}/第{order:02d}章.md"


class ProjectRegistry:
    """Persist registered project roots and their owning account id."""

    def __init__(self, path: Path):
        self._path = path

    def load_entries(self) -> list[tuple[Path, str | None]]:
        """Read known roots plus owner ids, accepting the legacy roots-only format."""

        try:
            payload = json.loads(self._path.read_text("utf-8"))
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise ConflictError("作品登记文件不可读，请检查文件权限") from exc
        except ValueError as exc:
            raise ConflictError("作品登记文件损坏，请修复后再继续") from exc
        entries: list[tuple[Path, str | None]] = []
        projects = payload.get("projects") if isinstance(payload, dict) else None
        if isinstance(projects, list):
            for item in projects:
                if not isinstance(item, dict):
                    continue
                value = item.get("root")
                owner = item.get("ownerId")
                if isinstance(value, str) and Path(value).is_absolute():
                    entries.append((Path(value), owner if isinstance(owner, str) and owner else None))
            return entries
        roots = payload.get("roots") if isinstance(payload, dict) else None
        if isinstance(roots, list):
            for value in roots:
                if isinstance(value, str) and Path(value).is_absolute():
                    entries.append((Path(value), None))
        return entries

    def load_roots(self) -> list[Path]:
        """Read known roots from the rebuildable discovery cache."""

        return [root for root, _ in self.load_entries()]

    def entry_for(self, root: Path) -> tuple[bool, str | None]:
        canonical = root.expanduser().resolve(strict=False)
        for existing, owner in self.load_entries():
            if existing.expanduser().resolve(strict=False) == canonical:
                return True, owner
        return False, None

    def remember(self, root: Path, owner_id: str | None = None) -> None:
        """Atomically add one canonical root and optionally bind its owner."""

        entries = self.load_entries()
        canonical = root.expanduser().resolve(strict=False)
        for index, (existing, owner) in enumerate(entries):
            if existing.expanduser().resolve(strict=False) != canonical:
                continue
            if owner_id is not None:
                if owner is not None and owner != owner_id:
                    raise ConflictError("书库目录已归属其他账号")
                if owner is None:
                    entries[index] = (existing, owner_id)
                    self._save_entries(entries)
            return
        entries.append((canonical, owner_id))
        self._save_entries(entries)

    def forget(self, root: Path) -> None:
        """Drop one canonical root from the discovery cache (project removed from shelf)."""

        entries = self.load_entries()
        canonical = root.expanduser().resolve(strict=False)
        remaining = [
            (item, owner)
            for item, owner in entries
            if item.expanduser().resolve(strict=False) != canonical
        ]
        if len(remaining) != len(entries):
            self._save_entries(remaining)

    def assign_unowned(self, owner_id: str) -> int:
        """Bind every legacy unowned registration to the initial administrator."""

        entries = self.load_entries()
        changed = 0
        updated: list[tuple[Path, str | None]] = []
        for root, owner in entries:
            if owner is None:
                updated.append((root, owner_id))
                changed += 1
            else:
                updated.append((root, owner))
        if changed:
            self._save_entries(updated)
        return changed

    def _save_entries(self, entries: list[tuple[Path, str | None]]) -> None:
        projects = [{"root": str(root), "ownerId": owner} for root, owner in entries]
        content = json.dumps(
            {"projects": projects}, ensure_ascii=False, indent=2
        ) + "\n"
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

    # Discovery cache: canonical root -> {chapter_id: relative_path}. It only
    # holds locations, never bodies. ``get`` validates every hit against the
    # file's frontmatter id and falls back to a full scan on any mismatch, so
    # external renames/moves self-heal on the next lookup.
    _cache_lock = threading.RLock()
    _path_index: dict[str, dict[str, str]] = {}
    _path_index_limit = 512

    @staticmethod
    def _cache_key(root: Path) -> str:
        return os.path.normcase(str(root.expanduser().resolve(strict=False)))

    @classmethod
    def _remember_paths(cls, root: Path, mapping: dict[str, str]) -> None:
        key = cls._cache_key(root)
        with cls._cache_lock:
            cls._path_index[key] = mapping
            while len(cls._path_index) > cls._path_index_limit:
                cls._path_index.pop(next(iter(cls._path_index)), None)

    @classmethod
    def remember(cls, root: Path, chapter_id: str, relative_path: str) -> None:
        """Record where a freshly written chapter lives so lookups stay O(1)."""

        key = cls._cache_key(root)
        with cls._cache_lock:
            cls._path_index.setdefault(key, {})[chapter_id] = relative_path

    @classmethod
    def forget(cls, root: Path, chapter_id: str) -> None:
        """Drop a chapter from the discovery cache after deletion."""

        key = cls._cache_key(root)
        with cls._cache_lock:
            index = cls._path_index.get(key)
            if index is not None:
                index.pop(chapter_id, None)

    @classmethod
    def _indexed_path(cls, root: Path, chapter_id: str) -> str | None:
        key = cls._cache_key(root)
        with cls._cache_lock:
            return cls._path_index.get(key, {}).get(chapter_id)

    def create_record(
        self,
        root: Path,
        title: str,
        volume: str,
        reserved_paths: set[str] | None = None,
    ) -> ChapterRecord:
        """Build a stable-ID chapter with the next free volume-local order."""

        _validate_volume(volume)
        reserved = reserved_paths or set()
        root = root.expanduser().resolve(strict=False)
        chapters = [chapter for chapter in self.list(root) if chapter.metadata.volume == volume]
        order = max((chapter.metadata.order for chapter in chapters), default=0) + 1
        # A stray or legacy file may already occupy the computed name (for
        # example a chapter moved to another volume whose file still lives
        # under this folder). Never hand out a path that is already taken.
        while (root / chapter_relative_path(volume, order)).exists() or (
            chapter_relative_path(volume, order) in reserved
        ):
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
        """Resolve a stable chapter ID through the path cache, else full scan."""

        cached = self._indexed_path(root, chapter_id)
        if cached:
            try:
                path = PathGuard.resolve_relative(root, cached)
                if path.is_file():
                    chapter = self.read(root, cached)
                    if chapter.metadata.id == chapter_id:
                        return chapter
            except (ConflictError, NotFoundError, OSError):
                pass
            # Cache entry is stale (external move/edit); fall back to a scan.
        for chapter in self.list(root):
            if chapter.metadata.id == chapter_id:
                return chapter
        raise NotFoundError("Chapter not found")

    def count(self, root: Path) -> int:
        """Count chapter files without parsing them (status panels only)."""

        chapter_root = root / "05-正文"
        if not chapter_root.exists():
            return 0
        return sum(1 for _ in chapter_root.rglob("*.md"))

    def list(self, root: Path) -> list[ChapterRecord]:
        """Read all chapter files and reject duplicate stable IDs."""

        chapters = []
        seen_ids = set()
        mapping: dict[str, str] = {}
        chapter_root = root / "05-正文"
        if not chapter_root.exists():
            self._remember_paths(root, mapping)
            return []
        for path in chapter_root.rglob("*.md"):
            relative = path.relative_to(root).as_posix()
            PathGuard.resolve_relative(root, relative)
            chapter = self.read(root, relative)
            if chapter.metadata.id in seen_ids:
                raise ConflictError("Duplicate chapter ID detected")
            seen_ids.add(chapter.metadata.id)
            mapping[chapter.metadata.id] = relative
            chapters.append(chapter)
        self._remember_paths(root, mapping)
        volume_order = _volume_order(root)
        positions = {name: index for index, name in enumerate(volume_order)}

        def sort_key(item: ChapterRecord):
            name = item.metadata.volume
            if name in positions:
                return (0, positions[name], item.metadata.order, item.metadata.id)
            return (1, name, item.metadata.order, item.metadata.id)

        return sorted(chapters, key=sort_key)

    def operation_for(
        self,
        root: Path,
        chapter: ChapterRecord,
        expected_before_hash: str | None | object = UNSET_EXPECTED_HASH,
    ) -> JournalOperation:
        """Build a create/update operation with complete normalized after content.

        ``expected_before_hash`` pins the read-time baseline (``None`` = file
        must still be absent), matching ``content_operation`` semantics.
        """

        path = PathGuard.resolve_relative(root, chapter.relative_path)
        if expected_before_hash is UNSET_EXPECTED_HASH:
            before_state = FileState.PRESENT if path.is_file() else FileState.ABSENT
            before_hash = file_hash(path) if before_state == FileState.PRESENT else None
        elif expected_before_hash is None:
            before_state = FileState.ABSENT
            before_hash = None
        else:
            before_state = FileState.PRESENT
            before_hash = expected_before_hash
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

        return self.operation_for_many(root, [value])

    def operation_for_many(
        self, root: Path, values: list[ChapterProvenance]
    ) -> JournalOperation:
        """Build one whole-file update for a batch of chapter entries."""

        document = self._load(root)
        for value in values:
            document["chapters"][value.chapter_id] = value.model_dump(
                mode="json", by_alias=True
            )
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
