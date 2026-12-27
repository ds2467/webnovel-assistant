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
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.models import BusinessRuleError, ConflictError
from app.storage.atomic import harden_private_file
from app.upstream_guard import validate_upstream_url
from app.user_context import get_current_user_id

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
        base_url = validate_upstream_url(base_url)
        model = (model or "").strip()
        if not model:
            raise BusinessRuleError("模型名不能为空")
        if len(model) > 120:
            raise BusinessRuleError("模型名过长")
        return ModelConfig(provider=provider, base_url=base_url, model=model)


class CredentialStore:
    """Read/write the single LOCALAPPDATA credential file with no secret leakage."""

    def __init__(
        self,
        path: Path | None = None,
        *,
        base_dir: Path | None = None,
        per_user: bool = False,
    ):
        self._explicit_path = Path(path) if path is not None else None
        self._base_dir = (
            Path(base_dir)
            if base_dir is not None
            else default_credential_path().parent
        )
        self._per_user = per_user

    @property
    def path(self) -> Path:
        return self._effective_path()

    def _effective_path(self) -> Path:
        """Resolve the credential file for the current request's account scope."""

        if self._explicit_path is not None:
            return self._explicit_path
        if self._per_user:
            user_id = (get_current_user_id() or "").strip()
            safe_id = (
                user_id
                if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", user_id)
                else "_none"
            )
            return self._base_dir / "users" / safe_id / CREDENTIAL_FILE_NAME
        return self._base_dir / CREDENTIAL_FILE_NAME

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
        profiles = raw.get("profiles") if isinstance(raw.get("profiles"), dict) else {}
        active = str(raw.get("activeProfileId") or "default")
        profiles[active] = {
            "name": str((profiles.get(active) or {}).get("name") or "默认配置"),
            "provider": config.provider,
            "baseUrl": config.base_url,
            "model": config.model,
            "apiKey": api_key,
        }
        raw["profiles"] = profiles
        raw["activeProfileId"] = active
        self._write_raw(raw)

    def save_config(self, config: ModelConfig) -> None:
        """Update non-secret settings without requiring the key to be resent."""

        raw = self._read_raw()
        raw.update({"provider": config.provider, "baseUrl": config.base_url, "model": config.model})
        profiles = raw.get("profiles") if isinstance(raw.get("profiles"), dict) else {}
        active = str(raw.get("activeProfileId") or "default")
        entry = dict(profiles.get(active) or {})
        entry.update({
            "provider": config.provider,
            "baseUrl": config.base_url,
            "model": config.model,
        })
        profiles[active] = entry
        raw["profiles"] = profiles
        raw["activeProfileId"] = active
        self._write_raw(raw)

    @staticmethod
    def _valid_profile_id(profile_id: str) -> str:
        value = (profile_id or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", value):
            raise BusinessRuleError("配置标识格式无效")
        return value

    def profile_views(self) -> dict:
        """Return masked profiles plus active id (never includes keys)."""

        raw = self._read_raw()
        profiles = raw.get("profiles") if isinstance(raw.get("profiles"), dict) else {}
        active = str(raw.get("activeProfileId") or "")
        if not profiles:
            config = ModelConfig.normalize(
                raw.get("provider", "deepseek"),
                raw.get("baseUrl", "https://api.deepseek.com/v1"),
                raw.get("model", "deepseek-chat"),
            )
            key = str(raw.get("apiKey", ""))
            profiles = {
                "default": {
                    "name": "默认配置",
                    "provider": config.provider,
                    "baseUrl": config.base_url,
                    "model": config.model,
                    "apiKey": key,
                }
            }
            active = "default"
        views = []
        for profile_id, entry in profiles.items():
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("apiKey", ""))
            views.append({
                "id": profile_id,
                "name": str(entry.get("name") or profile_id),
                "provider": str(entry.get("provider") or "deepseek"),
                "baseUrl": str(entry.get("baseUrl") or ""),
                "model": str(entry.get("model") or ""),
                "keyConfigured": bool(key),
                "keyLabel": self._mask_key(key),
                "active": profile_id == active,
            })
        if not active and views:
            active = views[0]["id"]
        return {"profiles": views, "activeProfileId": active}

    @staticmethod
    def _mask_key(key: str) -> str:
        if not key:
            return ""
        return f"已配置（末尾 {key[-4:]}）" if len(key) >= 4 else "已配置"

    def save_profile(
        self, profile_id: str, name: str, config: ModelConfig, api_key: str = ""
    ) -> None:
        profile_id = self._valid_profile_id(profile_id)
        name = (name or "").strip()
        if not name:
            raise BusinessRuleError("配置名称不能为空")
        if len(name) > 60:
            raise BusinessRuleError("配置名称过长")
        raw = self._read_raw()
        profiles = raw.get("profiles") if isinstance(raw.get("profiles"), dict) else {}
        existing = profiles.get(profile_id) if isinstance(profiles.get(profile_id), dict) else {}
        key = (api_key or "").strip() or str(existing.get("apiKey") or "")
        if not key:
            raise BusinessRuleError("新建模型配置需要填写 API Key（本机模型可填 ollama）")
        if len(key) > 512:
            raise BusinessRuleError("API Key 过长")
        profiles[profile_id] = {
            "name": name,
            "provider": config.provider,
            "baseUrl": config.base_url,
            "model": config.model,
            "apiKey": key,
        }
        active = str(raw.get("activeProfileId") or "")
        if not active or active not in profiles:
            active = profile_id
        raw["profiles"] = profiles
        raw["activeProfileId"] = active
        self._sync_active_fields(raw, profiles, active)
        self._write_raw(raw)

    def activate_profile(self, profile_id: str) -> None:
        profile_id = self._valid_profile_id(profile_id)
        raw = self._read_raw()
        profiles = raw.get("profiles") if isinstance(raw.get("profiles"), dict) else {}
        entry = profiles.get(profile_id)
        if not isinstance(entry, dict):
            raise BusinessRuleError("模型配置不存在")
        if not entry.get("apiKey"):
            raise BusinessRuleError("该配置尚未填写 API Key")
        raw["activeProfileId"] = profile_id
        raw["profiles"] = profiles
        self._sync_active_fields(raw, profiles, profile_id)
        self._write_raw(raw)

    def delete_profile(self, profile_id: str) -> None:
        profile_id = self._valid_profile_id(profile_id)
        raw = self._read_raw()
        profiles = raw.get("profiles") if isinstance(raw.get("profiles"), dict) else {}
        active = str(raw.get("activeProfileId") or "default")
        if profile_id not in profiles:
            raise BusinessRuleError("模型配置不存在")
        if profile_id == active:
            raise BusinessRuleError("不能删除当前使用中的模型配置")
        profiles.pop(profile_id, None)
        raw["profiles"] = profiles
        self._write_raw(raw)

    @staticmethod
    def _sync_active_fields(raw: dict, profiles: dict, active: str) -> None:
        entry = profiles.get(active) if isinstance(profiles.get(active), dict) else None
        if not entry:
            return
        raw.update({
            "provider": entry.get("provider", "deepseek"),
            "baseUrl": entry.get("baseUrl", ""),
            "model": entry.get("model", ""),
            "apiKey": entry.get("apiKey", ""),
        })

    def clear(self) -> None:
        path = self._effective_path()
        if path.exists():
            path.unlink()

    def _read_raw(self) -> dict:
        path = self._effective_path()
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ConflictError("模型配置损坏，请在设置中重新保存") from exc
        return data if isinstance(data, dict) else {}

    def _write_raw(self, raw: dict) -> None:
        path = self._effective_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(raw, ensure_ascii=False, indent=2) + "\n"
        # Write to a sibling temp file then replace, so a crash never leaves a
        # half-written credential that could be read as valid JSON.
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
        )
        tmp = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
            self._harden(tmp)
            os.replace(tmp, path)
            self._harden(path)
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                logger.warning("temporary credential file cleanup failed")
            raise

    @staticmethod
    def _harden(path: Path) -> None:
        """Best-effort restrict the file to the current user."""

        harden_private_file(path)
