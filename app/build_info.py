"""Build metadata exposed to the in-app updater.

Normal source runs report build number 0. Packaged builds are produced by
``scripts/build_desktop.py``, which writes ``app/_build_info.py`` (ignored by
git) right before PyInstaller runs so each executable carries the build number
of the release it was published from.
"""

from __future__ import annotations

try:  # pragma: no cover - exercised only in packaged / CI builds
    from app._build_info import (  # type: ignore[attr-defined]
        BUILD_COMMIT,
        BUILD_NUMBER,
        BUILD_TIME,
    )
except ImportError:  # pragma: no cover - default for source checkouts and tests
    BUILD_NUMBER = 0
    BUILD_COMMIT = ""
    BUILD_TIME = ""