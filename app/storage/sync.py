"""Device-local sync state (``.sync/``) and remote per-chapter sync files (B3)."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from uuid import UUID

from app.contracts.chapter import ChapterMetadata
from app.contracts.sync import SyncChapterEnvelope, SyncDocument
from app.domain.text import (
    body_hash,
    normalize_text,
    normalized_file_hash,
    split_frontmatter,
)
from app.models import ConflictError
from app.storage.atomic import atomic_write_text


#: Local, per-device sync bookkeeping. Excluded from backups and never synced.
SYNC_DIR = ".sync"
SYNC_STATE_NAME = "state.json"
SYNC_BASE_DIR = "base"
REMOTE_CHAPTERS_DIR = "chapters"
_PROJECT_SYNC_FOLDER = "拾墨云同步"
_REMOTE_FILE = re.compile(r"^c-[0-9]+\.json$")


def state_path(root: Path) -> Path:
    return root / SYNC_DIR / SYNC_STATE_NAME


def base_path(root: Path, chapter_id: str) -> Path:
    return root / SYNC_DIR / SYNC_BASE_DIR / f"{chapter_id}.md"


def project_sync_root(directory: str, project_id: UUID) -> Path:
    """Per-project folder inside the user's cloud-drive sync directory."""

    return (
        Path(directory).expanduser().resolve(strict=False)
        / _PROJECT_SYNC_FOLDER
        / str(project_id)
    )


def chapters_dir(project_root: Path) -> Path:
    return project_root / REMOTE_CHAPTERS_DIR


def envelope_path(chapters_root: Path, chapter_id: str) -> Path:
    return chapters_root / f"{chapter_id}.json"


@dataclass(frozen=True)
class RemoteChapter:
    """Validated remote chapter: envelope plus parsed canonical Markdown."""

    envelope: SyncChapterEnvelope
    metadata: ChapterMetadata
    body: str
    markdown: str


class SyncStateRepository:
    """Load/save the device-local sync state and base copies."""

    def load(self, root: Path) -> SyncDocument:
        path = state_path(root)
        if not path.is_file():
            return SyncDocument()
        try:
            payload = json.loads(path.read_text("utf-8"))
            return SyncDocument.model_validate(payload)
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("同步状态文件无效，请备份后删除 .sync/state.json 重新同步") from exc

    def save(self, root: Path, document: SyncDocument) -> None:
        payload = json.dumps(
            document.model_dump(mode="json", by_alias=True),
            ensure_ascii=False,
            indent=2,
        )
        atomic_write_text(
            state_path(root), payload + "\n", "同步状态写入失败"
        )

    def read_base(self, root: Path, chapter_id: str) -> str | None:
        path = base_path(root, chapter_id)
        try:
            if not path.is_file():
                return None
            return path.read_text("utf-8")
        except (OSError, UnicodeError):
            return None

    def write_base(self, root: Path, chapter_id: str, markdown: str) -> None:
        atomic_write_text(
            base_path(root, chapter_id),
            normalize_text(markdown),
            "同步基准写入失败",
        )


def list_remote_chapter_ids(chapters_root: Path) -> list[str]:
    if not chapters_root.is_dir():
        return []
    return sorted(
        path.stem
        for path in chapters_root.iterdir()
        if path.is_file() and _REMOTE_FILE.match(path.name)
    )


def write_envelope(chapters_root: Path, envelope: SyncChapterEnvelope) -> None:
    payload = json.dumps(
        envelope.model_dump(mode="json", by_alias=True),
        ensure_ascii=False,
        indent=2,
    )
    if not chapters_root.is_dir():
        chapters_root.mkdir(parents=True, exist_ok=True)
    atomic_write_text(
        envelope_path(chapters_root, envelope.chapter_id),
        payload + "\n",
        "云同步章节文件写入失败",
    )


def read_envelope(
    chapters_root: Path, project_id: UUID, chapter_id: str
) -> RemoteChapter | None:
    """Read and fully verify one remote chapter file; ``None`` when absent.

    Raises ``ValueError`` when the file exists but is corrupt, belongs to
    another project/chapter, or fails its checksum.
    """

    path = envelope_path(chapters_root, chapter_id)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text("utf-8"))
        envelope = SyncChapterEnvelope.model_validate(payload)
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError("同步文件无法解析") from exc
    if envelope.project_id != project_id:
        raise ValueError("同步文件属于其他作品")
    if envelope.chapter_id != chapter_id:
        raise ValueError("同步文件章节 ID 不匹配")
    if normalized_file_hash(envelope.markdown) != envelope.file_hash:
        raise ValueError("同步文件哈希校验失败")
    try:
        document = split_frontmatter(envelope.markdown)
        metadata = ChapterMetadata.model_validate(document.metadata)
    except ValueError as exc:
        raise ValueError("同步文件正文结构无效") from exc
    if metadata.id != chapter_id:
        raise ValueError("同步文件章节 ID 不一致")
    if body_hash(document.body) != envelope.content_hash:
        raise ValueError("同步文件正文哈希校验失败")
    return RemoteChapter(
        envelope=envelope,
        metadata=metadata,
        body=normalize_text(document.body),
        markdown=normalize_text(envelope.markdown),
    )
