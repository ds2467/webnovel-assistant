from types import SimpleNamespace
import subprocess

import pytest

import app.desktop as desktop
from app.desktop import ShellBridge, SingleInstanceGuard


class FakeKernel32:
    """Emulate the named-mutex API without opening a real desktop process."""

    def __init__(self, already_exists: bool):
        self.already_exists = already_exists
        self.closed = []

    def CreateMutexW(self, _security, _initial_owner, _name):
        return 7

    def GetLastError(self):
        return 183 if self.already_exists else 0

    def CloseHandle(self, handle):
        self.closed.append(handle)


class FakeWindow:
    """Record the native dialog kind without accessing the real desktop."""

    def __init__(self, selected):
        self.selected = selected
        self.dialog_kind = None
        self.destroyed = False

    def create_file_dialog(self, kind):
        self.dialog_kind = kind
        return self.selected

    def destroy(self):
        self.destroyed = True


def test_single_instance_guard_releases_acquired_mutex():
    kernel = FakeKernel32(already_exists=False)
    guard = SingleInstanceGuard(kernel)

    assert guard.acquire() is True
    guard.release()
    guard.release()
    assert kernel.closed == [7]


def test_single_instance_guard_rejects_second_process():
    kernel = FakeKernel32(already_exists=True)
    guard = SingleInstanceGuard(kernel)

    assert guard.acquire() is False
    assert kernel.closed == [7]


def test_shell_bootstrap_returns_credentials_without_url_transport():
    """Expose process credentials only through the explicit native bridge."""

    bridge = ShellBridge("startup-secret", "csrf-secret")

    assert bridge.get_bootstrap() == {
        "startupToken": "startup-secret",
        "csrfToken": "csrf-secret",
    }


def test_directory_selection_uses_folder_only_dialog(monkeypatch: pytest.MonkeyPatch):
    """Return the native folder selection and never accept an arbitrary path."""

    selected = "C:/Writing/Book"
    window = FakeWindow((selected,))
    bridge = ShellBridge("startup", "csrf")
    bridge.attach(window)
    monkeypatch.setattr("app.desktop.webview.FOLDER_DIALOG", 10)

    assert bridge.select_directory() == selected
    assert window.dialog_kind == 10


def test_directory_selection_before_window_attachment_fails_clearly():
    """Reject bridge calls that are not bound to the trusted desktop window."""

    with pytest.raises(RuntimeError, match="not attached"):
        ShellBridge("startup", "csrf").select_directory()

def test_shell_bridge_opens_only_http_links(monkeypatch):
    """Desktop bridge opens admin links in the system browser without about:blank."""
    opened: list[str] = []
    monkeypatch.setattr(
        "app.desktop.webbrowser.open",
        lambda url: opened.append(url) or True,
    )
    bridge = ShellBridge("startup", "csrf")

    assert bridge.open_external("http://127.0.0.1:8000/admin?ticket=abc") is True
    assert opened == ["http://127.0.0.1:8000/admin?ticket=abc"]

    for bad in ("about:blank", "javascript:alert(1)", "file:///C:/secret", ""):
        with pytest.raises(ValueError):
            bridge.open_external(bad)


def test_shell_bridge_quit_for_update_destroys_attached_window():
    """The updater asks the shell to close the window before swapping ShiMo.exe."""

    bridge = ShellBridge("startup", "csrf")
    assert bridge.quit_for_update() is False

    window = FakeWindow(None)
    bridge.attach(window)
    assert bridge.quit_for_update() is True
    assert window.destroyed is True


class FakeProcess:
    """Minimal stand-in for the spawned --run-central subprocess."""

    def __init__(self, alive: bool = True, wait_timeouts: tuple[float, ...] = ()):
        self.alive = alive
        self.terminated = 0
        self.killed = 0
        self.waited: list[float | None] = []
        self._wait_timeouts = list(wait_timeouts)

    def poll(self):
        return None if self.alive else 0

    def terminate(self):
        self.terminated += 1
        self.alive = False

    def kill(self):
        self.killed += 1
        self.alive = False

    def wait(self, timeout=None):
        self.waited.append(timeout)
        if self._wait_timeouts:
            pending = self._wait_timeouts.pop(0)
            if pending:
                raise subprocess.TimeoutExpired("ShiMo.exe", pending)
        return 0


