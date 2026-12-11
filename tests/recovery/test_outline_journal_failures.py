"""Recovery tests proving outline & chapter-card writes commit atomically."""

from pathlib import Path

import pytest

from app.domain.outline import parse_outline, serialize_outline
from app.models import ChapterCard, ConflictError
from app.storage.journal import JournalStore
from app.storage.outline_repository import (
    ChapterCardRepository,
    OutlineRepository,
    card_relative_path,
)
from app.storage.repositories import OUTLINE_PATH, PROJECT_DIRECTORIES


class SimulatedCrash(BaseException):
    pass


def prepare_root(root: Path) -> None:
    for directory in PROJECT_DIRECTORIES:
        (root / directory).mkdir(parents=True, exist_ok=True)


def fail_after_n(point_name: str, n: int, exception: BaseException):
    count = 0

    def fail(point: str) -> None:
        nonlocal count
        if point == point_name:
            count += 1
            if count >= n:
                raise exception

    return fail


def test_大纲更新崩溃_启动回滚到旧内容(tmp_path: Path):
    prepare_root(tmp_path)
    old_doc = parse_outline("# 大纲\n\n## 卷一\n\n旧简介。\n")
    new_doc = parse_outline("# 大纲\n\n## 卷一\n\n新简介。\n")
    repo = OutlineRepository()

    # Commit the old outline fully, then crash mid-write of the updated outline.
    JournalStore(tmp_path).execute([repo.operation_for(tmp_path, old_doc)])
    store = JournalStore(tmp_path, fault_point=fail_after_n("operation_written", 1, SimulatedCrash()))
    with pytest.raises(SimulatedCrash):
        store.execute([repo.operation_for(tmp_path, new_doc)])

    JournalStore(tmp_path).recover_all()
    assert (tmp_path / OUTLINE_PATH).read_text("utf-8") == serialize_outline(old_doc)
    assert list((tmp_path / ".recovery").glob("*.journal.json")) == []


def test_章卡创建崩溃_启动回滚不留文件(tmp_path: Path):
    prepare_root(tmp_path)
    card = ChapterCard(chapter_id="c-123", goal="引出主线")
    operation = ChapterCardRepository().operation_for(tmp_path, card)

    store = JournalStore(tmp_path, fault_point=fail_after_n("operation_written", 1, SimulatedCrash()))
    with pytest.raises(SimulatedCrash):
        store.execute([operation])

    JournalStore(tmp_path).recover_all()
    assert not (tmp_path / card_relative_path("c-123")).exists()
    assert list((tmp_path / ".recovery").glob("*.journal.json")) == []


def test_第三方修改大纲_恢复停止并保留冲突副本(tmp_path: Path):
    prepare_root(tmp_path)
    old_doc = parse_outline("# 大纲\n\n## 卷一\n\n旧简介。\n")
    new_doc = parse_outline("# 大纲\n\n## 卷一\n\n新简介。\n")
    repo = OutlineRepository()

    JournalStore(tmp_path).execute([repo.operation_for(tmp_path, old_doc)])
    store = JournalStore(tmp_path, fault_point=fail_after_n("operation_written", 1, SimulatedCrash()))
    with pytest.raises(SimulatedCrash):
        store.execute([repo.operation_for(tmp_path, new_doc)])

    (tmp_path / OUTLINE_PATH).write_text("第三方大纲内容\n", encoding="utf-8")
    with pytest.raises(ConflictError):
        JournalStore(tmp_path).recover_all()

    assert (tmp_path / OUTLINE_PATH).read_text("utf-8") == "第三方大纲内容\n"
    assert list((tmp_path / ".recovery" / "conflicts").glob("*"))
