"""Secure local desktop entry point for the writing workbench."""

import argparse
import ctypes
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

import uvicorn
import webview

from app.bootstrap import create_app, default_project_registry_path, get_app_mode

WINDOW_WIDTH = 1440
WINDOW_HEIGHT = 960
MIN_WINDOW_WIDTH = 1024
MIN_WINDOW_HEIGHT = 700
SERVER_START_TIMEOUT_SECONDS = 10
SERVER_STOP_TIMEOUT_SECONDS = 5
CENTRAL_STOP_TIMEOUT_SECONDS = 5.0
CENTRAL_HEALTH_TIMEOUT_SECONDS = 1.0
CENTRAL_START_TIMEOUT_SECONDS = 25.0
LOCAL_CENTRAL_HOSTS = {"127.0.0.1", "localhost"}
IS_FROZEN = bool(getattr(sys, "frozen", False))
PROJECT_ROOT = (
    Path(sys.executable).resolve().parent
    if IS_FROZEN
    else Path(__file__).resolve().parent.parent
)
RUN_CENTRAL_FLAG = "--run-central"
DEFAULT_APP_MODE = "client"
DEFAULT_CENTRAL_URL = "http://127.0.0.1:8000"
APP_MUTEX_NAME = r"Local\ShimoWritingWorkbench"
ERROR_ALREADY_EXISTS = 183
# 由当前桌面进程拉起的本机中心服务（退出时需回收，见 stop_spawned_local_central）。
_SPAWNED_CENTRAL: subprocess.Popen | None = None


def central_health_ok(
    central_url: str, timeout: float = CENTRAL_HEALTH_TIMEOUT_SECONDS
) -> bool:
    """Return True only when the configured central service answers its health check."""

    url = (central_url or "").strip().rstrip("/")
    if not url:
        return False
    try:
        with urllib.request.urlopen(f"{url}/api/central/health", timeout=timeout) as response:
            if response.status != 200:
                return False
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return False
    data = payload.get("data") if isinstance(payload, dict) else None
    return isinstance(data, dict) and data.get("status") == "ok"


