"""Resolving a sync conflict must never prune the conflict just resolved."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from app.contracts.sync import SyncConflict, SyncDocument
from app.use_cases.chapter_sync import MAX_RESOLVED_CONFLICTS, ChapterSyncService


def _conflict(token: str, status: str, root: Path, detected_at: datetime) -> SyncConflict:
    relative_dir = Path(".recovery") / "conflicts"
    directory = root / relative_dir
    directory.mkdir(parents=True, exist_ok=True)
    local = relative_dir / f"{token}-local.md"
    remote = relative_dir / f"{token}-remote.md"
    (root / local).write_text("L", encoding="utf-8")
    (root / remote).write_text("R", encoding="utf-8")
    return SyncConflict(
        conflict_id=f"sync-{token}",
        chapter_id="c-1",
        chapter_title="第一章",
        local_copy=local.as_posix(),
        remote_copy=remote.as_posix(),
        detected_at=detected_at,
        status=status,
    )


def _service() -> tuple[ChapterSyncService, list[SyncDocument]]:
    saved: list[SyncDocument] = []
    service = ChapterSyncService.__new__(ChapterSyncService)
    service._state = SimpleNamespace(
        save=lambda _root, document: saved.append(document.model_copy(deep=True))
    )
    return service, saved


def test_resolving_a_new_conflict_keeps_it_and_prunes_the_oldest(tmp_path: Path) -> None:
    base = datetime(2027, 1, 1, tzinfo=timezone.utc)
    open_item = _conflict("a" * 32, "open", tmp_path, base)
    resolved = [
        _conflict(f"{index:032x}", "resolved_local", tmp_path, base + timedelta(minutes=index + 1))
        for index in range(MAX_RESOLVED_CONFLICTS)
    ]
    # Add a second open item so the resolved one cannot trivially sit at the end.
    trailing_open = _conflict("b" * 32, "open", tmp_path, base)
    state = SyncDocument(conflicts=[open_item, trailing_open, *resolved])

    service, saved = _service()
    context = SimpleNamespace(root=tmp_path)
    now = base + timedelta(days=1)
    just_resolved = open_item.model_copy(update={"status": "resolved_local", "resolved_at": now})

    service._finish_resolution(context, state, 0, just_resolved, now)

    ids = [item.conflict_id for item in state.conflicts]
    assert just_resolved.conflict_id in ids
    assert state.conflicts[-1].conflict_id == just_resolved.conflict_id
    assert trailing_open.conflict_id in ids
    assert len(state.conflicts) == 1 + MAX_RESOLVED_CONFLICTS

    # The oldest resolution is the one dropped, and only its archive copies go.
    oldest = resolved[0]
    assert oldest.conflict_id not in ids
    assert not (tmp_path / oldest.local_copy).exists()
    assert not (tmp_path / oldest.remote_copy).exists()
    assert (tmp_path / just_resolved.local_copy).exists()
    assert (tmp_path / just_resolved.remote_copy).exists()
    assert (tmp_path / resolved[1].local_copy).exists()
    assert len(saved) == 1
