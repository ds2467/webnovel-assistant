"""Local client login session store; proxies central authentication calls."""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.central_client import CentralClient
from app.models import WorkbenchError
from app.storage.atomic import atomic_write_text
from app.use_cases.auto_login import AutoLoginCookie
from app.user_context import get_current_user_id
from app.versioning import APP_VERSION, is_client_supported, upgrade_message

logger = logging.getLogger("writing_workbench")

CLIENT_SESSION_FILE_NAME = "client_sessions.json"
CENTRAL_CHANNEL_FILE_NAME = "central_channel.json"
CLIENT_SESSION_DAYS = 7
LOCAL_SESSION_COOKIE = "shimo_local_session"
# Short cooldown after a failed central probe prevents every local request from
# blocking on an unreachable central server while keeping offline writing open.
REMOTE_CHECK_COOLDOWN_SECONDS = 30.0
REMOTE_CHECK_MAX_COOLDOWN_SECONDS = 300.0
# Offline writing is a bounded grace, not an indefinite bypass: if the central
# service stays unreachable longer than this since the last confirmed login,
# the local session is invalidated and the user must sign in again.
OFFLINE_GRACE_SECONDS = 24 * 3600
# ``lastOnlineAt`` only needs minute-level accuracy for the 24h offline grace;
# rewriting the private session file on every API request made module switches
# rewrite the file (and spawn icacls) dozens of times per click.
ONLINE_STAMP_INTERVAL_SECONDS = 60.0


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
        self._auto_login = AutoLoginCookie(self._base_dir)
        self._lock = threading.RLock()
        self._check_lock = threading.Lock()
        self._cooldown_until = 0.0
        self._cooldown_seconds = REMOTE_CHECK_COOLDOWN_SECONDS

    @property
    def central_url(self) -> str:
        return self._central_url

    @property
    def sessions_path(self) -> Path:
        return self._path

    def encode_auto_login(self, username: str, password: str) -> str:
        return self._auto_login.encode(username, password)

    def decode_auto_login(self, value: str | None) -> tuple[str, str] | None:
        return self._auto_login.decode(value)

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

    @property
    def offline_grace_seconds(self) -> int:
        return OFFLINE_GRACE_SECONDS

    @staticmethod
    def _last_online(record: dict) -> datetime:
        raw = str(record.get("lastOnlineAt") or "")
        if raw:
            try:
                return _parse(raw)
            except (TypeError, ValueError):
                pass
        try:
            return _parse(str(record.get("expiresAt", ""))) - timedelta(days=CLIENT_SESSION_DAYS)
        except (TypeError, ValueError):
            return _utc_now()

    def _within_offline_grace(self, record: dict) -> bool:
        return (_utc_now() - self._last_online(record)) <= timedelta(
            seconds=OFFLINE_GRACE_SECONDS
        )

    def _expire_offline_session(self, local_token: str, record: dict) -> None:
        user = record.get("user") if isinstance(record.get("user"), dict) else {}
        logger.warning(
            "central unreachable beyond offline grace (%ss); invalidating local session user=%s last_online=%s",
            OFFLINE_GRACE_SECONDS,
            user.get("id") or "unknown",
            self._last_online(record).isoformat(),
        )
        self.invalidate(local_token)

    def _cooldown_active(self) -> bool:
        return time.monotonic() < self._cooldown_until

    def _enter_cooldown_locked(self, record: dict | None = None) -> None:
        """Extend the offline cooldown; caller must hold ``_check_lock``."""

        self._cooldown_seconds = min(
            self._cooldown_seconds * 2, REMOTE_CHECK_MAX_COOLDOWN_SECONDS
        )
        self._cooldown_until = time.monotonic() + self._cooldown_seconds
        user = (record or {}).get("user") if isinstance(record, dict) else None
        logger.warning(
            "central session revalidation unavailable; offline grace active for user=%s, skipping remote checks for %.0fs",
            user.get("id") if isinstance(user, dict) else "unknown",
            self._cooldown_seconds,
        )

    def reset_remote_check_cooldown(self) -> None:
        """Clear the offline probe cooldown (e.g. after connectivity is restored)."""

        with self._check_lock:
            self._cooldown_until = 0.0
            self._cooldown_seconds = REMOTE_CHECK_COOLDOWN_SECONDS

    def resolve_checked(self, local_token: str | None) -> dict | None:
        """Resolve local session and confirm with central that it is still valid.

        A disabled account or revoked central session invalidates the local
        login immediately. Network failures fail open with a short cooldown so
        offline writing keeps working without blocking every local request.
        """

        record = self.resolve(local_token)
        if not isinstance(record, dict):
            return None
        central_token = str(record.get("centralToken") or "")
        if not central_token:
            return record
        if self._cooldown_active():
            if not self._within_offline_grace(record):
                self._expire_offline_session(local_token, record)
                return None
            return record
        with self._check_lock:
            # Single-flight: concurrent requests share one short probe.
            if self._cooldown_active():
                if not self._within_offline_grace(record):
                    self._expire_offline_session(local_token, record)
                    return None
                return record
            try:
                remote = self._client.me(central_token)
            except WorkbenchError as exc:
                if exc.status_code in (401, 403) or exc.code in (
                    "SESSION_UNAUTHENTICATED", "AUTH_ACCOUNT_DISABLED",
                ):
                    self.invalidate(local_token)
                    return None
                if not self._within_offline_grace(record):
                    self._expire_offline_session(local_token, record)
                    return None
                self._enter_cooldown_locked(record)
                return record
            except Exception:  # noqa: BLE001 - offline mode must keep writing available
                if not self._within_offline_grace(record):
                    self._expire_offline_session(local_token, record)
                    return None
                self._enter_cooldown_locked(record)
                return record
        self.reset_remote_check_cooldown()
        if not isinstance(remote, dict) or not remote.get("id"):
            return record
        if remote.get("status") != "active":
            self.invalidate(local_token)
            return None
        key = _hash_token(local_token or "")
        now = _utc_now()
        with self._lock:
            sessions = self._load()
            current = sessions.get(key)
            if isinstance(current, dict):
                changed = False
                if remote != record.get("user"):
                    current["user"] = remote
                    changed = True
                try:
                    last_online = _parse(str(current.get("lastOnlineAt") or ""))
                except (TypeError, ValueError):
                    last_online = None
                if (
                    last_online is None
                    or (now - last_online).total_seconds() >= ONLINE_STAMP_INTERVAL_SECONDS
                ):
                    current["lastOnlineAt"] = _iso(now)
                    changed = True
                if changed:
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

    def clear_local_sessions(self) -> None:
        """Forget every local login session so the app asks for sign-in again.

        Used by the desktop shell so each launch lands on the login page even
        when the WebView still holds an old session cookie.
        """

        with self._lock:
            if self._load():
                self._save({})

    def admin_ticket(self) -> dict:
        record = self._current_record()
        return self._client.admin_ticket(
            str(record["centralToken"]), str(record["centralCsrfToken"])
        )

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

    # --- B4: online skill marketplace proxying ----------------------------

    def market_list(self, query: str = "", tag: str = "", sort: str = "hot") -> dict:
        record = self.record_for_user(get_current_user_id())
        token = (
            str(record["centralToken"])
            if isinstance(record, dict) and record.get("centralToken")
            else None
        )
        return self._client.market_list(query=query, tag=tag, sort=sort, token=token)

    def market_publish(self, package: dict) -> dict:
        record = self._current_record()
        return self._client.market_publish(
            str(record["centralToken"]), str(record["centralCsrfToken"]), package
        )

    def market_download(self, pack_id: str) -> dict:
        record = self._current_record()
        return self._client.market_download(
            str(record["centralToken"]), str(record["centralCsrfToken"]), pack_id
        )

    def market_rate(self, pack_id: str, payload: dict) -> dict:
        record = self._current_record()
        return self._client.market_rate(
            str(record["centralToken"]), str(record["centralCsrfToken"]), pack_id, payload
        )

    def market_unpublish(self, pack_id: str) -> dict:
        record = self._current_record()
        return self._client.market_unpublish(
            str(record["centralToken"]), str(record["centralCsrfToken"]), pack_id
        )

    def ai_generate(
        self, payload: dict, idempotency_key: str | None = None
    ) -> dict:
        record = self._current_record()
        return self._client.ai_generate(
            str(record["centralToken"]),
            str(record["centralCsrfToken"]),
            payload,
            idempotency_key=idempotency_key,
        )

    def ai_generate_stream(
        self, payload: dict, on_delta, idempotency_key: str | None = None
    ) -> dict:
        record = self._current_record()
        return self._client.ai_generate_stream(
            str(record["centralToken"]),
            str(record["centralCsrfToken"]),
            payload,
            on_delta,
            idempotency_key=idempotency_key,
        )

    # --- per-user default central AI channel -----------------------------

    def _channel_path(self) -> Path:
        user_id = get_current_user_id() or ""
        return self._base_dir / "users" / (user_id or "_none") / CENTRAL_CHANNEL_FILE_NAME

    def preferred_channel_id(self) -> str:
        path = self._channel_path()
        if not path.is_file():
            return ""
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return ""
        return str(data.get("channelId") or "") if isinstance(data, dict) else ""

    def set_preferred_channel_id(self, channel_id: str) -> str:
        cleaned = (channel_id or "").strip()
        if cleaned:
            mine = self.model_mine()
            channels = mine.get("channels")
            valid = any(
                isinstance(item, dict)
                and item.get("channelId") == cleaned
                and item.get("status") == "active"
                and item.get("channelActive", True)
                for item in (channels if isinstance(channels, list) else [])
            )
            if not valid:
                raise WorkbenchError("MODEL_NOT_GRANTED", "该模型通道尚未开通或已停用", 403)
        atomic_write_text(
            self._channel_path(),
            json.dumps({"channelId": cleaned}, ensure_ascii=False),
            "无法保存默认模型通道",
        )
        return cleaned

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
            "lastOnlineAt": _iso(now),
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
        atomic_write_text(self._path, content, "本地登录状态写入失败", private=True)


__all__ = [
    "ClientSessionService",
    "LOCAL_SESSION_COOKIE",
    "CLIENT_SESSION_FILE_NAME",
]