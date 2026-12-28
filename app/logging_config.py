"""Local-only, rotating error/audit logging for the workbench.

The desktop server intentionally disables uvicorn access logging (requests can
carry tokens and file paths). Unexpected failures still need a durable, local
trail so a data-safety tool is not a black box in production. Logs are written
under the same application-data root as the project registry and never leave
the machine.
"""

import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path

from filelock import FileLock, Timeout

LOG_DIR_NAME = "ShimoWritingWorkbench"
LOG_FILE_NAME = "error.log"
MAX_BYTES = 2 * 1024 * 1024
BACKUP_COUNT = 3
# 跨进程日志锁的最长等待时间：超时宁可丢弃本条日志，也不能阻塞业务线程。
LOCK_TIMEOUT_SECONDS = 5.0

# Operation names used for audit-style info records. Keeping them centralized
# avoids ad-hoc strings scattered through the routes.
AUDIT_RECOVERY = "journal_recovery"
AUDIT_BACKUP = "backup"
AUDIT_RESTORE = "restore"
AUDIT_GRANT = "grant"
AUDIT_RECOVERY_DISPOSAL = "recovery_disposal"

_CONFIGURED = False


class ProcessSafeRotatingFileHandler(RotatingFileHandler):
    """Serialize rotation across processes and do not hold the log file open."""

    def __init__(self, filename: Path, **kwargs) -> None:
        self._process_lock = FileLock(
            f"{filename}.lock", timeout=LOCK_TIMEOUT_SECONDS
        )
        super().__init__(filename, delay=True, **kwargs)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            with self._process_lock:
                super().emit(record)
        except Timeout:
            # 另一个进程长时间持有日志锁时降级丢弃，避免无限阻塞请求线程。
            self.handleError(record)
        except Exception:  # Logging must never interrupt the writing workflow.
            self.handleError(record)
        finally:
            stream, self.stream = self.stream, None
            if stream is not None:
                stream.close()


def default_log_path() -> Path:
    """Return the per-user log file path without creating it."""

    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    return base / LOG_DIR_NAME / LOG_FILE_NAME


def configure_logging(log_path: Path | None = None) -> logging.Logger:
    """Idempotently attach a size-rotating file handler to the app logger.

    Safe to call from tests: a second call is a no-op, and directory creation
    failures degrade to an in-memory logger instead of breaking startup.
    """

    global _CONFIGURED
    logger = logging.getLogger("writing_workbench")
    if _CONFIGURED:
        return logger
    logger.setLevel(logging.INFO)
    logger.propagate = False
    target = log_path or default_log_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        handler = ProcessSafeRotatingFileHandler(
            target, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(message)s"
        ))
        logger.addHandler(handler)
    except OSError:
        # Logging must never be the reason the workbench fails to start.
        logger.addHandler(logging.NullHandler())
    _CONFIGURED = True
    return logger


def get_logger() -> logging.Logger:
    """Return the app logger, configuring it lazily if needed."""

    return configure_logging()


def audit(operation: str, **fields) -> None:
    """Emit a sanitized info-level audit record (never include tokens)."""

    suffix = " ".join(f"{key}={value}" for key, value in sorted(fields.items()))
    get_logger().info("audit operation=%s %s", operation, suffix)
