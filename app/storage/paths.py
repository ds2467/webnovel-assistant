"""Canonical authorization-root and Windows path containment checks."""

import os
from pathlib import Path
import stat

from app.models import AuthorizationError, WriteGrant


class PathGuard:
    """Resolve project-relative paths without allowing root escapes."""

    @staticmethod
    def resolve(root: Path, relative: str, grant: WriteGrant) -> Path:
        """Resolve a relative path after validating its grant and parents."""

        grant.assert_valid()
        canonical_root = root.expanduser().resolve(strict=False)
        grant_root = grant.root.expanduser().resolve(strict=False)
        if not PathGuard._same_path(canonical_root, grant_root):
            raise AuthorizationError("Operation root does not match its grant")
        return PathGuard.resolve_relative(canonical_root, relative)

    @staticmethod
    def resolve_relative(root: Path, relative: str) -> Path:
        """Resolve a path inside an already authorized root."""

        candidate_relative = Path(relative)
        if not relative or candidate_relative.is_absolute() or ".." in candidate_relative.parts:
            raise AuthorizationError("Path must be relative and cannot contain parent traversal")
        candidate = (root / candidate_relative).resolve(strict=False)
        if not PathGuard._contains(root, candidate):
            raise AuthorizationError("Path escapes the authorized root")
        PathGuard._reject_reparse_points(root, candidate)
        return candidate

    @staticmethod
    def _contains(root: Path, candidate: Path) -> bool:
        try:
            return os.path.commonpath([str(root), str(candidate)]) == str(root)
        except ValueError:
            return False

    @staticmethod
    def _same_path(first: Path, second: Path) -> bool:
        return os.path.normcase(str(first)) == os.path.normcase(str(second))

    @staticmethod
    def _reject_reparse_points(root: Path, candidate: Path) -> None:
        relative = candidate.relative_to(root)
        current = root
        for part in relative.parts:
            current = current / part
            if not current.exists() and not current.is_symlink():
                continue
            # st_file_attributes is Windows-only; on other platforms the
            # getattr default lets the is_symlink() check below stay in charge.
            attributes = getattr(current.lstat(), "st_file_attributes", 0)
            is_reparse = bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
            if current.is_symlink() or is_reparse:
                raise AuthorizationError("Symbolic links and reparse points are not allowed")