def central_creationflags() -> int:
    """Return Windows flags that keep the background central service windowless."""

    if os.name != "nt":
        return 0
    # 只使用 CREATE_NO_WINDOW；它若与 DETACHED_PROCESS 同时传入会被 Windows 忽略，进而弹出黑色控制台窗口。
    return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def _central_interpreter() -> Path | None:
    """Resolve the interpreter that can run ``-m app.serve_central``.

    Packaged executables (e.g. PyInstaller onefile) have ``sys.executable``
    pointing at the app binary, not a Python interpreter, so ``-m`` fails.
    In that case the exe itself is returned and re-launched with
    ``--run-central`` (see ``spawn_local_central``).
    """

    if IS_FROZEN:
        return Path(sys.executable)
    override = os.environ.get("SHIMO_CENTRAL_PYTHON", "").strip()
    if override:
        candidate = Path(override)
        return candidate if candidate.is_file() else None
    executable = Path(sys.executable)
    name = executable.name.lower()
    if name.startswith("python"):
        if name == "pythonw.exe":
            # Use the sibling console interpreter so .venv dependencies are visible.
            console_python = executable.with_name("python.exe")
            return console_python if console_python.is_file() else None
        return executable
    candidates = [
        PROJECT_ROOT / ".venv" / "Scripts" / "python.exe",
        executable.parent / ".venv" / "Scripts" / "python.exe",
        PROJECT_ROOT / ".venv" / "bin" / "python",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def spawn_local_central(
    central_url: str, data_dir: Path | None = None
) -> subprocess.Popen | None:
    """Start the central service in a background process for a loopback HTTP URL."""

    try:
        parsed = urllib.parse.urlsplit((central_url or "").strip())
        host = (parsed.hostname or "").lower()
        port = parsed.port or 80
    except ValueError:
        return None
    if parsed.scheme != "http" or host not in LOCAL_CENTRAL_HOSTS:
        return None
    target_dir = (
        Path(data_dir)
        if data_dir is not None
        else default_project_registry_path().parent / "central"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    executable = _central_interpreter()
    if executable is None:
        with open(target_dir / "central.log", "ab") as log_file:
            log_file.write(
                f"cannot start local central: no usable Python interpreter for {sys.executable}\n".encode("utf-8")
            )
        return None
    if IS_FROZEN:
        command = [
            str(executable),
            RUN_CENTRAL_FLAG,
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--data-dir",
            str(target_dir),
            "--standalone",
        ]
    else:
        command = [
            str(executable),
            "-m",
            "app.serve_central",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--data-dir",
            str(target_dir),
            "--standalone",
        ]
    creationflags = central_creationflags()
    global _SPAWNED_CENTRAL
    with open(target_dir / "central.log", "ab") as log_file:
        process = subprocess.Popen(
            command,
            cwd=str(target_dir if IS_FROZEN else PROJECT_ROOT),
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
            close_fds=True,
        )
    _SPAWNED_CENTRAL = process
    return process


def stop_spawned_local_central(timeout: float = CENTRAL_STOP_TIMEOUT_SECONDS) -> None:
    """Terminate the loopback central service spawned by this desktop process.

    Packaged onefile builds share a single PyInstaller extraction directory with
    their re-launched ``--run-central`` child. If that child is still running
    when the window closes, the bootloader cannot delete the temporary directory
    and shows a "Failed to remove temporary directory" warning, so the child is
    terminated and awaited before the desktop process exits.
    """

    global _SPAWNED_CENTRAL
    process = _SPAWNED_CENTRAL
    _SPAWNED_CENTRAL = None
    if process is None:
        return
    try:
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=timeout)
    except Exception:  # noqa: BLE001 - cleanup must never raise or block exit
        pass


def ensure_central_service(
    central_url: str, timeout: float = CENTRAL_START_TIMEOUT_SECONDS
) -> bool:
    """Reuse a healthy central service or start it locally for loopback URLs."""

    if central_health_ok(central_url):
        return True
    process = spawn_local_central(central_url)
    if process is None:
        return False
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if central_health_ok(central_url):
            return True
        if process.poll() is not None:
            return False
        time.sleep(0.1)
    return central_health_ok(central_url)


def parse_launch_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse desktop launch options that select personal or client account mode."""

    parser = argparse.ArgumentParser(prog="shimo-desktop")
    parser.add_argument(
        "--app-mode",
        choices=("personal", "client"),
        default=None,
        help="启动模式；未指定时沿用 APP_MODE 环境变量，默认 client（需登录账号）",
    )
    parser.add_argument(
        "--central-url",
        default=None,
        help=f"中心服务地址（客户端模式使用），默认 {DEFAULT_CENTRAL_URL}",
    )
    parser.add_argument(
        "--no-auto-central",
        action="store_true",
        help="客户端模式下不自动拉起本机中心服务",
    )
    parser.add_argument(
        "--keep-session",
        action="store_true",
        help="启动时保留上次本地登录会话（默认每次启动先清空本地会话，再由登录页凭自动登录 cookie 恢复登录）",
    )
    return parser.parse_args(argv)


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
    """Expose only session bootstrap, directory selection and safe external links."""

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

    def open_external(self, url: str) -> bool:
        """Open an http(s) URL in the system browser without about:blank popups."""

        target = str(url or "").strip()
        parsed = urllib.parse.urlparse(target)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Only http/https links can be opened externally")
        return bool(webbrowser.open(parsed.geturl()))

    def quit_for_update(self) -> bool:
        """Destroy the window so the staged updater can replace this executable."""

        if self._window is None:
            return False
        self._window.destroy()
        return True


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


def _notify_already_running() -> None:
    """Explain why a second launch exits without starting another window."""

    message = "已有拾墨工作台在运行，请使用现有窗口。"
    if IS_FROZEN and os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(None, message, "拾墨 · 创作工作台", 0x40)
            return
        except Exception:  # noqa: BLE001 - notification must never raise
            pass
    print(message)


def _run_central_cli(argv: list[str]) -> None:
    """Run the bundled central service inside this executable (frozen builds)."""

    from app.serve_central import main as serve_central_main

    serve_central_main(argv)


def _ensure_standard_streams() -> None:
    """Windowed builds have no console; point sys.stdout/stderr at devnull."""

    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def main(argv: list[str] | None = None) -> None:
    """Start one writable desktop instance and clean up all process resources."""

    _ensure_standard_streams()
    args_list = list(sys.argv[1:] if argv is None else argv)
    if RUN_CENTRAL_FLAG in args_list:
        index = args_list.index(RUN_CENTRAL_FLAG)
        _run_central_cli(args_list[index + 1:])
        return
    args = parse_launch_args(args_list)
    # Acquire the single-instance mutex before spawning the background central
    # service; otherwise two rapid launches can both start one and race on the DB.
    guard = SingleInstanceGuard()
    if not guard.acquire():
        _notify_already_running()
        raise SystemExit(1)
    try:
        if args.app_mode:
            os.environ["APP_MODE"] = args.app_mode
        elif not os.environ.get("APP_MODE", "").strip():
            os.environ["APP_MODE"] = DEFAULT_APP_MODE
        mode = get_app_mode()
        if mode == "client":
            central_url = (
                args.central_url
                or os.environ.get("SHIMO_CENTRAL_URL", "").strip()
                or DEFAULT_CENTRAL_URL
            )
            os.environ["SHIMO_CENTRAL_URL"] = central_url
            if not args.no_auto_central:
                ensure_central_service(central_url)
        server: LocalServer | None = None
        startup_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        app = create_app(startup_token, csrf_token, default_project_registry_path())
        if mode == "client" and not args.keep_session:
            session_service = getattr(
                getattr(app, "state", None), "client_session_service", None
            )
            if session_service is not None:
                session_service.clear_local_sessions()
        server = LocalServer(app)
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
        # Persist localStorage/cookies (editor preferences, sidebar state, admin ticket)
        # across restarts, stored next to the workbench application data.
        webview_storage = default_project_registry_path().parent / "webview"
        webview_storage.mkdir(parents=True, exist_ok=True)
        webview.start(
            debug=False,
            private_mode=False,
            storage_path=str(webview_storage),
        )
    finally:
        # 任一步清理失败都不能跳过后续清理：本机中心子进程共享 onefile 解压目录，
        # 它若仍存活，PyInstaller 退出时会弹「Failed to remove temporary directory」。
        try:
            if "server" in locals() and server is not None:
                server.stop()
        finally:
            try:
                stop_spawned_local_central()
            finally:
                guard.release()


if __name__ == "__main__":
    main()
