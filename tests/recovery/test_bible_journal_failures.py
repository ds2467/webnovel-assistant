"""Recovery tests proving bible writes commit atomically with all derivatives."""

from pathlib import Path

import pytest

from app.domain.bible import parse_bible
from app.models import ConflictError
from app.storage.bible_repository import BibleRepository
from app.storage.journal import JournalStore
from app.storage.repositories import (
    BIBLE_PATH,
    DERIVATIVE_PATHS,
    NAME_DICT_PATH,
    PROJECT_DIRECTORIES,
)


SAMPLE = """# 作品圣经

## s-001 | worldview | 雾都

```setting
id: s-001
type: worldview
name: 雾都
```
"""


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


def test_圣经写完_派生物未写完崩溃_启动回滚圣经(tmp_path: Path):
    prepare_root(tmp_path)
    document = parse_bible(SAMPLE)
    operations = BibleRepository().operations_for(tmp_path, document)

    # Crash after the bible (1st op) and first derivative are written; rest never land.
    store = JournalStore(tmp_path, fault_point=fail_after_n("operation_written", 2, SimulatedCrash()))
    with pytest.raises(SimulatedCrash):
        store.execute(operations)

    JournalStore(tmp_path).recover_all()

    # Atomic rollback: neither the bible nor any derivative may remain half-written.
    assert not (tmp_path / BIBLE_PATH).exists()
    for relative in list(DERIVATIVE_PATHS.values()) + [NAME_DICT_PATH]:
        assert not (tmp_path / relative).exists(), f"{relative} should have been rolled back"
    assert list((tmp_path / ".recovery").glob("*.journal.json")) == []


def test_第三方修改圣经_恢复停止并保留冲突副本(tmp_path: Path):
    prepare_root(tmp_path)
    document = parse_bible(SAMPLE)
    operations = BibleRepository().operations_for(tmp_path, document)

    store = JournalStore(tmp_path, fault_point=fail_after_n("operation_written", 1, SimulatedCrash()))
    with pytest.raises(SimulatedCrash):
        store.execute(operations)

    # A third party overwrites the bible before recovery runs.
    (tmp_path / BIBLE_PATH).write_text("第三方圣经内容\n", encoding="utf-8")

    with pytest.raises(ConflictError):
        JournalStore(tmp_path).recover_all()

    # The conflicting disk content is preserved, not silently overwritten.
    assert (tmp_path / BIBLE_PATH).read_text("utf-8") == "第三方圣经内容\n"
    assert list((tmp_path / ".recovery" / "conflicts").glob("*"))


def test_空圣经事务_absent文件不伪造before_hash(tmp_path: Path):
    prepare_root(tmp_path)
    document = parse_bible("# 作品圣经\n")
    operations = BibleRepository().operations_for(tmp_path, document)
    for operation in operations:
        assert operation.before_state == "absent"
        assert operation.before_hash is None
        assert operation.after_hash
