import logging
from pathlib import Path

from filelock import Timeout

from app import logging_config


def test_process_safe_rotation_locks_and_closes_stream(tmp_path: Path, monkeypatch):
    logger = logging.getLogger("writing_workbench")
    previous_handlers = logger.handlers[:]
    previous_level = logger.level
    previous_propagate = logger.propagate
    previous_configured = logging_config._CONFIGURED
    entered: list[str] = []
    timeouts: list[float | None] = []

    class SpyLock:
        def __init__(self, path: str, timeout: float | None = None):
            self.path = path
            timeouts.append(timeout)

        def __enter__(self):
            entered.append(self.path)
            return self

        def __exit__(self, *args):
            return False

    try:
        logger.handlers.clear()
        monkeypatch.setattr(logging_config, "_CONFIGURED", False)
        monkeypatch.setattr(logging_config, "FileLock", SpyLock)
        target = tmp_path / "error.log"
        configured = logging_config.configure_logging(target)

        configured.error("multi-process-safe")
        handler = configured.handlers[0]

        assert isinstance(handler, logging_config.ProcessSafeRotatingFileHandler)
        assert entered == [f"{target}.lock"]
        assert timeouts == [logging_config.LOCK_TIMEOUT_SECONDS]
        assert handler.stream is None
        assert "multi-process-safe" in target.read_text("utf-8")
    finally:
        for handler in logger.handlers:
            handler.close()
        logger.handlers[:] = previous_handlers
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate
        logging_config._CONFIGURED = previous_configured


def test_emit_drops_record_instead_of_blocking_when_lock_times_out(tmp_path: Path):
    handler = logging_config.ProcessSafeRotatingFileHandler(
        tmp_path / "error.log", maxBytes=1024, backupCount=1, encoding="utf-8"
    )
    handled: list[logging.LogRecord] = []

    class BusyLock:
        def __enter__(self):
            raise Timeout("lock held by another process")

        def __exit__(self, *args):
            return False

    handler._process_lock = BusyLock()
    handler.handleError = lambda record: handled.append(record)  # type: ignore[method-assign]
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "lost", None, None)
    try:
        handler.emit(record)
        assert handled == [record]
        assert handler.stream is None
    finally:
        handler.close()
