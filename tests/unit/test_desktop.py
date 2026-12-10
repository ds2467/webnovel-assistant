import pytest

from app.desktop import ShellBridge


class FakeWindow:
    """Record the native dialog kind without accessing the real desktop."""

    def __init__(self, selected):
        self.selected = selected
        self.dialog_kind = None

    def create_file_dialog(self, kind):
        self.dialog_kind = kind
        return self.selected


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
