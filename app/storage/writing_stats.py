"""Lightweight daily writing statistics stored inside the project."""

from datetime import date, datetime, timedelta
import json
from pathlib import Path
import threading

from app.models import ConflictError, DailyWritingStat, FileState, WritingStats
from app.storage.atomic import AtomicFileWriter
from app.storage.repositories import ChapterRepository, ProjectRepository
from app.domain.text import file_hash


STATS_RELATIVE_PATH = "12-索引/writing-stats.json"


class WritingStatsStore:
    """Append save deltas into a project-local daily ledger."""

    def __init__(self) -> None:
        self._lock = threading.RLock()

    def load_days(self, root: Path) -> dict[str, dict]:
        path = root / STATS_RELATIVE_PATH
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text("utf-8"))
            days = payload.get("days") if isinstance(payload, dict) else None
            if not isinstance(days, dict):
                return {}
            cleaned: dict[str, dict] = {}
            for key, value in days.items():
                if not isinstance(key, str) or not isinstance(value, dict):
                    continue
                cleaned[key] = {
                    "words": max(0, int(value.get("words", 0) or 0)),
                    "net": int(value.get("net", 0) or 0),
                    "writes": max(0, int(value.get("writes", 0) or 0)),
                }
            return cleaned
        except (OSError, ValueError, TypeError):
            return {}

    def record_save(
        self, root: Path, old_words: int, new_words: int, today: str | None = None
    ) -> None:
        """Record the word-count delta of one successful save."""

        delta = int(new_words) - int(old_words)
        if delta == 0:
            return
        day = today or datetime.now().astimezone().date().isoformat()
        with self._lock:
            for attempt in range(2):
                days = self.load_days(root)
                entry = days.setdefault(day, {"words": 0, "net": 0, "writes": 0})
                entry["words"] = max(0, entry["words"] + max(delta, 0))
                entry["net"] += delta
                entry["writes"] += 1
                try:
                    self._write(root, days)
                    return
                except ConflictError:
                    if attempt == 1:
                        return

    def _write(self, root: Path, days: dict[str, dict]) -> None:
        path = root / STATS_RELATIVE_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        before_state = FileState.PRESENT if path.is_file() else FileState.ABSENT
        before_hash = file_hash(path) if before_state == FileState.PRESENT else None
        content = json.dumps(
            {"version": 1, "days": days}, ensure_ascii=False, indent=2, sort_keys=True
        ) + "\n"
        AtomicFileWriter().write_text(path, content, before_state, before_hash)


def build_writing_stats(root: Path) -> WritingStats:
    """Compute progress, streak, and a 14-day series for one project."""

    config = ProjectRepository().load(root)
    records = ChapterRepository().list(root)
    days = WritingStatsStore().load_days(root)
    local_today = datetime.now().astimezone().date()
    today_key = local_today.isoformat()

    def words_on(day: date) -> int:
        return max(0, int((days.get(day.isoformat()) or {}).get("words", 0)))

    # A streak stays alive through today until the day ends; if nothing has
    # been written today yet, start counting from yesterday.
    cursor = local_today if words_on(local_today) > 0 else local_today - timedelta(days=1)
    streak = 0
    while words_on(cursor) > 0:
        streak += 1
        cursor -= timedelta(days=1)

    start = local_today - timedelta(days=13)
    series: list[DailyWritingStat] = []
    for offset in range(14):
        day = start + timedelta(days=offset)
        key = day.isoformat()
        item = days.get(key) or {}
        series.append(DailyWritingStat(
            date=key,
            words=max(0, int(item.get("words", 0))),
            net_words=int(item.get("net", 0)),
            writes=max(0, int(item.get("writes", 0))),
        ))
    today_words = words_on(local_today)
    week_start = local_today - timedelta(days=6)
    week_words = sum(
        words_on(week_start + timedelta(days=offset)) for offset in range(7)
    )
    total_words = sum(record.metadata.word_count for record in records)
    target = config.target_words
    progress = round(min(100.0, total_words / target * 100), 1) if target else 0.0
    finished = sum(
        1 for record in records if record.metadata.status in {"定稿", "已发布"}
    )
    return WritingStats(
        total_words=total_words,
        chapter_count=len(records),
        finished_count=finished,
        draft_count=len(records) - finished,
        target_words=target,
        daily_goal_words=config.daily_goal_words,
        today_words=today_words,
        week_words=week_words,
        streak_days=streak,
        progress_percent=progress,
        days=series,
    )