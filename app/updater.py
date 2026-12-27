"""In-app updater: check GitHub Releases, download ShiMo.exe and swap on restart."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

from app import __version__
from app.build_info import BUILD_COMMIT, BUILD_NUMBER, BUILD_TIME
from app.models import WorkbenchError
from app.versioning import compare_versions

DEFAULT_RELEASE_API_URL = (
    "https://api.github.com/repos/ds2467/webnovel-assistant/releases/latest"
)
UPDATE_ASSET_NAME = "ShiMo.exe"
UPDATE_CHECKSUM_SUFFIX = ".sha256"
USER_AGENT = f"ShiMoUpdater/{__version__}"
DEFAULT_CHECK_TIMEOUT_SECONDS = 8.0
DEFAULT_DOWNLOAD_TIMEOUT_SECONDS = 300.0
DIRECT_DOWNLOAD_TIMEOUT_SECONDS = 15.0
DEFAULT_CHECK_INTERVAL_SECONDS = 600.0
DEFAULT_DOWNLOAD_MIRRORS = (
    "https://gh-proxy.org/",
    "https://ghproxy.net/",
)
DOWNLOAD_MIRROR_ENV = "SHIMO_UPDATE_MIRRORS"
MIN_EXE_BYTES = 1_000_000
DOWNLOAD_CHUNK_BYTES = 64 * 1024

_RELEASE_TAG_RE = re.compile(r"^v?(\d+(?:\.\d+)*)(?:-build\.(\d+))?$")


def build_label() -> str:
    """Human-readable version label including the packaged build number."""

    number = int(BUILD_NUMBER or 0)
    if number > 0:
        return f"{__version__} (Build {number})"
    return __version__


def local_compare_version() -> str:
    """Four-part version used to compare against published release tags."""

    return f"{__version__}.{int(BUILD_NUMBER or 0)}"


def release_tag_version(tag: str) -> str | None:
    """Convert a release tag such as ``v2.0.0-build.12`` to ``2.0.0.12``."""

    match = _RELEASE_TAG_RE.match((tag or "").strip())
    if not match:
        return None
    parts = [int(chunk) for chunk in match.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    build = int(match.group(2) or 0)
    return ".".join(str(part) for part in (*parts[:3], build))


def _extract_sha256(asset: dict[str, Any]) -> str:
    digest = str(asset.get("digest") or "").strip().lower()
    if digest.startswith("sha256:"):
        return digest.removeprefix("sha256:").strip()
    return ""


def parse_release_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Pick the Windows executable asset out of a GitHub release payload."""

    if not isinstance(payload, dict):
        return None
    tag = str(payload.get("tag_name") or "").strip()
    version = release_tag_version(tag)
    if not version:
        return None
    assets = payload.get("assets") or []
    if not isinstance(assets, list):
        return None
    by_name = {
        str(item.get("name") or "").lower(): item
        for item in assets
        if isinstance(item, dict)
    }
    asset = by_name.get(UPDATE_ASSET_NAME.lower())
    if asset is None:
        return None
    download_url = str(asset.get("browser_download_url") or "").strip()
    if not download_url:
        return None
    checksum_asset = by_name.get(f"{UPDATE_ASSET_NAME}{UPDATE_CHECKSUM_SUFFIX}".lower())
    return {
        "tag": tag,
        "version": version,
        "name": str(payload.get("name") or tag),
        "notes": str(payload.get("body") or "")[:4000],
        "publishedAt": str(payload.get("published_at") or ""),
        "releaseUrl": str(payload.get("html_url") or ""),
        "assetName": UPDATE_ASSET_NAME,
        "assetSize": int(asset.get("size") or 0),
        "downloadUrl": download_url,
        "sha256": _extract_sha256(asset),
        "checksumUrl": str((checksum_asset or {}).get("browser_download_url") or ""),
    }


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def build_apply_script(
    target_exe: Path, new_exe: Path, log_path: Path, process_name: str
) -> str:
    """PowerShell helper that waits for the app to exit, swaps the exe and relaunches."""

    return f"""$ErrorActionPreference = 'Stop'
$target = {_ps_quote(str(target_exe))}
$newExe = {_ps_quote(str(new_exe))}
$backup = "$target.old"
$log = {_ps_quote(str(log_path))}
$processName = {_ps_quote(process_name)}

function Write-UpdateLog([string]$message) {{
    Add-Content -LiteralPath $log -Value ("[{{0}}] {{1}}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $message) -Encoding UTF8
}}

Write-UpdateLog "等待 {process_name} 退出..."
$deadline = (Get-Date).AddSeconds(90)
while ((Get-Process -Name $processName -ErrorAction SilentlyContinue) -and (Get-Date) -lt $deadline) {{
    Start-Sleep -Milliseconds 500
}}
if (Get-Process -Name $processName -ErrorAction SilentlyContinue) {{
    Write-UpdateLog "等待旧进程退出超时，放弃更新"
    exit 1
}}
Start-Sleep -Milliseconds 800

try {{
    if (Test-Path -LiteralPath $backup) {{ Remove-Item -LiteralPath $backup -Force }}
    if (Test-Path -LiteralPath $target) {{ Move-Item -LiteralPath $target -Destination $backup -Force }}
    Copy-Item -LiteralPath $newExe -Destination $target -Force
    Write-UpdateLog "新版本已替换到位，正在启动"
    Start-Process -FilePath $target
    Start-Sleep -Seconds 2
    if (Test-Path -LiteralPath $backup) {{ Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue }}
    Remove-Item -LiteralPath $newExe -Force -ErrorAction SilentlyContinue
    Write-UpdateLog "更新完成"
}} catch {{
    Write-UpdateLog ("更新失败: " + $_.Exception.Message)
    if (-not (Test-Path -LiteralPath $target) -and (Test-Path -LiteralPath $backup)) {{
        Move-Item -LiteralPath $backup -Destination $target -Force
    }}
    Start-Process -FilePath $target -ErrorAction SilentlyContinue
    exit 1
}}
"""


