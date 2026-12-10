"""Deterministic project, journal, and file locking."""

from contextlib import ExitStack, contextmanager
import hashlib
from pathlib import Path

from filelock import FileLock


LOCK_TIMEOUT_SECONDS = 30


class LockManager:
    """Serialize writers in application/project/journal/file order."""

    def __init__(self, root: Path):
        self._lock_root = root / ".recovery" / "locks"
        self._lock_root.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def transaction(self, paths: list[Path]):
        """Hold the project and sorted file locks for one transaction."""

        with self._lock("project"):
            with self._lock("journal"):
                with ExitStack() as stack:
                    for path in sorted(set(paths), key=lambda item: str(item).lower()):
                        stack.enter_context(self._file_lock(path))
                    yield

    def _file_lock(self, path: Path):
        normalized = str(path.resolve(strict=False)).lower()
        lock_name = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        return self._lock(f"file-{lock_name}")

    def _lock(self, name: str):
        return FileLock(self._lock_root / f"{name}.lock", timeout=LOCK_TIMEOUT_SECONDS)
