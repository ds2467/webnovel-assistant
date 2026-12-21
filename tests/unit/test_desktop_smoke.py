"""Desktop shell smoke: loopback server + shell bridge credentials serve the built UI."""

from __future__ import annotations

from urllib.request import urlopen

from app.bootstrap import create_app
from app.desktop import LocalServer, ShellBridge


def test_desktop_shell_starts_local_server_and_serves_built_workbench(tmp_path):
    startup = "smoke-startup-token"
    csrf = "smoke-csrf-token"
    app = create_app(
        startup_token=startup,
        csrf_token=csrf,
        project_registry_path=tmp_path / "projects.json",
        app_data_dir=tmp_path / "app-data",
    )
    server = LocalServer(app)
    try:
        server.start()
        with urlopen(f"{server.url}/workbench.html", timeout=5) as response:
            assert response.status == 200
            html = response.read().decode("utf-8")
        assert "<div id=\"root\">" in html or "workbench" in html.lower()
        # The desktop window only receives credentials through the native bridge.
        bridge = ShellBridge(startup, csrf)
        assert bridge.get_bootstrap() == {"startupToken": startup, "csrfToken": csrf}
    finally:
        server.stop()