class UpdateService:
    """Check, download and stage self-updates for the packaged desktop app."""

    def __init__(
        self,
        base_dir: Path,
        *,
        api_url: str | None = None,
        frozen: bool | None = None,
        executable: Path | None = None,
        check_timeout: float = DEFAULT_CHECK_TIMEOUT_SECONDS,
        download_timeout: float = DEFAULT_DOWNLOAD_TIMEOUT_SECONDS,
        check_interval: float = DEFAULT_CHECK_INTERVAL_SECONDS,
    ) -> None:
        self.base_dir = Path(base_dir)
        self.updates_dir = self.base_dir / "updates"
        self.api_url = (
            api_url
            or os.environ.get("SHIMO_UPDATE_API_URL", "").strip()
            or DEFAULT_RELEASE_API_URL
        )
        self._frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
        self._executable = (
            Path(executable) if executable is not None else Path(sys.executable)
        )
        self.check_timeout = check_timeout
        self.download_timeout = download_timeout
        self.check_interval = check_interval
        self._lock = threading.Lock()
        self._cached_status: dict[str, Any] | None = None
        self._last_check_at = 0.0
        self._latest_release: dict[str, Any] | None = None

    def can_install(self) -> bool:
        return self._frozen and os.name == "nt"

    def current_info(self) -> dict[str, Any]:
        return {
            "currentVersion": __version__,
            "currentBuild": int(BUILD_NUMBER or 0),
            "versionLabel": build_label(),
            "buildCommit": BUILD_COMMIT,
            "buildTime": BUILD_TIME,
            "canInstall": self.can_install(),
        }

    def _fetch_latest_payload(self) -> dict[str, Any] | None:
        request = Request(
            self.api_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/vnd.github+json",
            },
        )
        try:
            with urlopen(request, timeout=self.check_timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise WorkbenchError(
                "UPDATE_CHECK_FAILED",
                f"检查更新失败（更新服务器返回 HTTP {exc.code}）",
                502,
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise WorkbenchError(
                "UPDATE_CHECK_FAILED",
                "检查更新失败：无法连接更新服务器，请检查网络后重试",
                502,
            ) from exc
        try:
            payload = json.loads(raw)
        except ValueError as exc:
            raise WorkbenchError(
                "UPDATE_CHECK_FAILED", "检查更新失败：更新服务器返回的数据无法识别", 502
            ) from exc
        return payload if isinstance(payload, dict) else None

    def _no_release_status(self, message: str) -> dict[str, Any]:
        status = self.current_info()
        status.update(
            {
                "status": "no_release",
                "available": False,
                "latestTag": None,
                "latestVersion": None,
                "latestBuild": None,
                "notes": "",
                "publishedAt": None,
                "assetSize": 0,
                "releaseUrl": "",
                "message": message,
            }
        )
        return status

    def check(self, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            if (
                not force
                and self._cached_status is not None
                and now - self._last_check_at < self.check_interval
            ):
                return dict(self._cached_status)

        payload = self._fetch_latest_payload()
        if payload is None:
            status = self._no_release_status("当前暂无可用更新包。")
            release = None
        else:
            release = parse_release_payload(payload)
            if release is None:
                status = self._no_release_status("更新服务器上未找到可用的安装包。")
            else:
                available = (
                    compare_versions(release["version"], local_compare_version()) > 0
                )
                status = self.current_info()
                status.update(
                    {
                        "status": "update_available" if available else "up_to_date",
                        "available": available,
                        "latestTag": release["tag"],
                        "latestVersion": release["name"] or release["tag"],
                        "latestBuild": int(release["version"].split(".")[-1]),
                        "notes": release["notes"],
                        "publishedAt": release["publishedAt"] or None,
                        "assetSize": release["assetSize"],
                        "releaseUrl": release["releaseUrl"],
                        "message": (
                            f"发现新版本 {release['tag']}。"
                            if available
                            else "当前已是最新版本。"
                        ),
                    }
                )

        with self._lock:
            self._latest_release = release if status.get("available") else None
            self._cached_status = dict(status)
            self._last_check_at = now
        return status

    def _download_target(self, release: dict[str, Any]) -> Path:
        safe_tag = re.sub(r"[^0-9A-Za-z._-]", "_", release["tag"])
        return self.updates_dir / f"ShiMo-{safe_tag}.exe"

    def _file_matches(self, path: Path, release: dict[str, Any]) -> bool:
        try:
            size = path.stat().st_size
        except OSError:
            return False
        expected_size = int(release.get("assetSize") or 0)
        if expected_size and size != expected_size:
            return False
        if size < MIN_EXE_BYTES:
            return False
        expected_sha = str(release.get("sha256") or "").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
            return False
        try:
            actual_sha = self._sha256_file(path).lower()
        except OSError:
            return False
        return actual_sha == expected_sha

    @staticmethod
    def _sha256_file(path: Path) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(DOWNLOAD_CHUNK_BYTES), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _mirror_prefixes() -> list[str]:
        raw = os.environ.get(DOWNLOAD_MIRROR_ENV, "").strip()
        configured = (
            [part.strip() for part in raw.split(",") if part.strip()]
            if raw
            else list(DEFAULT_DOWNLOAD_MIRRORS)
        )
        prefixes: list[str] = []
        for item in configured:
            if not item.startswith(("http://", "https://")):
                continue
            prefixes.append(item if item.endswith("/") else item + "/")
        return prefixes

    def _candidate_urls(self, url: str) -> list[str]:
        candidates = [url]
        for prefix in self._mirror_prefixes():
            candidate = f"{prefix}{url}"
            if candidate not in candidates:
                candidates.append(candidate)
        return candidates

    def _resolve_checksum(self, release: dict[str, Any]) -> str:
        embedded = str(release.get("sha256") or "").lower()
        if re.fullmatch(r"[0-9a-f]{64}", embedded):
            return embedded
        checksum_url = str(release.get("checksumUrl") or "")
        if not checksum_url:
            return ""
        timeout = min(self.download_timeout, DIRECT_DOWNLOAD_TIMEOUT_SECONDS)
        request = Request(checksum_url, headers={"User-Agent": USER_AGENT})
        try:
            with urlopen(request, timeout=timeout) as response:
                text = response.read(4096).decode("utf-8", errors="ignore")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return ""
        token = text.strip().split()[0] if text.strip() else ""
        return token.lower() if re.fullmatch(r"[0-9a-fA-F]{64}", token) else ""

    def download(self) -> dict[str, Any]:
        if not self.can_install():
            raise WorkbenchError(
                "UPDATE_NOT_SUPPORTED",
                "当前为源码开发模式，不支持自动替换程序，请到发布页手动下载新版。",
                400,
            )
        with self._lock:
            release = self._latest_release
        if release is None:
            status = self.check(force=True)
            if not status.get("available"):
                raise WorkbenchError(
                    "UPDATE_NOT_AVAILABLE", "当前已是最新版本，无需下载更新。", 400
                )
            with self._lock:
                release = self._latest_release
        if release is None:
            raise WorkbenchError(
                "UPDATE_NOT_AVAILABLE", "当前没有可下载的更新包。", 400
            )
        target = self._download_target(release)
        if target.is_file() and self._file_matches(target, release):
            return self._download_result(target, release)

        expected_sha = self._resolve_checksum(release)
        if not expected_sha:
            raise WorkbenchError(
                "UPDATE_DOWNLOAD_FAILED", "更新包缺少校验信息，已取消下载。", 502
            )

        self.updates_dir.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        expected_size = int(release.get("assetSize") or 0)
        last_problem = ""
        last_error: Exception | None = None
        for index, url in enumerate(self._candidate_urls(release["downloadUrl"])):
            part.unlink(missing_ok=True)
            digest = hashlib.sha256()
            size = 0
            timeout = (
                min(self.download_timeout, DIRECT_DOWNLOAD_TIMEOUT_SECONDS)
                if index == 0
                else self.download_timeout
            )
            request = Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urlopen(request, timeout=timeout) as response, open(
                    part, "wb"
                ) as handle:
                    while True:
                        chunk = response.read(DOWNLOAD_CHUNK_BYTES)
                        if not chunk:
                            break
                        handle.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                part.unlink(missing_ok=True)
                last_error = exc
                last_problem = "network"
                continue

            if size < MIN_EXE_BYTES or (expected_size and size != expected_size):
                part.unlink(missing_ok=True)
                last_problem = "size"
                continue
            if digest.hexdigest().lower() != expected_sha:
                part.unlink(missing_ok=True)
                last_problem = "checksum"
                continue
            part.replace(target)
            release["sha256"] = expected_sha
            return self._download_result(target, release)

        if last_problem == "size":
            raise WorkbenchError(
                "UPDATE_DOWNLOAD_FAILED", "更新包大小异常，已取消安装。", 502
            ) from last_error
        if last_problem == "checksum":
            raise WorkbenchError(
                "UPDATE_DOWNLOAD_FAILED", "更新包校验失败，已取消安装。", 502
            ) from last_error
        raise WorkbenchError(
            "UPDATE_DOWNLOAD_FAILED",
            "下载更新包失败：无法连接 GitHub 下载服务器或加速镜像，请检查网络后重试。",
            502,
        ) from last_error

    def _download_result(self, path: Path, release: dict[str, Any]) -> dict[str, Any]:
        return {
            "ready": True,
            "fileName": path.name,
            "size": path.stat().st_size,
            "versionLabel": release["tag"],
            "message": f"新版本 {release['tag']} 已下载完成，可以安装。",
        }

    def apply(self) -> dict[str, Any]:
        if not self.can_install():
            raise WorkbenchError(
                "UPDATE_NOT_SUPPORTED",
                "当前为源码开发模式，不支持自动替换程序，请到发布页手动下载新版。",
                400,
            )
        with self._lock:
            release = self._latest_release
        if release is None:
            raise WorkbenchError(
                "UPDATE_NOT_AVAILABLE", "没有可安装的更新，请先检查更新。", 400
            )
        target = self._download_target(release)
        if not target.is_file() or not self._file_matches(target, release):
            raise WorkbenchError(
                "UPDATE_NOT_DOWNLOADED", "更新包尚未下载或校验失败，请先下载更新。", 400
            )

        executable = Path(self._executable).resolve()
        script_path = self.updates_dir / "apply_update.ps1"
        log_path = self.updates_dir / "apply_update.log"
        self.updates_dir.mkdir(parents=True, exist_ok=True)
        script_path.write_text(
            build_apply_script(
                executable, target.resolve(), log_path, process_name=executable.stem
            ),
            encoding="utf-8-sig",
        )
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
        try:
            subprocess.Popen(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-WindowStyle",
                    "Hidden",
                    "-File",
                    str(script_path),
                ],
                cwd=str(self.updates_dir),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
                close_fds=True,
            )
        except OSError as exc:
            raise WorkbenchError(
                "UPDATE_APPLY_FAILED", "无法启动更新程序，请稍后重试或手动更新。", 500
            ) from exc
        return {
            "started": True,
            "versionLabel": release["tag"],
            "logPath": str(log_path),
            "message": "更新程序已启动，关闭窗口后将自动替换并重启。请勿再次打开程序。",
        }