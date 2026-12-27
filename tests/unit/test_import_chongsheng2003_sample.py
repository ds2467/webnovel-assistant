from pathlib import Path

import pytest

from app.models import Platform
from app.storage.repositories import ProjectRepository
from scripts.import_chongsheng2003_sample import (
    SAMPLE_PROJECT_NAME,
    reset_target_root,
)


def test_reset_non_project_directory_preserves_files(tmp_path: Path):
    target = tmp_path / "important"
    target.mkdir()
    valuable = target / "valuable.txt"
    valuable.write_text("keep", encoding="utf-8")

    with pytest.raises(SystemExit, match="不是本脚本生成的样本作品"):
        reset_target_root(target)

    assert valuable.read_text(encoding="utf-8") == "keep"


def test_reset_other_project_preserves_files(tmp_path: Path):
    target = tmp_path / "other-project"
    ProjectRepository().create_or_load(target, "其他作品", Platform.NONE)

    with pytest.raises(SystemExit, match="不是本脚本生成的样本作品"):
        reset_target_root(target)

    assert (target / "project.json").is_file()


def test_reset_sample_project_removes_verified_directory(tmp_path: Path):
    target = tmp_path / "sample-project"
    ProjectRepository().create_or_load(target, SAMPLE_PROJECT_NAME, Platform.TOMATO)

    reset_target_root(target)

    assert not target.exists()
