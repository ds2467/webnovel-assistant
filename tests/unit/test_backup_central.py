"""Central database online backup/restore helper tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.backup_central import backup_central_db, restore_central_db
from app.storage.central_db import CentralDB


def _seed(data_dir: Path, marker: str = "alice") -> None:
    db = CentralDB(data_dir / "central.db")
    with db.write() as conn:
        conn.execute(
            """INSERT INTO users
               (id, username, display_name, password_hash, role, status,
                must_change_password, signup_source, created_at)
               VALUES (?, ?, ?, 'hash', 'user', 'active', 0, 'admin', '2026-12-24T00:00:00+00:00')""",
            (f"u-{marker}", marker, marker),
        )


def _usernames(db_path: Path) -> list[str]:
    conn = sqlite3.connect(str(db_path))
    try:
        return [row[0] for row in conn.execute("SELECT username FROM users ORDER BY username")]
    finally:
        conn.close()


def test_backup_creates_consistent_copy_and_prunes(tmp_path: Path) -> None:
    data_dir = tmp_path / "central"
    _seed(data_dir)
    out_dir = tmp_path / "backups"

    first = backup_central_db(data_dir, out_dir=out_dir, keep=1)
    assert first.exists()
    assert _usernames(first) == ["alice"]

    second = backup_central_db(data_dir, out_dir=out_dir, keep=1)
    assert second.exists()
    remaining = sorted(out_dir.glob("central-*.db"))
    assert remaining == [second]


def test_restore_requires_confirmation_and_keeps_old_database(tmp_path: Path) -> None:
    data_dir = tmp_path / "central"
    _seed(data_dir, "alice")
    backup = backup_central_db(data_dir, out_dir=tmp_path / "backups")

    # 备份之后库中新增了用户；恢复后应回到备份时的状态，并保留当前库副本。
    _seed(data_dir, "bob")
    assert _usernames(data_dir / "central.db") == ["alice", "bob"]

    try:
        restore_central_db(data_dir, backup)
        raise AssertionError("未确认时不应恢复")
    except RuntimeError as exc:
        assert "--yes" in str(exc)

    kept = restore_central_db(data_dir, backup, confirm=True)
    assert kept != data_dir / "central.db"
    assert kept.exists()
    assert _usernames(data_dir / "central.db") == ["alice"]
    assert _usernames(kept) == ["alice", "bob"]


def test_restore_sidecar_delete_failure_aborts_before_replacing_database(
    tmp_path: Path, monkeypatch
) -> None:
    data_dir = tmp_path / "central"
    _seed(data_dir, "alice")
    backup = backup_central_db(data_dir, out_dir=tmp_path / "backups")
    _seed(data_dir, "bob")
    source = data_dir / "central.db"
    wal = data_dir / "central.db-wal"
    wal.write_bytes(b"stale wal")
    original_unlink = Path.unlink

    def fail_wal_unlink(path: Path, *args, **kwargs):
        if path == wal:
            raise OSError("simulated locked WAL")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_wal_unlink)
    with pytest.raises(RuntimeError, match="central.db-wal"):
        restore_central_db(data_dir, backup, confirm=True)

    assert _usernames(source) == ["alice", "bob"]
    assert not (data_dir / "central.db.restoring").exists()
