from pathlib import Path

import pytest

from app.domain.text import hash_bytes, normalized_file_hash
from app.models import ConflictError, FileState, JournalOperation
from app.storage.journal import JournalStore


CHAPTER_PATH = "05-正文/卷一/第01章.md"


class SimulatedCrash(BaseException):
    pass


def operation(before: str | None, after: str | None) -> JournalOperation:
    return JournalOperation(
        op="update" if before is not None and after is not None else ("create" if after is not None else "delete"),
        path=CHAPTER_PATH,
        before_state=FileState.PRESENT if before is not None else FileState.ABSENT,
        after_state=FileState.PRESENT if after is not None else FileState.ABSENT,
        before_hash=hash_bytes(before.encode("utf-8")) if before is not None else None,
        after_content=after,
        after_hash=normalized_file_hash(after) if after is not None else None,
    )


def write_initial(root: Path, content: str = "旧正文\n") -> Path:
    target = root / CHAPTER_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content.encode("utf-8"))
    return target


def fail_once(target: str, exception: BaseException):
    fired = False

    def fail(point: str):
        nonlocal fired
        if point == target and not fired:
            fired = True
            raise exception

    return fail


def test_journal_after_replace_failure_restores_before_content(tmp_path: Path):
    target = write_initial(tmp_path)
    store = JournalStore(tmp_path, fault_point=fail_once("after_replace", RuntimeError("injected")))

    with pytest.raises(RuntimeError, match="injected"):
        store.execute([operation("旧正文\n", "新正文\n")])

    assert target.read_text("utf-8") == "旧正文\n"
    assert list((tmp_path / ".recovery").glob("*.journal.json")) == []


def test_journal_create_crash_recovery_removes_new_file(tmp_path: Path):
    target = tmp_path / CHAPTER_PATH
    store = JournalStore(tmp_path, fault_point=fail_once("operation_written", SimulatedCrash()))

    with pytest.raises(SimulatedCrash):
        store.execute([operation(None, "新章\n")])
    JournalStore(tmp_path).recover_all()

    assert not target.exists()


def test_journal_delete_crash_recovery_restores_original_file(tmp_path: Path):
    target = write_initial(tmp_path)
    store = JournalStore(tmp_path, fault_point=fail_once("operation_written", SimulatedCrash()))

    with pytest.raises(SimulatedCrash):
        store.execute([operation("旧正文\n", None)])
    JournalStore(tmp_path).recover_all()

    assert target.read_text("utf-8") == "旧正文\n"


def test_journal_committed_crash_preserves_after_content(tmp_path: Path):
    target = write_initial(tmp_path)
    store = JournalStore(tmp_path, fault_point=fail_once("committed", SimulatedCrash()))

    with pytest.raises(SimulatedCrash):
        store.execute([operation("旧正文\n", "新正文\n")])
    JournalStore(tmp_path).recover_all()

    assert target.read_text("utf-8") == "新正文\n"


def test_journal_third_party_change_stops_recovery_and_preserves_copy(tmp_path: Path):
    target = write_initial(tmp_path)
    store = JournalStore(tmp_path, fault_point=fail_once("operation_written", SimulatedCrash()))
    with pytest.raises(SimulatedCrash):
        store.execute([operation("旧正文\n", "新正文\n")])
    target.write_text("第三方正文\n", encoding="utf-8")

    with pytest.raises(ConflictError):
        JournalStore(tmp_path).recover_all()

    assert target.read_text("utf-8") == "第三方正文\n"
    assert list((tmp_path / ".recovery" / "conflicts").glob("*.bin"))


def test_journal_stale_before_hash_does_not_overwrite(tmp_path: Path):
    target = write_initial(tmp_path, "磁盘新内容\n")
    stale = operation("旧正文\n", "内存内容\n")

    with pytest.raises(ConflictError):
        JournalStore(tmp_path).execute([stale])

    assert target.read_text("utf-8") == "磁盘新内容\n"
