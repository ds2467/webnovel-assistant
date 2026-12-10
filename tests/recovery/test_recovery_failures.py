from pathlib import Path

import pytest

from app.domain.provenance import apply_edit, initial_spans
from app.domain.text import body_hash, hash_bytes
from app.models import ConflictError, EditBatch, ProvenanceOperation, TextOperation
from app.storage.recovery import RecoveryStore


CHAPTER_ID = "c-0001"


def make_batch(text: str, revision: int, file_hash: str, start: int = 0, end: int = 0) -> EditBatch:
    return EditBatch(
        base_file_hash=file_hash,
        editor_revision=revision,
        text_ops=[TextOperation(start=start, end=end, text=text)],
        provenance_ops=[
            ProvenanceOperation(origin="human", start=start, end=end, new_end=start + len(text))
        ],
    )


def append_entry(store: RecoveryStore, batch: EditBatch, key: str, before: str, after: str):
    return store.append(CHAPTER_ID, batch, key, body_hash(before), body_hash(after))


def test_recovery_log_idempotent_retry_returns_same_seq(tmp_path: Path):
    store = RecoveryStore(tmp_path)
    file_hash = hash_bytes(b"file")
    batch = make_batch("甲", 0, file_hash)

    first = append_entry(store, batch, "edit-1", "", "甲")
    second = append_entry(store, batch, "edit-1", "", "甲")

    assert second.seq == first.seq
    assert len(store.read_entries(CHAPTER_ID)) == 1


def test_recovery_log_same_key_different_request_returns_409(tmp_path: Path):
    store = RecoveryStore(tmp_path)
    file_hash = hash_bytes(b"file")
    append_entry(store, make_batch("甲", 0, file_hash), "edit-1", "", "甲")

    with pytest.raises(ConflictError):
        append_entry(store, make_batch("乙", 0, file_hash), "edit-1", "", "乙")


def test_recovery_replay_saved_prefix_returns_only_unsaved_suffix(tmp_path: Path):
    store = RecoveryStore(tmp_path)
    first_file_hash = hash_bytes(b"file-0")
    saved_file_hash = hash_bytes(b"file-1")
    append_entry(store, make_batch("甲", 0, first_file_hash), "edit-1", "", "甲")
    append_entry(store, make_batch("乙", 1, saved_file_hash, 1, 1), "edit-2", "甲", "甲乙")

    candidate = store.build_candidate(
        CHAPTER_ID,
        "甲",
        initial_spans("甲"),
        saved_file_hash,
        last_applied_seq=1,
    )

    assert candidate is not None
    assert candidate.body == "甲乙"
    assert candidate.last_applied_seq == 2


def test_recovery_compaction_preserves_idempotency_result(tmp_path: Path):
    store = RecoveryStore(tmp_path)
    file_hash = hash_bytes(b"file")
    batch = make_batch("甲", 0, file_hash)
    first = append_entry(store, batch, "edit-1", "", "甲")
    store.compact(CHAPTER_ID, 1)

    replayed = append_entry(store, batch, "edit-1", "", "甲")

    assert replayed.seq == first.seq
    assert store.read_entries(CHAPTER_ID) == []


def test_recovery_corrupted_checksum_raises_conflict(tmp_path: Path):
    store = RecoveryStore(tmp_path)
    file_hash = hash_bytes(b"file")
    append_entry(store, make_batch("甲", 0, file_hash), "edit-1", "", "甲")
    log_path = tmp_path / ".recovery" / f"{CHAPTER_ID}.log"
    log_path.write_text('{"seq":1,"checksum":"broken"}\n', encoding="utf-8")

    with pytest.raises(ConflictError):
        store.read_entries(CHAPTER_ID)
