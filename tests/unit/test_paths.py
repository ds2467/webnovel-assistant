from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.models import GrantKind, WriteGrant
from app.storage.paths import AuthorizationError, PathGuard


def make_grant(root: Path, one_time: bool = False) -> WriteGrant:
    return WriteGrant(
        token="test-grant",
        kind=GrantKind.PROJECT,
        root=root,
        created_at=datetime.now(timezone.utc),
        one_time=one_time,
    )


def test_resolve_valid_relative_path_returns_path(tmp_path: Path):
    grant = make_grant(tmp_path)

    result = PathGuard.resolve(tmp_path, "05-正文/卷一/第01章.md", grant)

    assert result == tmp_path.resolve() / "05-正文" / "卷一" / "第01章.md"


def test_resolve_parent_traversal_raises_authorization_error(tmp_path: Path):
    with pytest.raises(AuthorizationError):
        PathGuard.resolve(tmp_path, "../outside.md", make_grant(tmp_path))


def test_resolve_absolute_path_raises_authorization_error(tmp_path: Path):
    with pytest.raises(AuthorizationError):
        PathGuard.resolve(tmp_path, str(tmp_path / "absolute.md"), make_grant(tmp_path))


def test_resolve_symlink_escape_raises_authorization_error(tmp_path: Path):
    outside = tmp_path.parent / "outside"
    outside.mkdir(exist_ok=True)
    link = tmp_path / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlink is unavailable: {exc}")

    with pytest.raises(AuthorizationError):
        PathGuard.resolve(tmp_path, "linked/chapter.md", make_grant(tmp_path))


def test_consume_one_time_grant_second_use_raises_authorization_error(tmp_path: Path):
    grant = make_grant(tmp_path, one_time=True)
    grant.consume()

    with pytest.raises(AuthorizationError):
        grant.consume()
