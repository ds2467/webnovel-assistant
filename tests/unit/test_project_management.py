"""ProjectService shelf management: rename, overview, remove and registry forget."""

import shutil
from pathlib import Path

import pytest

from app.models import BusinessRuleError, ConflictError, NotFoundError, Platform
from app.storage.repositories import ProjectRegistry
from app.use_cases.projects import ProjectService


def make_service(tmp_path: Path, name: str = "projects.json") -> ProjectService:
    return ProjectService(registry_path=tmp_path / name)


def test_owner_registration_failure_does_not_expose_project(tmp_path: Path, monkeypatch):
    service = make_service(tmp_path)
    monkeypatch.setattr("app.use_cases.projects.get_current_user_id", lambda: "user-1")

    def fail_registration(root, owner_id):
        raise OSError("simulated registry write failure")

    monkeypatch.setattr(service._registry, "remember", fail_registration)
    with pytest.raises(OSError, match="registry write failure"):
        service.create_or_open(str(tmp_path / "作品"), "旧梦", Platform.NONE)

    assert service.list_projects() == []


def test_corrupt_registry_fails_closed_instead_of_loading_empty(tmp_path: Path):
    path = tmp_path / "projects.json"
    path.write_text("{invalid json", encoding="utf-8")

    with pytest.raises(ConflictError, match="登记文件"):
        ProjectRegistry(path).load_entries()


def test_rename_persists_and_survives_restart(tmp_path: Path):
    root = tmp_path / "书库" / "旧梦"
    service = make_service(tmp_path)
    config = service.create_or_open(str(root), "旧梦", Platform.NONE)

    summary = service.rename(config.project_id, "  雾都余烬 ")
    assert summary.name == "雾都余烬"

    fresh = make_service(tmp_path)
    assert [item.name for item in fresh.list_projects()] == ["雾都余烬"]
    with pytest.raises(BusinessRuleError):
        service.rename(config.project_id, "   ")
    with pytest.raises(BusinessRuleError):
        service.rename(config.project_id, "长" * 201)

    service.remove(config.project_id, "确认删除")
    with pytest.raises(NotFoundError):
        service.rename(config.project_id, "已删除的作品")


def test_overview_counts_chapters(tmp_path: Path):
    root = tmp_path / "书库" / "旧梦"
    service = make_service(tmp_path)
    config = service.create_or_open(str(root), "旧梦", Platform.NONE)
    overview = service.overview(config.project_id)
    assert overview.chapter_count == 0 and overview.total_words == 0
    assert overview.created_at is not None

    # Folders missing on disk surface as a typed conflict, not a crash.
    missing_root = tmp_path / "书库" / "已移走"
    other = service.create_or_open(str(missing_root), "已移走", Platform.NONE)
    shutil.rmtree(missing_root)
    with pytest.raises(ConflictError):
        service.overview(other.project_id)


def test_remove_without_files_forgets_registration_only(tmp_path: Path):
    root = tmp_path / "书库" / "旧梦"
    service = make_service(tmp_path)
    config = service.create_or_open(str(root), "旧梦", Platform.NONE)

    service.remove(config.project_id, "确认删除")
    assert root.exists() and (root / "project.json").exists()
    assert service.list_projects() == []
    # A brand new process (registry reload) must not resurrect the removed work.
    fresh = make_service(tmp_path)
    assert fresh.list_projects() == []
    # Choosing the same folder again restores the same stable project id.
    reopened = fresh.create_or_open(str(root), "旧梦", Platform.NONE)
    assert reopened.project_id == config.project_id


def test_remove_rejects_bad_confirmation_and_unknown_project(tmp_path: Path):
    root = tmp_path / "书库" / "旧梦"
    service = make_service(tmp_path)
    config = service.create_or_open(str(root), "旧梦", Platform.NONE)

    with pytest.raises(BusinessRuleError):
        service.remove(config.project_id, "随便")
    with pytest.raises(BusinessRuleError):
        service.remove(config.project_id, "确认删除", delete_files=True, confirm_name="旧")
    assert root.exists()

    service.remove(config.project_id, "确认删除")
    with pytest.raises(NotFoundError):
        service.remove(config.project_id, "确认删除")


def test_remove_with_files_deletes_verified_directory(tmp_path: Path):
    root = tmp_path / "书库" / "旧梦"
    service = make_service(tmp_path)
    config = service.create_or_open(str(root), "旧梦", Platform.NONE)
    (root / "05-正文" / "第一章.md").write_text("正文", "utf-8")

    service.remove(config.project_id, "确认删除", delete_files=True, confirm_name=" 旧梦 ")
    assert not root.exists()
    assert service.list_projects() == []


def test_delete_refuses_folder_that_belongs_to_another_project(tmp_path: Path):
    root = tmp_path / "书库" / "旧梦"
    service = make_service(tmp_path, "a.json")
    config = service.create_or_open(str(root), "旧梦", Platform.NONE)

    # Simulate a registry entry pointing at a folder whose project.json is someone else's.
    other = make_service(tmp_path, "b.json")
    other_config = other.create_or_open(str(tmp_path / "书库" / "另一本"), "另一本", Platform.NONE)
    assert other_config.project_id != config.project_id
    service._roots[config.project_id] = tmp_path / "书库" / "另一本"  # noqa: SLF001

    with pytest.raises(ConflictError):
        service.remove(config.project_id, "确认删除", delete_files=True, confirm_name="旧梦")
    assert (tmp_path / "书库" / "另一本" / "project.json").exists()