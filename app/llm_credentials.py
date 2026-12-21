"""Local-only credential store for the 2.0 model gateway (A13).

The API key is stored in a single file under %LOCALAPPDATA%, completely outside
the project library, the git work tree, backup targets and export archives. It
is never embedded in a prompt, a log line, an API response, or any generated
artifact. Reads are tolerant of a missing file (first run); writes are atomic
and restricted to the current Windows user where the platform allows it.

Security invariants enforced here:
  * The storage path is fixed to the application data directory and cannot be
    redirected through a project path (no library-relative escape).
  * The file is created with the tightest permissions available (best effort on
    Windows via icacls; POSIX mode 0o600 elsewhere).
  * The secret is never returned to the UI except as a masked fingerprint.
"""

from __future__ import annotations

import json
import logging
import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from app.models import BusinessRuleError, ConflictError

logger = logging.getLogger("writing_workbench")

APPDATA_DIR_NAME = "ShimoWritingWorkbench"
CREDENTIAL_FILE_NAME = "llm-config.json"

# Accepted OpenAI-compatible provider identifiers. DeepSeek is the A13 default;
# "compatible" is the generic escape hatch used by the technical switch.
ALLOWED_PROVIDERS = ("deepseek", "compatible")


def default_credential_path() -> Path:
    """Resolve the one authoritative credential file, never project-relative."""

    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    return base / APPDATA_DIR_NAME / CREDENTIAL_FILE_NAME


@dataclass(frozen=True)
class ModelConfig:
    """Non-secret model settings persisted next to the credential."""

    provider: str = "deepseek"
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"

    @staticmethod
    def normalize(provider: str, base_url: str, model: str) -> "ModelConfig":
        provider = (provider or "deepseek").strip().lower()
        if provider not in ALLOWED_PROVIDERS:
            raise BusinessRuleError("不支持的模型 provider")
        base_url = (base_url or "").strip().rstrip("/")
        model = (model or "").strip()
        if not base_url or not base_url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            raise BusinessRuleError("接口地址必须为 HTTPS 或本机地址")
        if not model:
            raise BusinessRuleError("模型名不能为空")
        if len(model) > 120:
            raise BusinessRuleError("模型名过长")
        parsed = urlsplit(base_url)
        hostname = (parsed.hostname or "").lower()
        if (
            parsed.scheme not in ("https", "http")
            or not hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise BusinessRuleError("接口地址必须为 HTTPS 或本机地址")
        if parsed.scheme == "http" and hostname not in ("127.0.0.1", "localhost", "::1"):
            raise BusinessRuleError("接口地址必须为 HTTPS 或本机地址")
        return ModelConfig(provider=provider, base_url=base_url, model=model)


class CredentialStore:
    """Read/write the single LOCALAPPDATA credential file with no secret leakage."""

    def __init__(self, path: Path | None = None):
        self._path = path or default_credential_path()

    @property
    def path(self) -> Path:
        return self._path

    def has_key(self) -> bool:
        return bool(self._read_raw().get("apiKey"))

    def load(self) -> tuple[ModelConfig, str]:
        """Return (config, api_key). The key stays in process memory only."""

        raw = self._read_raw()
        config = ModelConfig.normalize(
            raw.get("provider", "deepseek"),
            raw.get("baseUrl", "https://api.deepseek.com/v1"),
            raw.get("model", "deepseek-chat"),
        )
        return config, str(raw.get("apiKey", ""))

    def masked_fingerprint(self) -> str:
        """A non-reversible short label safe to show in the UI."""

        key = self._read_raw().get("apiKey")
        if not key:
            return ""
        return f"已配置（末尾 {str(key)[-4:]}）" if len(str(key)) >= 4 else "已配置"

    def save(self, api_key: str, config: ModelConfig) -> None:
        api_key = (api_key or "").strip()
        if not api_key:
            raise BusinessRuleError("API Key 不能为空")
        if len(api_key) > 512:
            raise BusinessRuleError("API Key 过长")
        raw = self._read_raw()
        raw.update({
            "provider": config.provider,
            "baseUrl": config.base_url,
            "model": config.model,
            "apiKey": api_key,
            "schemaVersion": 1,
        })
        self._write_raw(raw)

    def save_config(self, config: ModelConfig) -> None:
        """Update non-secret settings without requiring the key to be resent."""

        raw = self._read_raw()
        raw.update({"provider": config.provider, "baseUrl": config.base_url, "model": config.model})
        self._write_raw(raw)

    def clear(self) -> None:
        if self._path.exists():
            self._path.unlink()

    def _read_raw(self) -> dict:
        if not self._path.exists():
            return {}
        try:
            data = json.loads(self._path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("模型配置损坏，请在设置中重新保存") from exc
        return data if isinstance(data, dict) else {}

    def _write_raw(self, raw: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(raw, ensure_ascii=False, indent=2) + "\n"
        # Write to a sibling temp file then replace, so a crash never leaves a
        # half-written credential that could be read as valid JSON.
        tmp = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp.write_text(content, "utf-8")
        os.replace(tmp, self._path)
        self._harden(self._path)

    @staticmethod
    def _harden(path: Path) -> None:
        """Best-effort restrict the file to the current user."""

        try:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
        if os.name == "nt":
            try:
                subprocess.run(
                    ["icacls", str(path), "/inheritance:r", "/grant:r", f"{os.environ.get('USERNAME', '*SID')}:(F)"],
                    check=False, capture_output=True, timeout=10,
                )
            except (OSError, subprocess.SubprocessError):
                # Non-admin or policy-blocked: the file is still outside the
                # library and excluded from git/backup/export.
                pass
