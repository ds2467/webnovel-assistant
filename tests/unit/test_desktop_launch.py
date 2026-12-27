"""Desktop launch options: client-mode shortcut and local central service startup."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import app.desktop as desktop
from app.bootstrap import create_app, get_app_mode


class FakeProcess:
    """Minimal subprocess stand-in that exposes only the poll() contract."""

    def __init__(self, returncode=None):
        self.returncode = returncode

    def poll(self):
        return self.returncode


def test_invalid_app_mode_fails_fast_instead_of_personal_fallback(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("APP_MODE", "production")
    with pytest.raises(ValueError, match="APP_MODE"):
        get_app_mode()

    with pytest.raises(ValueError, match="app_mode"):
        create_app(
            app_mode="production",
            app_data_dir=tmp_path / "app-data",
            project_registry_path=tmp_path / "projects.json",
        )


def test_parse_launch_args_selects_client_mode_and_central_url():
    args = desktop.parse_launch_args(
        ["--app-mode", "client", "--central-url", "http://127.0.0.1:8000"]
    )

    assert args.app_mode == "client"
    assert args.central_url == "http://127.0.0.1:8000"
    assert args.no_auto_central is False


def test_parse_launch_args_defaults_keep_auto_login_and_personal_flag():
    args = desktop.parse_launch_args([])

    assert args.app_mode is None
    assert args.central_url is None
    assert args.no_auto_central is False
    assert args.keep_session is False


def test_main_applies_client_launch_args_before_building_the_app(monkeypatch):
    captured = {}
    events = []
    monkeypatch.delenv("APP_MODE", raising=False)
    monkeypatch.delenv("SHIMO_CENTRAL_URL", raising=False)

    class FakeGuard:
        def acquire(self):
            events.append("acquire")
            return True

        def release(self):
            events.append("release")

    class FakeServer:
        url = "http://127.0.0.1:9999"

        def __init__(self, app):
            captured["server_app"] = app

        def start(self):
            events.append("server.start")

        def stop(self):
            events.append("server.stop")

    class FakeBridge:
        def __init__(self, startup_token, csrf_token):
            self.tokens = (startup_token, csrf_token)

        def attach(self, window):
            events.append("bridge.attach")

    def fake_ensure_central(url):
        captured["central_url"] = url
        events.append("ensure-central")
        return True

    def fake_create_app(*args):
        captured["app_mode"] = get_app_mode()
        captured["env_url"] = desktop.os.environ.get("SHIMO_CENTRAL_URL")
        return object()

    monkeypatch.setattr(desktop, "SingleInstanceGuard", FakeGuard)
    monkeypatch.setattr(desktop, "LocalServer", FakeServer)
    monkeypatch.setattr(desktop, "ShellBridge", FakeBridge)
    monkeypatch.setattr(desktop, "create_app", fake_create_app)
    monkeypatch.setattr(desktop, "ensure_central_service", fake_ensure_central)
    monkeypatch.setattr(desktop.webview, "create_window", lambda *args, **kwargs: object())
    monkeypatch.setattr(desktop.webview, "start", lambda **kwargs: events.append("webview.start"))

    desktop.main(["--app-mode", "client", "--central-url", "http://127.0.0.1:8000"])

    assert captured["central_url"] == "http://127.0.0.1:8000"
    assert captured["app_mode"] == "client"
    assert captured["env_url"] == "http://127.0.0.1:8000"
    assert events == [
        "acquire",
        "ensure-central",
        "server.start",
        "bridge.attach",
        "webview.start",
        "server.stop",
        "release",
    ]


def test_main_default_selection_is_login_mode_and_clears_previous_session(monkeypatch):
    events = []
    monkeypatch.delenv("APP_MODE", raising=False)
    monkeypatch.delenv("SHIMO_CENTRAL_URL", raising=False)

    class FakeGuard:
        def acquire(self):
            events.append("acquire")
            return True

        def release(self):
            events.append("release")

    class FakeSessionService:
        def clear_local_sessions(self):
            events.append("clear-sessions")

    class FakeState:
        client_session_service = FakeSessionService()

    class FakeApp:
        state = FakeState()

    class FakeServer:
        url = "http://127.0.0.1:9998"

        def __init__(self, app):
            events.append(("server", app))

        def start(self):
            events.append("server.start")

        def stop(self):
            events.append("server.stop")

    class FakeBridge:
        def __init__(self, startup_token, csrf_token):
            pass

        def attach(self, window):
            events.append("bridge.attach")

    captured = {}

    def fake_create_app(*args):
        captured["app_mode"] = get_app_mode()
        captured["central_url"] = desktop.os.environ.get("SHIMO_CENTRAL_URL")
        events.append("create_app")
        return FakeApp()

    monkeypatch.setattr(desktop, "SingleInstanceGuard", FakeGuard)
    monkeypatch.setattr(desktop, "LocalServer", FakeServer)
    monkeypatch.setattr(desktop, "ShellBridge", FakeBridge)
    monkeypatch.setattr(desktop, "create_app", fake_create_app)
    monkeypatch.setattr(
        desktop, "ensure_central_service", lambda url: events.append(("ensure", url)) or True
    )
    monkeypatch.setattr(desktop.webview, "create_window", lambda *args, **kwargs: object())
    monkeypatch.setattr(desktop.webview, "start", lambda **kwargs: events.append("webview.start"))

    desktop.main([])

    assert captured["app_mode"] == "client"
    assert captured["central_url"] == "http://127.0.0.1:8000"
    assert events[:4] == [
        "acquire",
        ("ensure", "http://127.0.0.1:8000"),
        "create_app",
        "clear-sessions",
    ]
    assert events[4][0] == "server"
    assert events[5:] == [
        "server.start",
        "bridge.attach",
        "webview.start",
        "server.stop",
        "release",
    ]


def test_main_keep_session_preserves_previous_login(monkeypatch):
    events = []
    monkeypatch.delenv("APP_MODE", raising=False)

    class FakeGuard:
        def acquire(self):
            return True

        def release(self):
            pass

    class FakeSessionService:
        def clear_local_sessions(self):
            events.append("clear-sessions")

    class FakeState:
        client_session_service = FakeSessionService()

    class FakeApp:
        state = FakeState()

    class FakeServer:
        url = "http://127.0.0.1:9999"

        def __init__(self, app):
            pass

        def start(self):
            pass

        def stop(self):
            pass

    class FakeBridge:
        def __init__(self, startup_token, csrf_token):
            pass

        def attach(self, window):
            pass

    monkeypatch.setattr(desktop, "SingleInstanceGuard", FakeGuard)
    monkeypatch.setattr(desktop, "LocalServer", FakeServer)
    monkeypatch.setattr(desktop, "ShellBridge", FakeBridge)
    monkeypatch.setattr(desktop, "create_app", lambda *args: FakeApp())
    monkeypatch.setattr(desktop, "ensure_central_service", lambda url: True)
    monkeypatch.setattr(desktop.webview, "create_window", lambda *args, **kwargs: object())
    monkeypatch.setattr(desktop.webview, "start", lambda **kwargs: None)

    desktop.main(["--keep-session"])

    assert events == []


def test_main_skips_central_startup_in_explicit_personal_mode(monkeypatch):
    events = []
    monkeypatch.delenv("APP_MODE", raising=False)
    monkeypatch.delenv("SHIMO_CENTRAL_URL", raising=False)

    class FakeGuard:
        def acquire(self):
            return True

        def release(self):
            pass

    class FakeServer:
        url = "http://127.0.0.1:9999"

        def __init__(self, app):
            pass

        def start(self):
            pass

        def stop(self):
            pass

    class FakeBridge:
        def __init__(self, startup_token, csrf_token):
            pass

        def attach(self, window):
            pass

    monkeypatch.setattr(desktop, "SingleInstanceGuard", FakeGuard)
    monkeypatch.setattr(desktop, "LocalServer", FakeServer)
    monkeypatch.setattr(desktop, "ShellBridge", FakeBridge)
    monkeypatch.setattr(desktop, "create_app", lambda *args: object())
    monkeypatch.setattr(
        desktop, "ensure_central_service", lambda url: events.append(("ensure", url)) or True
    )
    monkeypatch.setattr(desktop.webview, "create_window", lambda *args, **kwargs: object())
    monkeypatch.setattr(desktop.webview, "start", lambda **kwargs: None)

    desktop.main(["--app-mode", "personal"])

    assert events == []


def test_spawn_local_central_skips_remote_and_https_urls(tmp_path):
    assert desktop.spawn_local_central("http://192.168.1.20:8000", tmp_path) is None
    assert desktop.spawn_local_central("https://127.0.0.1:8000", tmp_path) is None
    assert desktop.spawn_local_central("", tmp_path) is None


def test_spawn_local_central_launches_serve_central_for_loopback(monkeypatch, tmp_path):
    calls = {}

    class FakePopen:
        def __init__(self, command, **kwargs):
            calls["command"] = command
            calls["kwargs"] = kwargs

    monkeypatch.setattr(desktop.subprocess, "Popen", FakePopen)

    process = desktop.spawn_local_central("http://localhost:8000", tmp_path)

    assert isinstance(process, FakePopen)
    command = calls["command"]
    assert Path(command[0]).name.lower() in ("python.exe", "python")
    assert command[1:10] == [
        "-m",
        "app.serve_central",
        "--host",
        "127.0.0.1",
        "--port",
        "8000",
        "--data-dir",
        str(tmp_path),
        "--standalone",
    ]
    assert calls["kwargs"]["cwd"] == str(desktop.PROJECT_ROOT)
    assert calls["kwargs"]["stdin"] is subprocess.DEVNULL
    assert (tmp_path / "central.log").is_file()


def test_spawn_local_central_uses_venv_console_python_for_dependencies(monkeypatch, tmp_path):
    calls = {}

    class FakePopen:
        def __init__(self, command, **kwargs):
            calls["command"] = command

    venv_dir = tmp_path / "venv" / "Scripts"
    venv_dir.mkdir(parents=True)
    venv_pythonw = venv_dir / "pythonw.exe"
    venv_pythonw.write_text("", encoding="utf-8")
    venv_python = venv_dir / "python.exe"
    venv_python.write_text("", encoding="utf-8")
    # 基础解释器缺少 venv 的 site-packages（uvicorn 等），不能替代虚拟环境解释器。
    base_dir = tmp_path / "base"
    base_dir.mkdir()
    (base_dir / "python.exe").write_text("", encoding="utf-8")

    monkeypatch.setattr(desktop.sys, "executable", str(venv_pythonw))
    monkeypatch.setattr(desktop.sys, "base_prefix", str(base_dir))
    monkeypatch.setattr(desktop.subprocess, "Popen", FakePopen)

    desktop.spawn_local_central("http://127.0.0.1:8000", tmp_path / "data")

    assert calls["command"][0] == str(venv_python)


def test_central_creationflags_hides_console_on_windows(monkeypatch):
    monkeypatch.setattr(desktop.os, "name", "nt")

    flags = desktop.central_creationflags()

    assert flags == getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    assert not (flags & getattr(subprocess, "DETACHED_PROCESS", 0x00000008))


def test_central_creationflags_is_zero_off_windows(monkeypatch):
    monkeypatch.setattr(desktop.os, "name", "posix")

    assert desktop.central_creationflags() == 0


def test_spawn_local_central_passes_windowless_flags_to_process(monkeypatch, tmp_path):
    calls = {}

    class FakePopen:
        def __init__(self, command, **kwargs):
            calls["kwargs"] = kwargs

    monkeypatch.setattr(desktop, "central_creationflags", lambda: 0x08000000)
    monkeypatch.setattr(desktop.subprocess, "Popen", FakePopen)

    desktop.spawn_local_central("http://127.0.0.1:8000", tmp_path)

    assert calls["kwargs"]["creationflags"] == 0x08000000


def test_ensure_central_service_reuses_running_service(monkeypatch):
    monkeypatch.setattr(desktop, "central_health_ok", lambda url: True)
    monkeypatch.setattr(
        desktop,
        "spawn_local_central",
        lambda url: (_ for _ in ()).throw(AssertionError("should not spawn")),
    )

    assert desktop.ensure_central_service("http://127.0.0.1:8000") is True


def test_ensure_central_service_spawns_and_waits_for_health(monkeypatch):
    probes = iter([False, False, True])
    spawned = []
    monkeypatch.setattr(desktop, "central_health_ok", lambda url: next(probes))
    monkeypatch.setattr(
        desktop, "spawn_local_central", lambda url: spawned.append(url) or FakeProcess()
    )
    monkeypatch.setattr(desktop.time, "sleep", lambda seconds: None)

    assert desktop.ensure_central_service("http://127.0.0.1:8000") is True
    assert spawned == ["http://127.0.0.1:8000"]


def test_invalid_central_port_is_reported_as_unavailable(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(desktop, "central_health_ok", lambda _url: False)

    assert desktop.spawn_local_central("http://127.0.0.1:not-a-port", tmp_path) is None
    assert desktop.ensure_central_service("http://127.0.0.1:not-a-port", timeout=0) is False


def test_ensure_central_service_reports_failure_when_process_exits(monkeypatch):
    monkeypatch.setattr(desktop, "central_health_ok", lambda url: False)
    monkeypatch.setattr(desktop, "spawn_local_central", lambda url: FakeProcess(returncode=1))

    assert desktop.ensure_central_service("http://127.0.0.1:8000") is False


def test_ensure_central_service_leaves_remote_service_unavailable(monkeypatch):
    monkeypatch.setattr(desktop, "central_health_ok", lambda url: False)
    monkeypatch.setattr(desktop, "spawn_local_central", lambda url: None)

    assert desktop.ensure_central_service("http://192.168.1.20:8000") is False


def test_central_health_ok_matches_running_central_service(tmp_path):
    app = create_app(app_mode="central", server_data_dir=tmp_path / "central")
    server = desktop.LocalServer(app)
    try:
        server.start()
        assert desktop.central_health_ok(server.url) is True
    finally:
        server.stop()