"""In-app updater: release parsing, update checks, verified downloads and apply staging."""

from __future__ import annotations

import hashlib
import json
import subprocess
import urllib.error

import pytest
from fastapi.testclient import TestClient

import app.updater as updater
from app.bootstrap import create_app
from app.models import WorkbenchError
from app.updater import UpdateService


@pytest.fixture(autouse=True)
def _allow_simulated_windows_install(monkeypatch):
    """These tests simulate a frozen Windows desktop build on any CI platform."""

    if updater.os.name != "nt":
        monkeypatch.setattr(
            updater.UpdateService, "can_install", lambda self: self._frozen
        )



class FakeResponse:
    """Minimal context-managed HTTP response with chunked reads."""

    def __init__(self, data: bytes = b""):
        self._data = data
        self._pos = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            chunk = self._data[self._pos:]
            self._pos = len(self._data)
            return chunk
        chunk = self._data[self._pos:self._pos + size]
        self._pos += len(chunk)
        return chunk


def _release_payload(
    tag: str = "v9.9.9-build.5",
    *,
    exe_bytes: bytes = b"MZ" + b"0" * 16,
    digest: str | None = None,
    include_checksum_asset: bool = False,
) -> dict:
    asset = {
        "name": "ShiMo.exe",
        "size": len(exe_bytes),
        "browser_download_url": "https://example.invalid/ShiMo.exe",
    }
    if digest is not None:
        asset["digest"] = f"sha256:{digest}"
    assets = [asset]
    if include_checksum_asset:
        assets.append({
            "name": "ShiMo.exe.sha256",
            "size": 80,
            "browser_download_url": "https://example.invalid/ShiMo.exe.sha256",
        })
    return {
        "tag_name": tag,
        "name": f"拾墨 {tag}",
        "body": "修复了一些问题",
        "published_at": "2026-12-27T01:00:00Z",
        "html_url": "https://github.com/ds2467/webnovel-assistant/releases/tag/" + tag,
        "assets": assets,
    }


def test_release_tag_version_parses_build_number():
    assert updater.release_tag_version("v2.0.0-build.12") == "2.0.0.12"
    assert updater.release_tag_version("v2.1.0") == "2.1.0.0"
    assert updater.release_tag_version("nightly") is None
    assert updater.release_tag_version("") is None


def test_parse_release_payload_selects_executable_and_digest():
    exe_bytes = b"MZ" + b"1" * 100
    digest = hashlib.sha256(exe_bytes).hexdigest()
    release = updater.parse_release_payload(
        _release_payload(exe_bytes=exe_bytes, digest=digest, include_checksum_asset=True)
    )
    assert release is not None
    assert release["tag"] == "v9.9.9-build.5"
    assert release["version"] == "9.9.9.5"
    assert release["assetName"] == "ShiMo.exe"
    assert release["sha256"] == digest
    assert release["checksumUrl"] == "https://example.invalid/ShiMo.exe.sha256"
    assert release["notes"] == "修复了一些问题"


def test_parse_release_payload_returns_none_without_installer_asset():
    payload = _release_payload()
    payload["assets"] = [{"name": "notes.txt", "browser_download_url": "https://example.invalid/n"}]
    assert updater.parse_release_payload(payload) is None
    assert updater.parse_release_payload(_release_payload(tag="bad-tag")) is None


def test_check_reports_available_update_and_caches_result(tmp_path, monkeypatch):
    calls = []

    def fake_urlopen(request, timeout=None):
        calls.append(request.full_url)
        return FakeResponse(json.dumps(_release_payload()).encode("utf-8"))

    monkeypatch.setattr(updater, "urlopen", fake_urlopen)
    service = UpdateService(tmp_path, api_url="https://updates.invalid/latest")

    status = service.check()
    assert status["available"] is True
    assert status["status"] == "update_available"
    assert status["latestTag"] == "v9.9.9-build.5"
    assert status["latestBuild"] == 5
    assert status["versionLabel"] == updater.build_label()
    assert status["assetSize"] == 18
    assert status["notes"] == "修复了一些问题"

    assert service.check()["available"] is True
    assert len(calls) == 1
    assert service.check(force=True)["available"] is True
    assert len(calls) == 2


