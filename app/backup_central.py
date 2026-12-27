"""Online backup and restore helper for the central SQLite database."""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from app.storage.atomic import harden_private_file

DB_FILE_NAME = "central.db"
BACKUP_PREFIX = "central-"
BACKUP_SUFFIX = ".db"


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def backup_central_db(
    data_dir: Path,
    out_dir: Path | None = None,
    keep: int = 14,
) -> Path:
    """Create a consistent online copy of central.db; returns the backup path."""

    source = Path(data_dir) / DB_FILE_NAME
    if not source.exists():
        raise FileNotFoundError(f"未找到中心数据库：{source}")
    target_dir = Path(out_dir) if out_dir is not None else Path(data_dir) / "backups"
    target_dir.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        # Backups contain upstream API keys; keep the folder private as well.
        try:
            os.chmod(target_dir, 0o700)
        except OSError:
            pass
    target = target_dir / f"{BACKUP_PREFIX}{_timestamp()}{BACKUP_SUFFIX}"
    counter = 1
    while target.exists():
        target = target_dir / f"{BACKUP_PREFIX}{_timestamp()}-{counter}{BACKUP_SUFFIX}"
        counter += 1

    src = sqlite3.connect(str(source), timeout=10)
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
        check = dst.execute("PRAGMA integrity_check").fetchone()
        if not check or str(check[0]).lower() != "ok":
            raise RuntimeError("备份文件完整性检查失败")
    except Exception:
        dst.close()
        src.close()
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    else:
        dst.close()
        src.close()
        harden_private_file(target)

    if keep > 0:
        backups = sorted(
            target_dir.glob(f"{BACKUP_PREFIX}*{BACKUP_SUFFIX}"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        for stale in backups[keep:]:
            if stale.resolve() != target.resolve():
                try:
                    stale.unlink()
                except OSError:
                    pass
    return target


def restore_central_db(
    data_dir: Path,
    backup_path: Path,
    *,
    confirm: bool = False,
) -> Path:
    """Replace central.db with a verified backup; the old DB is kept aside."""

    source = Path(data_dir) / DB_FILE_NAME
    backup = Path(backup_path)
    if not backup.exists():
        raise FileNotFoundError(f"未找到备份文件：{backup}")
    if not confirm:
        raise RuntimeError("恢复会覆盖当前中心数据库，请先停止中心服务并传入 --yes 确认")
    check_conn = sqlite3.connect(str(backup))
    try:
        check = check_conn.execute("PRAGMA integrity_check").fetchone()
    finally:
        check_conn.close()
    if not check or str(check[0]).lower() != "ok":
        raise RuntimeError("备份文件完整性检查失败，拒绝恢复")

    source.parent.mkdir(parents=True, exist_ok=True)
    kept: Path | None = None
    if source.exists():
        kept = source.with_name(f"{DB_FILE_NAME}.before-restore-{_timestamp()}")
        # Let SQLite recover any hot journal first so the kept copy is sane.
        try:
            recovery = sqlite3.connect(str(source), timeout=10)
            try:
                recovery.execute("SELECT 1").fetchone()
            finally:
                recovery.close()
        except sqlite3.Error:
            pass
        shutil.copy2(source, kept)
        harden_private_file(kept)
    # A stale rollback journal / WAL from the old database must never be
    # replayed against the restored file.
    for suffix in ("-journal", "-wal", "-shm"):
        sidecar = source.with_name(source.name + suffix)
        try:
            sidecar.unlink(missing_ok=True)
        except OSError as exc:
            raise RuntimeError(
                f"无法删除旧数据库日志 {sidecar.name}，已取消恢复；"
                "请确认中心服务已停止且文件未被占用"
            ) from exc
    tmp = source.with_name(f"{DB_FILE_NAME}.restoring")
    shutil.copy2(backup, tmp)
    harden_private_file(tmp)
    tmp.replace(source)
    harden_private_file(source)
    return kept or source


def main() -> None:
    parser = argparse.ArgumentParser(description="拾墨中心服务数据库备份与恢复")
    parser.add_argument("--data-dir", required=True, help="中心服务 SQLite 数据目录")
    parser.add_argument("--out", default="", help="备份输出目录，默认 <data-dir>/backups")
    parser.add_argument("--keep", type=int, default=14, help="保留最近多少份备份，0 表示不清理")
    parser.add_argument("--restore", default="", help="从指定备份文件恢复（必须先停止中心服务）")
    parser.add_argument("--yes", action="store_true", help="确认执行恢复覆盖")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    if args.restore:
        kept = restore_central_db(data_dir, Path(args.restore), confirm=args.yes)
        print(f"已从备份恢复：{args.restore}")
        if kept != data_dir / DB_FILE_NAME:
            print(f"原数据库已保留为：{kept}")
        return

    out_dir = Path(args.out) if args.out else None
    target = backup_central_db(data_dir, out_dir=out_dir, keep=args.keep)
    print(f"备份完成：{target}")


if __name__ == "__main__":
    main()