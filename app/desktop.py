"""Secure local desktop entry point for the writing workbench."""

import secrets
import socket
import threading
import time
from typing import Any

import uvicorn
import webview

from app.bootstrap import create_app

WINDOW_WIDTH = 1440
WINDOW_HEIGHT = 960
MIN_WINDOW_WIDTH = 1024
MIN_WINDOW_HEIGHT = 700
SERVER_START_TIMEOUT_SECONDS = 10
SERVER_STOP_TIMEOUT_SECONDS = 5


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
    """Start the local API, create the trusted window, and clean up on exit."""

    startup_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    server = LocalServer(create_app(startup_token, csrf_token))
    server.start()
    bridge = ShellBridge(startup_token, csrf_token)
    try:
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
        server.stop()


if __name__ == "__main__":
    main()
