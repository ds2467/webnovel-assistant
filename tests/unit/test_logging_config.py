import logging
from pathlib import Path

from app import logging_config


def test_process_safe_rotation_locks_and_closes_stream(tmp_path: Path, monkeypatch):
    logger = logging.getLogger("writing_workbench")
    previous_handlers = logger.handlers[:]
    previous_level = logger.level
    previous_propagate = logger.propagate
    previous_configured = logging_config._CONFIGURED
    entered: list[str] = []

    class SpyLock:
        def __init__(self, path: str):
            self.path = path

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
        assert handler.stream is None
        assert "multi-process-safe" in target.read_text("utf-8")
    finally:
        for handler in logger.handlers:
            handler.close()
        logger.handlers[:] = previous_handlers
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate
        logging_config._CONFIGURED = previous_configured