def test_stop_spawned_local_central_terminates_and_awaits_child(monkeypatch):
    """The shared-extraction central child must be gone before the bootloader cleans _MEI."""

    proc = FakeProcess()
    monkeypatch.setattr(desktop, "_SPAWNED_CENTRAL", proc)

    desktop.stop_spawned_local_central(timeout=1.5)

    assert proc.terminated == 1
    assert proc.waited == [1.5]
    assert desktop._SPAWNED_CENTRAL is None


def test_stop_spawned_local_central_skips_already_exited_child(monkeypatch):
    proc = FakeProcess(alive=False)
    monkeypatch.setattr(desktop, "_SPAWNED_CENTRAL", proc)

    desktop.stop_spawned_local_central()

    assert proc.terminated == 0
    assert proc.waited == []


def test_stop_spawned_local_central_kills_after_timeout(monkeypatch):
    proc = FakeProcess(wait_timeouts=(1.0,))
    monkeypatch.setattr(desktop, "_SPAWNED_CENTRAL", proc)

    desktop.stop_spawned_local_central(timeout=1.0)

    assert proc.terminated == 1
    assert proc.killed == 1
    assert proc.waited == [1.0, 1.0]


def test_stop_spawned_local_central_never_raises(monkeypatch):
    class BrokenProcess(FakeProcess):
        def terminate(self):
            raise OSError("access denied")

    proc = BrokenProcess()
    monkeypatch.setattr(desktop, "_SPAWNED_CENTRAL", proc)

    desktop.stop_spawned_local_central()

    assert desktop._SPAWNED_CENTRAL is None


def _patch_desktop_main(monkeypatch, tmp_path, events: list[str], *, stop_error: bool = False):
    """Isolate main() from real window, server and single-instance mutex."""

    class FakeServer:
        def __init__(self, _app):
            self.url = "http://127.0.0.1:9"

        def start(self):
            events.append("server.start")

        def stop(self):
            events.append("server.stop")
            if stop_error:
                raise OSError("server stop failed")

    class FakeGuard:
        def acquire(self):
            return True

        def release(self):
            events.append("guard.release")

    monkeypatch.setenv("APP_MODE", "client")
    monkeypatch.setattr(desktop, "SingleInstanceGuard", lambda: FakeGuard())
    monkeypatch.setattr(desktop, "ensure_central_service", lambda _url: True)
    monkeypatch.setattr(
        desktop,
        "create_app",
        lambda *_a, **_k: SimpleNamespace(
            state=SimpleNamespace(client_session_service=None)
        ),
    )
    monkeypatch.setattr(desktop, "LocalServer", FakeServer)
    monkeypatch.setattr(
        desktop, "default_project_registry_path", lambda: tmp_path / "registry.json"
    )
    monkeypatch.setattr(desktop.webview, "create_window", lambda *_a, **_k: FakeWindow(None))
    monkeypatch.setattr(
        desktop.webview, "start", lambda **_k: events.append("webview.start")
    )
    proc = FakeProcess()
    monkeypatch.setattr(desktop, "_SPAWNED_CENTRAL", proc)
    return proc


def test_main_stops_spawned_central_on_close(monkeypatch, tmp_path):
    events: list[str] = []
    proc = _patch_desktop_main(monkeypatch, tmp_path, events)

    desktop.main([])

    assert events == ["server.start", "webview.start", "server.stop", "guard.release"]
    assert proc.terminated == 1
    assert desktop._SPAWNED_CENTRAL is None


def test_main_stops_spawned_central_even_if_server_stop_fails(monkeypatch, tmp_path):
    events: list[str] = []
    proc = _patch_desktop_main(monkeypatch, tmp_path, events, stop_error=True)

    with pytest.raises(OSError, match="server stop failed"):
        desktop.main([])

    assert events[-1] == "guard.release"
    assert proc.terminated == 1
    assert desktop._SPAWNED_CENTRAL is None

