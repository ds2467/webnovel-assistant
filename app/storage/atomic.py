"""Atomic file replacement with optimistic hash checks and fsync."""

import os
from pathlib import Path
import stat
import subprocess
import tempfile
from typing import Callable
from uuid import uuid4

from app.domain.text import file_hash, hash_bytes, normalize_text
from app.models import ConflictError, FileState


FaultPoint = Callable[[str], None]


class AtomicFileWriter:
    """Write complete files while the caller holds the transaction locks."""

    def __init__(self, fault_point: FaultPoint | None = None):
        self._fault_point = fault_point or (lambda point: None)

    def write_text(
        self,
        path: Path,
        content: str,
        before_state: FileState,
        before_hash: str | None,
    ) -> str:
        """Write normalized UTF-8/LF text and return its complete file hash."""

        data = normalize_text(content).encode("utf-8")
        return self.write_bytes(path, data, before_state, before_hash)

    def write_bytes(
        self,
        path: Path,
        data: bytes,
        before_state: FileState,
        before_hash: str | None,
    ) -> str:
        """Atomically replace one file after checking its state twice."""

        self._assert_before(path, before_state, before_hash)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._write_temporary(path, data)
        try:
            self._fault_point("temp_fsynced")
            self._assert_before(path, before_state, before_hash)
            self._fault_point("before_replace")
            os.replace(temporary, path)
            _fsync_directory(path.parent)
            self._fault_point("after_replace")
            self._verify_after(path, data)
            self._fault_point("after_verify")
            return hash_bytes(data)
        finally:
            if temporary.exists():
                temporary.unlink(missing_ok=True)

    def delete(self, path: Path, expected_hash: str) -> None:
        """Delete only the expected file version and flush its directory."""

        self._assert_before(path, FileState.PRESENT, expected_hash)
        self._fault_point("before_delete")
        path.unlink()
        _fsync_directory(path.parent)
        self._fault_point("after_delete")
        if path.exists():
            raise ConflictError("Deleted file is still present")

    def _assert_before(
        self,
        path: Path,
        expected_state: FileState,
        expected_hash: str | None,
    ) -> None:
        exists = path.is_file()
        if expected_state == FileState.ABSENT:
            if exists:
                raise ConflictError("Target unexpectedly exists")
            return
        if not exists or file_hash(path) != expected_hash:
            raise ConflictError("Target hash does not match the expected before-state")

    def _write_temporary(self, path: Path, data: bytes) -> Path:
        # A short staged name keeps the whole path under the Windows limit: the
        # staging name used to repeat the target file name, which overflowed
        # MAX_PATH for deeply nested evidence (quarantine folders, backups).
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=".write-",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        return temporary

    def _verify_after(self, path: Path, data: bytes) -> None:
        if not path.is_file() or file_hash(path) != hash_bytes(data):
            raise ConflictError("Written file failed its after-hash verification")


def _fsync_directory(directory: Path) -> None:
    """Best-effort directory metadata flush; file fsync remains mandatory."""

    try:
        descriptor = os.open(str(directory), os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except OSError:
        if os.name != "nt":
            raise


def _hidden_console_flags() -> int:
    """Windows flag that keeps console child processes from flashing a black window.

    The packaged desktop app runs without a console; spawning ``icacls`` without
    this flag makes Windows allocate a fresh console window for the child, which
    briefly appears and disappears on every private-file write (e.g. every
    session refresh triggered by switching modules).
    """

    if os.name != "nt":
        return 0
    return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def harden_private_file(path: Path) -> None:
    """Best-effort restrict a secret-bearing file to the current OS user."""

    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    if os.name == "nt":
        try:
            subprocess.run(
                [
                    "icacls", str(path), "/inheritance:r", "/grant:r",
                    f"{os.environ.get('USERNAME', '*SID')}:(F)",
                ],
                check=False, capture_output=True, timeout=10,
                creationflags=_hidden_console_flags(),
            )
        except (OSError, subprocess.SubprocessError):
            pass


def atomic_write_text(
    path: Path, content: str, error_message: str, *, private: bool = False
) -> None:
    """Write UTF-8 text via a unique sibling temp file and atomic replace.

    Unique temp names keep two concurrent writers from clobbering each other's
    staging file; failed attempts clean up after themselves. ``private=True``
    restricts permissions on both the staged temp file and the final file.
    """

    temp: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f".{path.name}.{os.getpid()}.{uuid4().hex}.tmp")
        temp.write_text(content, "utf-8")
        if private:
            harden_private_file(temp)
        os.replace(temp, path)
        temp = None
        if private:
            harden_private_file(path)
    except OSError as exc:
        raise ConflictError(error_message) from exc
    finally:
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
