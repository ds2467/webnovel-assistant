"""Local client login session store; proxies central authentication calls."""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.central_client import CentralClient
from app.models import WorkbenchError
from app.storage.atomic import atomic_write_text
from app.user_context import get_current_user_id
from app.versioning import APP_VERSION, is_client_supported, upgrade_message

logger = logging.getLogger("writing_workbench")

CLIENT_SESSION_FILE_NAME = "client_sessions.json"
CLIENT_SESSION_DAYS = 7
LOCAL_SESSION_COOKIE = "shimo_local_session"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class ClientSessionService:
    """Persist local login sessions and keep the central token on the backend."""

    def __init__(
        self,
        base_dir: Path,
        central_url: str,
        client: CentralClient | None = None,
    ):
        self._base_dir = Path(base_dir)
        self._central_url = (central_url or "").strip().rstrip("/")
        self._client = client or CentralClient(self._central_url)
        self._path = self._base_dir / CLIENT_SESSION_FILE_NAME
        self._lock = threading.RLock()

    @property
    def central_url(self) -> str:
        return self._central_url

    @property
    def sessions_path(self) -> Path:
        return self._path

    # --- central config / auth proxying ----------------------------------

    def central_config(self) -> dict:
        return self._client.config()

    def central_health(self) -> dict:
        return self._client.health()

    def compatibility(self) -> tuple[bool, str, str]:
        """Return (supported, min_client_version, upgrade_message)."""

        try:
            health = self.central_health()
        except WorkbenchError:
            return True, "", ""
        min_version = str(health.get("minClientVersion") or "").strip()
        if not min_version or is_client_supported(APP_VERSION, min_version):
            return True, min_version, ""
        return False, min_version, upgrade_message(APP_VERSION, min_version)

    def _ensure_supported(self) -> None:
        supported, _minimum, message = self.compatibility()
        if not supported:
            raise WorkbenchError("CLIENT_VERSION_TOO_OLD", message, 426)

    def login(self, username: str, password: str) -> tuple[str, dict]:
        self._ensure_supported()
        data = self._client.login({"username": username, "password": password})
        return self._create_local_session(data)

    def register(
        self,
        username: str,
        display_name: str,
        password: str,
        invite_code: str | None = None,
    ) -> tuple[str, dict]:
        self._ensure_supported()
        payload = {
            "username": username,
            "displayName": display_name,
            "password": password,
        }
        if invite_code:
            payload["inviteCode"] = invite_code
        data = self._client.register(payload)
        return self._create_local_session(data)

    def setup(self, username: str, display_name: str, password: str) -> tuple[str, dict]:
        self._ensure_supported()
        data = self._client.setup({
            "username": username,
            "displayName": display_name,
            "password": password,
        })
        return self._create_local_session(data)

    def resolve(self, local_token: str | None) -> dict | None:
        if not local_token:
            return None
        key = _hash_token(local_token)
        now = _utc_now()
        with self._lock:
            sessions = self._load()
            record = sessions.get(key)
            if not isinstance(record, dict):
                return None
            try:
                expires_at = _parse(record.get("expiresAt", ""))
            except (TypeError, ValueError):
                sessions.pop(key, None)
                self._save(sessions)
                return None
            if expires_at <= now:
                sessions.pop(key, None)
                self._save(sessions)
                return None
            return record

    def record_for_token(self, local_token: str | None) -> dict | None:
        record = self.resolve(local_token)
        return dict(record) if isinstance(record, dict) else None

    def active_records(self) -> list[dict]:
        """Return unexpired local sessions, one newest record per account."""

        now = _utc_now()
        with self._lock:
            sessions = self._load()
            changed = False
            by_user: dict[str, tuple[datetime, dict]] = {}
            for key, record in list(sessions.items()):
                try:
                    expires_at = _parse(str(record.get("expiresAt", "")))
                except (TypeError, ValueError):
                    sessions.pop(key, None)
                    changed = True
                    continue
                if expires_at <= now:
                    sessions.pop(key, None)
                    changed = True
                    continue
                user = record.get("user")
                user_id = str(user.get("id") or "") if isinstance(user, dict) else ""
                if not user_id:
                    continue
                existing = by_user.get(user_id)
                if existing is None or expires_at > existing[0]:
                    by_user[user_id] = (expires_at, dict(record))
            if changed:
                self._save(sessions)
        return [record for _, record in by_user.values()]

    def resolve_checked(self, local_token: str | None) -> dict | None:
        """Resolve local session and confirm with central that it is still valid.

        A disabled account or revoked central session invalidates the local
        login immediately. Network failures fail open so offline writing keeps
        working for an already logged-in author.
        """

        record = self.resolve(local_token)
        if not isinstance(record, dict):
            return None
        central_token = str(record.get("centralToken") or "")
        try:
            remote = self._client.me(central_token)
        except WorkbenchError as exc:
            if exc.status_code in (401, 403) or exc.code in (
                "SESSION_UNAUTHENTICATED", "AUTH_ACCOUNT_DISABLED",
            ):
                self.invalidate(local_token)
                return None
            return record
        except Exception:  # noqa: BLE001 - offline mode must keep writing available
            logger.info("central session revalidation unavailable; using local session")
            return record
        if not isinstance(remote, dict) or not remote.get("id"):
            return record
        if remote.get("status") != "active":
            self.invalidate(local_token)
            return None
        if remote != record.get("user"):
            key = _hash_token(local_token or "")
            with self._lock:
                sessions = self._load()
                current = sessions.get(key)
                if isinstance(current, dict):
                    current["user"] = remote
                    sessions[key] = current
                    self._save(sessions)
                    record = dict(current)
        return record

    def invalidate(self, local_token: str | None) -> None:
        if not local_token:
            return
        key = _hash_token(local_token)
        with self._lock:
            sessions = self._load()
            if sessions.pop(key, None) is not None:
                self._save(sessions)

    def send_stats(self, record: dict, payload: dict) -> dict:
        return self._client.report_stats(
            str(record.get("centralToken") or ""),
            str(record.get("centralCsrfToken") or ""),
            payload,
        )

    def record_for_user(self, user_id: str | None) -> dict | None:
        if not user_id:
            return None
        for record in self.active_records():
            user = record.get("user")
            if isinstance(user, dict) and str(user.get("id") or "") == user_id:
                return record
        return None

    def _current_record(self) -> dict:
        user_id = get_current_user_id()
        record = self.record_for_user(user_id)
        if not isinstance(record, dict):
            raise WorkbenchError("SESSION_UNAUTHENTICATED", "请先登录", 401)
        if not record.get("centralToken") or not record.get("centralCsrfToken"):
            raise WorkbenchError("SESSION_UNAUTHENTICATED", "请先登录", 401)
        return record

    # --- central AI service proxying -------------------------------------

    def model_mine(self) -> dict:
        record = self._current_record()
        return self._client.model_mine(str(record["centralToken"]))

    def request_model(self, channel_id: str) -> dict:
        record = self._current_record()
        return self._client.request_model(
            str(record["centralToken"]), str(record["centralCsrfToken"]), channel_id
        )

    def ai_generate(self, payload: dict) -> dict:
        record = self._current_record()
        return self._client.ai_generate(
            str(record["centralToken"]), str(record["centralCsrfToken"]), payload
        )

    def logout(self, local_token: str | None) -> None:
        if not local_token:
            return
        key = _hash_token(local_token)
        with self._lock:
            sessions = self._load()
            record = sessions.pop(key, None)
            if record is not None:
                self._save(sessions)
        if isinstance(record, dict):
            try:
                self._client.logout(
                    str(record.get("centralToken", "")),
                    str(record.get("centralCsrfToken", "")),
                )
            except WorkbenchError:
                # Local sign-out must succeed even when the central service is offline.
                logger.info("central logout unavailable during local logout")

    def change_password(
        self, local_token: str, old_password: str, new_password: str
    ) -> dict:
        key = _hash_token(local_token)
        with self._lock:
            sessions = self._load()
            record = sessions.get(key)
            if not isinstance(record, dict):
                raise WorkbenchError("SESSION_UNAUTHENTICATED", "请先登录", 401)
            central_record = dict(record)
        user = self._client.change_password(
            str(central_record.get("centralToken", "")),
            str(central_record.get("centralCsrfToken", "")),
            {"oldPassword": old_password, "newPassword": new_password},
        )
        with self._lock:
            sessions = self._load()
            current = sessions.get(key)
            if isinstance(current, dict):
                current["user"] = user
                sessions[key] = current
                self._save(sessions)
        return user

    # --- persistence -----------------------------------------------------

    def _create_local_session(self, central_session: dict) -> tuple[str, dict]:
        user = central_session.get("user")
        if not isinstance(user, dict):
            raise WorkbenchError(
                "CENTRAL_INVALID_RESPONSE", "中心服务未返回账号信息", 502
            )
        now = _utc_now()
        try:
            expires_at = _parse(str(central_session.get("expiresAt", "")))
        except ValueError:
            expires_at = now + timedelta(days=CLIENT_SESSION_DAYS)
        if expires_at > now + timedelta(days=CLIENT_SESSION_DAYS):
            expires_at = now + timedelta(days=CLIENT_SESSION_DAYS)
        local_token = secrets.token_urlsafe(32)
        record = {
            "user": user,
            "centralToken": str(central_session.get("token", "")),
            "centralCsrfToken": str(central_session.get("csrfToken", "")),
            "expiresAt": _iso(expires_at),
        }
        with self._lock:
            sessions = self._load()
            sessions[_hash_token(local_token)] = record
            self._save(sessions)
        return local_token, record

    def _load(self) -> dict:
        if not self._path.is_file():
            return {}
        try:
            raw = json.loads(self._path.read_text("utf-8"))
            sessions = raw.get("sessions") if isinstance(raw, dict) else None
            if not isinstance(sessions, dict):
                return {}
            return {key: value for key, value in sessions.items() if isinstance(value, dict)}
        except (OSError, UnicodeError, ValueError):
            logger.warning("local client session store unreadable; treating as empty")
            return {}

    def _save(self, sessions: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(
            {"version": 1, "sessions": sessions}, ensure_ascii=False, indent=2
        ) + "\n"
        atomic_write_text(self._path, content, "本地登录状态写入失败")


__all__ = [
    "ClientSessionService",
    "LOCAL_SESSION_COOKIE",
    "CLIENT_SESSION_FILE_NAME",
]