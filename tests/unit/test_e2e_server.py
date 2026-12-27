from pathlib import Path

from tests.e2e import server


def test_e2e_server_uses_explicit_isolated_app_data(monkeypatch, tmp_path: Path):
    captured = {}
    app_data = tmp_path / "app-data"
    registry = tmp_path / "registry" / "projects.json"
    monkeypatch.setenv("WORKBENCH_TEST_STARTUP_TOKEN", "startup")
    monkeypatch.setenv("WORKBENCH_TEST_CSRF_TOKEN", "csrf")
    monkeypatch.setenv("WORKBENCH_TEST_APP_DATA", str(app_data))
    monkeypatch.setenv("WORKBENCH_TEST_REGISTRY", str(registry))
    monkeypatch.setattr("sys.argv", ["server.py", "--port", "54931"])

    def fake_create_app(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(server, "create_app", fake_create_app)
    monkeypatch.setattr(server.uvicorn, "run", lambda *args, **kwargs: None)

    server.main()

    assert captured["app_data_dir"] == app_data
    assert captured["project_registry_path"] == registry
