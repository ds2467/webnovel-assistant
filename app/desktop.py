"""Secure local desktop entry point for the writing workbench."""

import ctypes
import os
import secrets
import socket
import threading
import time
from typing import Any

import uvicorn
import webview

from app.bootstrap import create_app, default_project_registry_path

WINDOW_WIDTH = 1440
WINDOW_HEIGHT = 960
MIN_WINDOW_WIDTH = 1024
MIN_WINDOW_HEIGHT = 700
SERVER_START_TIMEOUT_SECONDS = 10
SERVER_STOP_TIMEOUT_SECONDS = 5
APP_MUTEX_NAME = r"Local\ShimoWritingWorkbench"
ERROR_ALREADY_EXISTS = 183


class SingleInstanceGuard:
    """Hold one Windows named mutex for the writable desktop process."""

    def __init__(self, kernel32: Any | None = None):
        self._kernel32 = kernel32
        self._handle: int | None = None

    def acquire(self) -> bool:
        """Acquire the application mutex or report an existing instance."""

        if os.name != "nt" and self._kernel32 is None:
            return True
        if self._kernel32 is None:
            self._kernel32 = ctypes.windll.kernel32
            self._kernel32.CreateMutexW.restype = ctypes.c_void_p
            self._kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = self._kernel32.CreateMutexW(None, False, APP_MUTEX_NAME)
        if not handle:
            raise RuntimeError("Unable to create the application instance mutex")
        if self._kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            self._kernel32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        """Release the mutex only when this process acquired it."""

        if self._handle is not None and self._kernel32 is not None:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None


class ShellBridge:
    """Expose only session bootstrap and native directory selection to JavaScript."""

    def __init__(self, startup_token: str, csrf_token: str):
        self._startup_token = startup_token
        self._csrf_token = csrf_token
        self._window: Any = None

    def attach(self, window: Any) -> None:
        """Attach the single trusted application window after creation."""

        self._window = window

    def get_bootstrap(self) -> dict[str, str]:
        """Return process credentials through the bridge, never through a URL."""

        return {"startupToken": self._startup_token, "csrfToken": self._csrf_token}

    def select_directory(self) -> str | None:
        """Open a folder-only native dialog and return the selected directory."""

        if self._window is None:
            raise RuntimeError("Desktop window is not attached")
        selected = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        return str(selected[0]) if selected else None


class LocalServer:
    """Run one access-log-free FastAPI server on an ephemeral loopback port."""

    def __init__(self, app: Any):
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.bind(("127.0.0.1", 0))
        self._socket.listen(100)
        self._port = self._socket.getsockname()[1]
        config = uvicorn.Config(app, log_level="warning", access_log=False)
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._run, name="workbench-http", daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    def start(self) -> None:
        """Start the HTTP thread and fail clearly if it cannot bind."""

        self._thread.start()
        deadline = time.monotonic() + SERVER_START_TIMEOUT_SECONDS
        while not self._server.started and time.monotonic() < deadline:
            if not self._thread.is_alive():
                raise RuntimeError("Local workbench server stopped during startup")
            time.sleep(0.02)
        if not self._server.started:
            raise RuntimeError("Local workbench server did not start")

    def stop(self) -> None:
        """Request graceful server shutdown and release the listening socket."""

        self._server.should_exit = True
        if self._thread.is_alive():
            self._thread.join(timeout=SERVER_STOP_TIMEOUT_SECONDS)
        self._socket.close()

    def _run(self) -> None:
        self._server.run(sockets=[self._socket])


def main() -> None:
    """Start one writable desktop instance and clean up all process resources."""

    guard = SingleInstanceGuard()
    if not guard.acquire():
        raise SystemExit("已有拾墨工作台在运行，请使用现有窗口。")
    server: LocalServer | None = None
    try:
        startup_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        server = LocalServer(
            create_app(startup_token, csrf_token, default_project_registry_path())
        )
        server.start()
        bridge = ShellBridge(startup_token, csrf_token)
        window = webview.create_window(
            "拾墨 · 创作工作台",
            f"{server.url}/workbench.html",
            js_api=bridge,
            width=WINDOW_WIDTH,
            height=WINDOW_HEIGHT,
            min_size=(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT),
        )
        bridge.attach(window)
        webview.start(debug=False)
    finally:
        if server is not None:
            server.stop()
        guard.release()


if __name__ == "__main__":
    main()
