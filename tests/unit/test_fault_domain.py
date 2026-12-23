"""Unit tests for backup fault-domain classification."""

from pathlib import Path

from app.storage import backup as backup_storage


def profile(monkeypatch, volumes, disks):
    """Run the fault-domain classification with platform-independent volume keys."""

    project_root = Path("A:/作品")
    target = Path("B:/备份")

    def key_of(path):
        return "project" if path == project_root else "target"

    monkeypatch.setattr(
        backup_storage, "_volume_key", lambda path: volumes[key_of(path)]
    )
    monkeypatch.setattr(
        backup_storage,
        "_physical_disk_id",
        lambda path: disks.get(key_of(path)),
    )
    return backup_storage._fault_domain_profile(project_root, target)


def test_same_volume_is_not_independent(monkeypatch):
    monkeypatch.setattr(backup_storage, "_volume_key", lambda path: "C:")
    monkeypatch.setattr(
        backup_storage,
        "_physical_disk_id",
        lambda path: (_ for _ in ()).throw(AssertionError("same volume must skip probe")),
    )
    assert backup_storage._fault_domain_profile(Path("C:/作品"), Path("C:/备份")) == (
        "same-volume",
        False,
        False,
    )


def test_different_volumes_on_same_physical_disk_are_not_independent(monkeypatch):
    result = profile(
        monkeypatch,
        {"project": "A:", "target": "B:"},
        {"project": 0, "target": 0},
    )
    assert result == ("same-disk", False, False)


def test_different_physical_disks_verify_independent_domain_and_rpo(monkeypatch):
    result = profile(
        monkeypatch,
        {"project": "A:", "target": "B:"},
        {"project": 0, "target": 1},
    )
    assert result == ("independent-disk", True, True)


def test_unresolvable_disk_mapping_stays_unverified(monkeypatch):
    result = profile(
        monkeypatch,
        {"project": "A:", "target": "B:"},
        {"project": 0, "target": None},
    )
    assert result == ("unverified", False, False)