def test_check_reports_up_to_date_when_release_is_not_newer(tmp_path, monkeypatch):
    payload = _release_payload(tag=f"v{updater.__version__}-build.0")
    monkeypatch.setattr(
        updater, "urlopen", lambda request, timeout=None: FakeResponse(json.dumps(payload).encode())
    )
    service = UpdateService(tmp_path, api_url="https://updates.invalid/latest")

    status = service.check()
    assert status["available"] is False
    assert status["status"] == "up_to_date"
    assert "最新版本" in status["message"]


def test_check_handles_missing_release_and_network_failures(tmp_path, monkeypatch):
    def raise_404(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", hdrs=None, fp=None)

    monkeypatch.setattr(updater, "urlopen", raise_404)
    service = UpdateService(tmp_path, api_url="https://updates.invalid/latest")
    status = service.check(force=True)
    assert status["status"] == "no_release"
    assert status["available"] is False

    def raise_network(request, timeout=None):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(updater, "urlopen", raise_network)
    with pytest.raises(WorkbenchError) as excinfo:
        service.check(force=True)
    assert excinfo.value.code == "UPDATE_CHECK_FAILED"
    assert "无法连接更新服务器" in str(excinfo.value)


def test_download_verifies_checksum_and_reuses_cached_file(tmp_path, monkeypatch):
    exe_bytes = b"MZ" + b"A" * (updater.MIN_EXE_BYTES + 10)
    digest = hashlib.sha256(exe_bytes).hexdigest()
    calls = []

    def fake_urlopen(request, timeout=None):
        calls.append(request.full_url)
        if request.full_url == "https://updates.invalid/latest":
            payload = _release_payload(exe_bytes=exe_bytes, digest=digest)
            return FakeResponse(json.dumps(payload).encode("utf-8"))
        return FakeResponse(exe_bytes)

    monkeypatch.setattr(updater, "urlopen", fake_urlopen)
    service = UpdateService(
        tmp_path,
        api_url="https://updates.invalid/latest",
        frozen=True,
        executable=tmp_path / "ShiMo.exe",
    )
    service.check(force=True)
    result = service.download()
    assert result["ready"] is True
    assert result["size"] == len(exe_bytes)
    saved = tmp_path / "updates" / result["fileName"]
    assert saved.is_file()
    assert hashlib.sha256(saved.read_bytes()).hexdigest() == digest
    assert calls.count("https://example.invalid/ShiMo.exe") == 1

    again = service.download()
    assert again["ready"] is True
    assert calls.count("https://example.invalid/ShiMo.exe") == 1


def test_download_falls_back_to_mirror_when_github_release_assets_blocked(tmp_path, monkeypatch):
    exe_bytes = b"MZ" + b"M" * (updater.MIN_EXE_BYTES + 10)
    digest = hashlib.sha256(exe_bytes).hexdigest()
    calls = []

    def fake_urlopen(request, timeout=None):
        url = request.full_url
        calls.append(url)
        if url == "https://updates.invalid/latest":
            return FakeResponse(json.dumps(_release_payload(exe_bytes=exe_bytes, digest=digest)).encode())
        if url == "https://example.invalid/ShiMo.exe":
            raise urllib.error.URLError("release-assets host blocked")
        if url == "https://gh-proxy.org/https://example.invalid/ShiMo.exe":
            return FakeResponse(exe_bytes)
        raise urllib.error.URLError("unexpected url")

    monkeypatch.setattr(updater, "urlopen", fake_urlopen)
    service = UpdateService(
        tmp_path,
        api_url="https://updates.invalid/latest",
        frozen=True,
        executable=tmp_path / "ShiMo.exe",
    )
    service.check(force=True)
    result = service.download()
    assert result["ready"] is True
    assert calls[1] == "https://example.invalid/ShiMo.exe"
    assert calls[2] == "https://gh-proxy.org/https://example.invalid/ShiMo.exe"
    saved = tmp_path / "updates" / result["fileName"]
    assert hashlib.sha256(saved.read_bytes()).hexdigest() == digest


def test_download_fetches_checksum_directly_and_asset_through_mirror(tmp_path, monkeypatch):
    exe_bytes = b"MZ" + b"N" * (updater.MIN_EXE_BYTES + 10)
    digest = hashlib.sha256(exe_bytes).hexdigest()
    calls = []

    def fake_urlopen(request, timeout=None):
        url = request.full_url
        calls.append(url)
        if url == "https://updates.invalid/latest":
            payload = _release_payload(exe_bytes=exe_bytes, digest=None, include_checksum_asset=True)
            return FakeResponse(json.dumps(payload).encode())
        if url == "https://example.invalid/ShiMo.exe.sha256":
            return FakeResponse(f"{digest}  ShiMo.exe\n".encode())
        if url == "https://example.invalid/ShiMo.exe":
            raise urllib.error.URLError("github download host blocked")
        if url.endswith("/ShiMo.exe"):
            return FakeResponse(exe_bytes)
        raise urllib.error.URLError("unexpected url")

    monkeypatch.setattr(updater, "urlopen", fake_urlopen)
    service = UpdateService(
        tmp_path,
        api_url="https://updates.invalid/latest",
        frozen=True,
        executable=tmp_path / "ShiMo.exe",
    )
    service.check(force=True)
    result = service.download()
    assert result["ready"] is True
    assert "https://example.invalid/ShiMo.exe.sha256" in calls
    assert not any(url.endswith("ShiMo.exe.sha256") and "gh-proxy" in url for url in calls)
    saved = tmp_path / "updates" / result["fileName"]
    assert hashlib.sha256(saved.read_bytes()).hexdigest() == digest


def test_download_rejects_checksum_supplied_by_mirror(tmp_path, monkeypatch):
    exe_bytes = b"MZ" + b"X" * (updater.MIN_EXE_BYTES + 10)
    digest = hashlib.sha256(exe_bytes).hexdigest()
    calls = []

    def fake_urlopen(request, timeout=None):
        url = request.full_url
        calls.append(url)
        if url == "https://updates.invalid/latest":
            payload = _release_payload(exe_bytes=exe_bytes, digest=None, include_checksum_asset=True)
            return FakeResponse(json.dumps(payload).encode())
        if url.startswith("https://example.invalid/"):
            raise urllib.error.URLError("official asset host blocked")
        if url.endswith("ShiMo.exe.sha256"):
            return FakeResponse(f"{digest}  ShiMo.exe\n".encode())
        if url.endswith("/ShiMo.exe"):
            return FakeResponse(exe_bytes)
        raise urllib.error.URLError("unexpected url")

    monkeypatch.setattr(updater, "urlopen", fake_urlopen)
    service = UpdateService(
        tmp_path,
        api_url="https://updates.invalid/latest",
        frozen=True,
        executable=tmp_path / "ShiMo.exe",
    )
    service.check(force=True)

    with pytest.raises(WorkbenchError, match="校验信息"):
        service.download()
    assert not any("gh-proxy" in url for url in calls)


def test_cached_package_without_checksum_is_not_reused_or_installed(tmp_path):
    exe_bytes = b"MZ" + b"U" * (updater.MIN_EXE_BYTES + 10)
    service = UpdateService(
        tmp_path,
        api_url="https://updates.invalid/latest",
        frozen=True,
        executable=tmp_path / "ShiMo.exe",
    )
    release = updater.parse_release_payload(_release_payload(exe_bytes=exe_bytes))
    service._latest_release = release
    target = service._download_target(release)
    target.parent.mkdir(parents=True)
    target.write_bytes(exe_bytes)

    with pytest.raises(WorkbenchError, match="校验信息"):
        service.download()
    with pytest.raises(WorkbenchError) as excinfo:
        service.apply()
    assert excinfo.value.code == "UPDATE_NOT_DOWNLOADED"


def test_download_resolves_sidebar_checksum_file(tmp_path, monkeypatch):
    exe_bytes = b"MZ" + b"B" * (updater.MIN_EXE_BYTES + 10)
    digest = hashlib.sha256(exe_bytes).hexdigest()

    def fake_urlopen(request, timeout=None):
        if request.full_url == "https://updates.invalid/latest":
            payload = _release_payload(exe_bytes=exe_bytes, digest=None, include_checksum_asset=True)
            return FakeResponse(json.dumps(payload).encode("utf-8"))
        if request.full_url.endswith(".sha256"):
            return FakeResponse(f"{digest}  ShiMo.exe\n".encode())
        return FakeResponse(exe_bytes)

    monkeypatch.setattr(updater, "urlopen", fake_urlopen)
    service = UpdateService(
        tmp_path,
        api_url="https://updates.invalid/latest",
        frozen=True,
        executable=tmp_path / "ShiMo.exe",
    )
    service.check(force=True)
    assert service.download()["ready"] is True


def test_download_rejects_checksum_mismatch_and_missing_checksum(tmp_path, monkeypatch):
    exe_bytes = b"MZ" + b"C" * (updater.MIN_EXE_BYTES + 10)

    def fake_urlopen(request, timeout=None):
        if request.full_url == "https://updates.invalid/latest":
            payload = _release_payload(exe_bytes=exe_bytes, digest="0" * 64)
            return FakeResponse(json.dumps(payload).encode("utf-8"))
        return FakeResponse(exe_bytes)

    monkeypatch.setattr(updater, "urlopen", fake_urlopen)
    service = UpdateService(
        tmp_path,
        api_url="https://updates.invalid/latest",
        frozen=True,
        executable=tmp_path / "ShiMo.exe",
    )
    service.check(force=True)
    with pytest.raises(WorkbenchError) as excinfo:
        service.download()
    assert excinfo.value.code == "UPDATE_DOWNLOAD_FAILED"
    updates_dir = tmp_path / "updates"
    assert not list(updates_dir.glob("ShiMo-*.exe"))
    assert not list(updates_dir.glob("*.part"))

    # Missing digest and no checksum asset must be refused before touching network.
    service._latest_release = updater.parse_release_payload(_release_payload(exe_bytes=exe_bytes))
    with pytest.raises(WorkbenchError, match="校验信息"):
        service.download()


def test_download_requires_frozen_desktop_and_available_update(tmp_path, monkeypatch):
    dev_service = UpdateService(tmp_path, api_url="https://updates.invalid/latest", frozen=False)
    with pytest.raises(WorkbenchError) as excinfo:
        dev_service.download()
    assert excinfo.value.code == "UPDATE_NOT_SUPPORTED"

    frozen = UpdateService(
        tmp_path,
        api_url="https://updates.invalid/latest",
        frozen=True,
        executable=tmp_path / "ShiMo.exe",
    )
    payload = _release_payload(tag=f"v{updater.__version__}-build.0")
    monkeypatch.setattr(
        updater, "urlopen", lambda request, timeout=None: FakeResponse(json.dumps(payload).encode())
    )
    with pytest.raises(WorkbenchError) as excinfo:
        frozen.download()
    assert excinfo.value.code == "UPDATE_NOT_AVAILABLE"


def test_apply_writes_script_and_launches_detached_updater(tmp_path, monkeypatch):
    target_exe = tmp_path / "install" / "ShiMo.exe"
    target_exe.parent.mkdir()
    exe_bytes = b"MZ" + b"D" * (updater.MIN_EXE_BYTES + 10)
    digest = hashlib.sha256(exe_bytes).hexdigest()
    service = UpdateService(
        tmp_path / "data",
        api_url="https://updates.invalid/latest",
        frozen=True,
        executable=target_exe,
    )
    release = updater.parse_release_payload(
        _release_payload(tag="v9.9.9-build.5", exe_bytes=exe_bytes, digest=digest)
    )
    service._latest_release = release
    downloaded = service._download_target(release)
    downloaded.parent.mkdir(parents=True)
    downloaded.write_bytes(exe_bytes)

    launched = {}

    class FakePopen:
        def __init__(self, command, **kwargs):
            launched["command"] = command
            launched["kwargs"] = kwargs

    monkeypatch.setattr(updater.subprocess, "Popen", FakePopen)

    result = service.apply()

    assert result["started"] is True
    script = (tmp_path / "data" / "updates" / "apply_update.ps1").read_text(encoding="utf-8-sig")
    assert str(target_exe.resolve()) in script
    assert str(downloaded.resolve()) in script
    assert "Move-Item" in script and "Copy-Item" in script and "Start-Process" in script
    assert launched["command"][0] == "powershell.exe"
    assert launched["command"][-1].endswith("apply_update.ps1")
    assert launched["kwargs"]["stdin"] is subprocess.DEVNULL


def test_apply_requires_downloaded_package(tmp_path):
    service = UpdateService(
        tmp_path,
        api_url="https://updates.invalid/latest",
        frozen=True,
        executable=tmp_path / "ShiMo.exe",
    )
    with pytest.raises(WorkbenchError) as excinfo:
        service.apply()
    assert excinfo.value.code == "UPDATE_NOT_AVAILABLE"

    release = updater.parse_release_payload(_release_payload())
    service._latest_release = release
    with pytest.raises(WorkbenchError) as excinfo:
        service.apply()
    assert excinfo.value.code == "UPDATE_NOT_DOWNLOADED"


def test_build_apply_script_escapes_single_quotes(tmp_path):
    script = updater.build_apply_script(
        tmp_path / "O'Brien" / "ShiMo.exe",
        tmp_path / "new.exe",
        tmp_path / "update.log",
        "ShiMo",
    )
    assert "'" + str(tmp_path / "O'Brien" / "ShiMo.exe").replace("'", "''") + "'" in script


class FakeUpdateService:
    def __init__(self):
        self.calls = []

    def check(self, force=False):
        self.calls.append(("check", force))
        return {"available": False, "status": "up_to_date", "message": "ok"}

    def download(self):
        self.calls.append(("download",))
        return {"ready": True}

    def apply(self):
        self.calls.append(("apply",))
        return {"started": True}


def test_update_routes_require_tokens_and_dispatch_to_service(tmp_path):
    app = create_app(
        startup_token="startup-secret",
        csrf_token="csrf-secret",
        project_registry_path=tmp_path / "projects.json",
        app_data_dir=tmp_path / "data",
        app_mode="personal",
    )
    service = FakeUpdateService()
    app.state.update_service = service
    client = TestClient(app, base_url="http://127.0.0.1")

    assert client.get("/api/update/check").status_code == 401
    response = client.get(
        "/api/update/check?refresh=true",
        headers={"Authorization": "Bearer startup-secret"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "up_to_date"
    assert service.calls == [("check", True)]

    auth_only = {"Authorization": "Bearer startup-secret"}
    assert client.post("/api/update/download", headers=auth_only).status_code == 401
    full_headers = {**auth_only, "X-CSRF-Token": "csrf-secret"}
    assert client.post("/api/update/download", headers=full_headers).status_code == 200
    assert client.post("/api/update/apply", headers=full_headers).status_code == 200
    assert service.calls[1:] == [("download",), ("apply",)]