"""Best-effort client stats reporting with a durable pending queue."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.models import WorkbenchError
from app.storage.atomic import atomic_write_text
from app.user_context import reset_current_user_id, set_current_user_id
from app.versioning import APP_VERSION

logger = logging.getLogger("writing_workbench")

CLIENT_STATS_QUEUE_FILE_NAME = "client_stats_queue.json"
DEFAULT_CLIENT_VERSION = APP_VERSION
DEFAULT_REPORT_INTERVAL_SECONDS = 600
DEFAULT_REPORT_DEBOUNCE_SECONDS = 0.5
MAX_QUEUE_ENTRIES = 50


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ClientStatsService:
    """Aggregate local numbers and report them to the central account service."""

    def __init__(
        self,
        base_dir: Path,
        project_service,
        session_service,
        client_version: str = DEFAULT_CLIENT_VERSION,
        interval_seconds: float = DEFAULT_REPORT_INTERVAL_SECONDS,
        debounce_seconds: float = DEFAULT_REPORT_DEBOUNCE_SECONDS,
    ):
        self._base_dir = Path(base_dir)
        self._project_service = project_service
        self._session_service = session_service
        self._client_version = client_version
        self._interval = max(1.0, float(interval_seconds))
        self._debounce = max(0.05, float(debounce_seconds))
        self._path = self._base_dir / CLIENT_STATS_QUEUE_FILE_NAME
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._pending_record: dict | None = None
        self._thread: threading.Thread | None = None

    # --- lifecycle -------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="client-stats-reporter", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def notify(self, record: dict, reason: str = "") -> None:
        """Schedule a coalesced report without blocking the caller's save."""

        if not isinstance(record, dict):
            return
        with self._lock:
            self._pending_record = dict(record)
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            woke = self._wake.wait(timeout=self._interval)
            self._wake.clear()
            if self._stop.is_set():
                break
            if woke:
                self._stop.wait(self._debounce)
                if self._stop.is_set():
                    break
                with self._lock:
                    record = self._pending_record
                    self._pending_record = None
                if record:
                    try:
                        self.report_now(record)
                    except Exception:  # noqa: BLE001 - keep the worker alive
                        logger.warning("client stats report failed unexpectedly")
            else:
                try:
                    self.report_active_sessions()
                except Exception:  # noqa: BLE001 - keep the worker alive
                    logger.warning("client stats periodic report failed")

    # --- reporting -------------------------------------------------------

    def report_active_sessions(self) -> None:
        try:
            records = self._session_service.active_records()
        except Exception:  # noqa: BLE001 - stats are best effort
            return
        for record in records:
            if self._stop.is_set() and self._thread is not None:
                return
            self.report_now(record)

    def report_now(self, record: dict) -> bool:
        if not isinstance(record, dict):
            return False
        user = record.get("user")
        user_id = str(user.get("id") or "") if isinstance(user, dict) else ""
        if not user_id:
            return False
        self.flush_pending(record)
        try:
            stats = self._compute_stats(user_id)
        except Exception:  # noqa: BLE001 - never break login/save because stats failed
            logger.info("client stats aggregation failed")
            return False
        payload = {
            "workCount": int(stats.get("work_count", stats.get("workCount", 0)) or 0),
            "chapterCount": int(stats.get("chapter_count", stats.get("chapterCount", 0)) or 0),
            "totalWords": int(stats.get("total_words", stats.get("totalWords", 0)) or 0),
            "todayWords": int(stats.get("today_words", stats.get("todayWords", 0)) or 0),
            "clientVersion": self._client_version,
        }
        try:
            self._session_service.send_stats(record, payload)
        except WorkbenchError as exc:
            self._safe_enqueue(user_id, payload)
            logger.info("client stats report queued reason=%s", exc.code)
            return False
        except Exception:  # noqa: BLE001 - keep local writing independent
            self._safe_enqueue(user_id, payload)
            logger.info("client stats report queued reason=unexpected")
            return False
        try:
            self._clear_pending(user_id)
        except Exception:  # noqa: BLE001 - a successful report is still valid
            logger.info("client stats pending queue cleanup failed")
        return True

    def flush_pending(self, record: dict) -> bool:
        """Replay one user's queued snapshot with a still-valid session."""

        user = record.get("user") if isinstance(record, dict) else None
        user_id = str(user.get("id") or "") if isinstance(user, dict) else ""
        payload = self.pending_for(user_id) if user_id else None
        if payload is None:
            return True
        try:
            self._session_service.send_stats(record, payload)
            self._clear_pending(user_id)
        except (WorkbenchError, OSError, ValueError) as exc:
            logger.info("client stats pending replay failed: %s", exc)
            return False
        except Exception:  # noqa: BLE001 - stats never block local writing
            logger.info("client stats pending replay failed unexpectedly")
            return False
        return True

    def _compute_stats(self, user_id: str) -> dict:
        token = set_current_user_id(user_id)
        try:
            return self._project_service.aggregate_stats()
        finally:
            reset_current_user_id(token)

    # --- pending queue ---------------------------------------------------

    @property
    def queue_path(self) -> Path:
        return self._path

    def pending_count(self) -> int:
        with self._lock:
            return len(self._load_pending())

    def pending_for(self, user_id: str) -> dict | None:
        with self._lock:
            for entry in self._load_pending():
                if entry.get("userId") == user_id:
                    payload = entry.get("payload")
                    return dict(payload) if isinstance(payload, dict) else None
        return None

    def _load_pending(self) -> list[dict]:
        if not self._path.is_file():
            return []
        try:
            raw = json.loads(self._path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError):
            return []
        items = raw.get("pending") if isinstance(raw, dict) else None
        if not isinstance(items, list):
            return []
        return [
            item for item in items
            if isinstance(item, dict) and isinstance(item.get("userId"), str)
        ]

    def _save_pending(self, items: list[dict]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(
            {"version": 1, "pending": items[-MAX_QUEUE_ENTRIES:]},
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        atomic_write_text(self._path, content, "统计补报队列写入失败")

    def _safe_enqueue(self, user_id: str, payload: dict) -> None:
        try:
            self._enqueue(user_id, payload)
        except Exception:  # noqa: BLE001 - disk failures must not crash callers
            logger.warning("client stats queue write failed")

    def _enqueue(self, user_id: str, payload: dict) -> None:
        with self._lock:
            items = [
                item for item in self._load_pending() if item.get("userId") != user_id
            ]
            items.append({
                "userId": user_id,
                "payload": dict(payload),
                "queuedAt": _utc_iso(),
            })
            self._save_pending(items)

    def _clear_pending(self, user_id: str) -> None:
        with self._lock:
            items = self._load_pending()
            kept = [item for item in items if item.get("userId") != user_id]
            if len(kept) != len(items):
                self._save_pending(kept)


__all__ = [
    "ClientStatsService",
    "CLIENT_STATS_QUEUE_FILE_NAME",
    "DEFAULT_CLIENT_VERSION",
]