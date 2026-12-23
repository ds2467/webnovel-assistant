"""First-login migration of legacy single-user data to the initial administrator."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from app.storage.atomic import atomic_write_text

PROFILE_FILE_NAME = "client_profile.json"
LEGACY_ITEMS = ("library", "preferences.json", "shelf.json")


def ensure_legacy_migration(base_dir: Path, user: dict, project_service) -> bool:
    """Assign unowned projects and app data to the initial admin exactly once."""

    if not isinstance(user, dict) or user.get("role") != "admin":
        return False
    base_dir = Path(base_dir)
    profile_path = base_dir / PROFILE_FILE_NAME
    try:
        profile = json.loads(profile_path.read_text("utf-8"))
        if isinstance(profile, dict) and profile.get("legacyMigratedTo"):
            return False
    except (OSError, UnicodeError, ValueError):
        profile = {}
    user_id = str(user["id"])
    assigned = project_service.assign_unowned_projects(user_id)
    moved = _move_legacy_app_data(base_dir, base_dir / "users" / user_id)
    profile["legacyMigratedTo"] = user_id
    profile["migratedAt"] = datetime.now(timezone.utc).isoformat()
    profile["assignedProjects"] = assigned
    profile["movedItems"] = moved
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(
        profile_path,
        json.dumps(profile, ensure_ascii=False, indent=2) + "\n",
        "本地迁移记录写入失败",
    )
    return True


def _move_legacy_app_data(base_dir: Path, target_dir: Path) -> list[str]:
    moved: list[str] = []
    for name in LEGACY_ITEMS:
        source = base_dir / name
        if not source.exists():
            continue
        target = target_dir / name
        target_dir.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.move(str(source), str(target))
            moved.append(name)
        elif source.is_dir() and target.is_dir():
            for child in list(source.iterdir()):
                destination = target / child.name
                if not destination.exists():
                    shutil.move(str(child), str(destination))
                    moved.append(f"{name}/{child.name}")
            try:
                source.rmdir()
            except OSError:
                pass
    return moved


__all__ = ["ensure_legacy_migration", "LEGACY_ITEMS", "PROFILE_FILE_NAME"]