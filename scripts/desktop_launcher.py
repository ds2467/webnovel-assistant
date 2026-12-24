"""Entry point used by PyInstaller to build the standalone desktop executable."""

import multiprocessing
import os
import traceback
from pathlib import Path

from app.desktop import main


def _write_startup_error() -> None:
    """Record unexpected startup failures for windowed builds (no console output)."""

    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    target = base / "ShimoWritingWorkbench" / "startup-error.log"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(traceback.format_exc(), "utf-8")
    except OSError:
        pass


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        main()
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001 - last-resort diagnostics for packaged builds
        _write_startup_error()
        raise