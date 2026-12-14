"""Persistence for the cold-start ignore list.

Ignored names are a lightweight author preference, kept as a plain JSON file
under the project root and committed through the journal like other files.
"""

import json
from pathlib import Path

from app.models import ConflictError
from app.storage.file_operations import content_operation
from app.storage.paths import PathGuard


COLD_START_IGNORED_PATH = "12-索引/cold-start-ignored.json"


class ColdStartIgnoredRepository:
    """Read the dismissed-name list and build its journal write operation."""

    def read(self, root: Path) -> set[str]:
        path = PathGuard.resolve_relative(root, COLD_START_IGNORED_PATH)
        if not path.exists():
            return set()
        try:
            payload = json.loads(path.read_text("utf-8"))
            names = payload["names"]
            if not isinstance(names, list) or not all(isinstance(item, str) for item in names):
                raise ValueError("Invalid ignored names list")
            return set(names)
        except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
            raise ConflictError("Cold-start ignore list is invalid") from exc

    def operation_for(self, root: Path, names: set[str]) -> object:
        """Build the full-file write operation for the dismissed-name list."""

        document = {"names": sorted(names)}
        content = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
        return content_operation(root, COLD_START_IGNORED_PATH, content)
