"""Frozen/packaged desktop behavior: bundled UI root, central re-launch and CLI dispatch."""

from __future__ import annotations

import subprocess
from pathlib import Path

import app.desktop as desktop
import app.serve_central as serve_central
from app import ui


def test_ui_root_resolves_bundle_directory_when_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(ui.sys, "frozen", True, raising=False)
    monkeypatch.setattr(ui.sys, "_MEIPASS", str(tmp_path), raising=False)

    assert ui._resolve_ui_root() == tmp_path / "app" / "static"


def test_ui_root_uses_source_directory_when_not_frozen(monkeypatch):
    monkeypatch.delattr(ui.sys, "frozen", raising=False)

    assert ui._resolve_ui_root() == Path(ui.__file__).resolve().parent / "static"


def test_spawn_local_central_relaunches_frozen_exe_with_run_central(monkeypatch, tmp_path):
    calls = {}

    class FakePopen:
        def __init__(self, command, **kwargs):
            calls["command"] = command
            calls["kwargs"] = kwargs

    exe = tmp_path / "ShimoWorkbench.exe"
    exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(desktop, "IS_FROZEN", True)
    monkeypatch.setattr(desktop.sys, "executable", str(exe))
    monkeypatch.setattr(desktop.subprocess, "Popen", FakePopen)

    process = desktop.spawn_local_central("http://127.0.0.1:8000", tmp_path / "data")

    assert isinstance(process, FakePopen)
    assert calls["command"] == [
        str(exe),
        "--run-central",
        "--host",
        "127.0.0.1",
        "--port",
        "8000",
        "--data-dir",
        str(tmp_path / "data"),
        "--standalone",
    ]
    assert calls["kwargs"]["cwd"] == str(tmp_path / "data")
    assert calls["kwargs"]["stdin"] is subprocess.DEVNULL


def test_main_dispatches_run_central_flag_to_central_service(monkeypatch):
    received = {}
    monkeypatch.setattr(serve_central, "main", lambda argv=None: received.setdefault("argv", argv))

    desktop.main(["--run-central", "--port", "18000", "--data-dir", "D:/ShimoServer/data"])

    assert received["argv"] == ["--port", "18000", "--data-dir", "D:/ShimoServer/data"]


def test_serve_central_main_accepts_explicit_argv(monkeypatch, tmp_path):
    captured = {}

    class FakeApp:
        class State:
            setup_token = "token"

        state = State()

    monkeypatch.setattr(serve_central, "create_app", lambda **kwargs: FakeApp())
    monkeypatch.setattr(
        serve_central.uvicorn,
        "run",
        lambda app, **kwargs: captured.update(kwargs),
    )

    serve_central.main(
        ["--host", "127.0.0.1", "--port", "18001", "--data-dir", str(tmp_path / "central")]
    )

    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 18001
    assert captured["proxy_headers"] is False