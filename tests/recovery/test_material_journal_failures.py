"""Recovery tests for atomic material body and metadata-index transactions."""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.domain.text import body_hash
from app.models import MaterialRecord
from app.storage.journal import JournalStore
from app.storage.materials import MATERIAL_INDEX_PATH, MaterialRepository
from app.storage.repositories import PROJECT_DIRECTORIES


class SimulatedCrash(BaseException):
    """Interrupt journal execution without triggering its inline exception rollback."""


def prepare_root(root: Path) -> None:
    """Create the standard project directories used by material storage."""

    for directory in PROJECT_DIRECTORIES:
        (root / directory).mkdir(parents=True, exist_ok=True)


def fail_after_first_write(point: str) -> None:
    """Raise a simulated process crash after the first file operation."""

    if point == "operation_written":
        raise SimulatedCrash()


def material_record(body: str, title: str = "城市资料") -> MaterialRecord:
    """Build one valid metadata record with a stable material identifier."""

    material_id = "m-abc123abc123"
    return MaterialRecord(
        id=material_id,
        title=title,
        path=f"08-素材/files/{material_id}.md",
        tags=["地点"],
        content_hash=body_hash(body),
        updated_at=datetime.now(timezone.utc),
    )


def test_素材创建正文后崩溃_恢复删除正文和索引(tmp_path: Path):
    prepare_root(tmp_path)
    record = material_record("雾都档案")
    operations = MaterialRepository().write_operations(tmp_path, [], record, "雾都档案")

    with pytest.raises(SimulatedCrash):
        JournalStore(tmp_path, fault_point=fail_after_first_write).execute(operations)
    JournalStore(tmp_path).recover_all()

    assert not (tmp_path / record.path).exists()
    assert not (tmp_path / MATERIAL_INDEX_PATH).exists()
    assert list((tmp_path / ".recovery").glob("*.journal.json")) == []


def test_素材更新正文后崩溃_恢复旧正文和旧索引(tmp_path: Path):
    prepare_root(tmp_path)
    repository = MaterialRepository()
    original = material_record("旧正文")
    JournalStore(tmp_path).execute(repository.write_operations(tmp_path, [], original, "旧正文"))
    old_index = (tmp_path / MATERIAL_INDEX_PATH).read_bytes()
    updated = material_record("新正文", "新标题")
    operations = repository.write_operations(tmp_path, [original], updated, "新正文")

    with pytest.raises(SimulatedCrash):
        JournalStore(tmp_path, fault_point=fail_after_first_write).execute(operations)
    JournalStore(tmp_path).recover_all()

    assert (tmp_path / original.path).read_text("utf-8") == "旧正文"
    assert (tmp_path / MATERIAL_INDEX_PATH).read_bytes() == old_index


def test_素材删除正文后崩溃_恢复正文和元数据(tmp_path: Path):
    prepare_root(tmp_path)
    repository = MaterialRepository()
    record = material_record("需要保留的正文")
    JournalStore(tmp_path).execute(repository.write_operations(tmp_path, [], record, "需要保留的正文"))
    old_index = (tmp_path / MATERIAL_INDEX_PATH).read_bytes()
    operations = repository.delete_operations(tmp_path, [record], record.id)

    with pytest.raises(SimulatedCrash):
        JournalStore(tmp_path, fault_point=fail_after_first_write).execute(operations)
    JournalStore(tmp_path).recover_all()

    assert (tmp_path / record.path).read_text("utf-8") == "需要保留的正文"
    assert (tmp_path / MATERIAL_INDEX_PATH).read_bytes() == old_index
