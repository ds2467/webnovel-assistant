"""App-level storage for the standalone creative idea scratchpad.

The scratchpad lives under the user's local app data (never inside a project
root and never registered on the project shelf). It is a single editable JSON
document holding the free-form idea, working title/synopsis, outline and light
setting entries so creative tools can work without opening a book.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from app.storage.atomic import atomic_write_text
from app.models import AuthenticationError, ConflictError, CreativeStudioDocument, CreativeStudioDraft
from app.storage.local_library import LIBRARY_DIR_NAME, default_app_data_dir
from app.user_context import get_current_user_id

CREATIVE_STUDIO_FILE_NAME = "creative-studio.json"


class CreativeStudioStore:
    def __init__(self, root: Path | None = None, per_user: bool = False):
        self._base_root = Path(root) if root is not None else default_app_data_dir()
        self._per_user = per_user

    @property
    def root(self) -> Path:
        if self._per_user:
            user_id = get_current_user_id()
            if not user_id:
                raise AuthenticationError("请先登录")
            return self._base_root / "users" / user_id
        return self._base_root

    @property
    def path(self) -> Path:
        return self.root / LIBRARY_DIR_NAME / CREATIVE_STUDIO_FILE_NAME

    def get(self) -> CreativeStudioDocument:
        path = self.path
        if not path.exists():
            return CreativeStudioDocument()
        try:
            return CreativeStudioDocument.model_validate_json(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("灵感草稿文件损坏，请备份后修复或删除重试") from exc

    def save(self, draft: CreativeStudioDraft) -> CreativeStudioDocument:
        document = CreativeStudioDocument(
            **draft.model_dump(),
            updated_at=datetime.now(timezone.utc),
        )
        atomic_write_text(
            self.path,
            json.dumps(
                document.model_dump(mode="json", by_alias=True),
                ensure_ascii=False,
                indent=2,
            ) + "\n",
            "灵感草稿写入失败",
        )
        return document