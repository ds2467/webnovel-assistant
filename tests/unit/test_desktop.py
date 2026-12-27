import pytest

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

