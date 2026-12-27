"""Central account service: password auth, sessions, invitations and admin accounts."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import string
import threading
import time
from datetime import datetime, timedelta, timezone

from app.contracts.auth import (
    AdminAuditView,
    AdminOverview,
    AdminResetPasswordResult,
    AdminUserCreateRequest,
    AdminUserUpdateRequest,
    AdminUserView,
    CentralAuthConfig,
    CentralLoginRequest,
    CentralRegisterRequest,
    CentralSessionView,
    CentralSetupRequest,
    CentralUserView,
    ChangePasswordRequest,
    ClientStatsReport,
    ClientStatsView,
    InvitationCreateRequest,
    InvitationView,
    LoginAuditPage,
    LoginAuditView,
    RegistrationSettingsView,
    RegistrationSettingsUpdateRequest,
)
from app.models import (
    AuthenticationError,
    AuthorizationError,
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    WorkbenchError,
)
from app.storage.central_db import CentralDB
from app.timeutil import month_start_utc, parse_filter_time_utc, today_start_utc

SESSION_TTL = timedelta(days=7)
ADMIN_TICKET_TTL_SECONDS = 120
LOGIN_FAILURE_LIMIT = 5
LOGIN_FAILURE_WINDOW_SECONDS = 15 * 60
CLIENT_STATS_STALE_SECONDS = 24 * 3600
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fff]{3,32}$")
INVITATION_CODE_ALPHABET = string.ascii_uppercase + string.digits


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    if value.utcoffset() is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _parse(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hash_password(password: str) -> str:
    """Hash a password with stdlib scrypt and a per-password random salt."""

    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32
    )
    return f"scrypt$16384$8$1${_b64(salt)}${_b64(derived)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n_raw, r_raw, p_raw, salt_raw, hash_raw = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_raw)
        expected = base64.b64decode(hash_raw)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_raw),
            r=int(r_raw),
            p=int(p_raw),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, MemoryError):
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _validate_username(username: str) -> str:
    cleaned = (username or "").strip()
    if not USERNAME_PATTERN.fullmatch(cleaned):
        raise BusinessRuleError("用户名需为 3～32 位字母、数字、下划线或中文")
    return cleaned


def _validate_display_name(display_name: str) -> str:
    cleaned = (display_name or "").strip()
    if not cleaned:
        raise BusinessRuleError("显示名不能为空")
    if len(cleaned) > 50:
        raise BusinessRuleError("显示名不能超过 50 个字符")
    return cleaned


def _validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < 8:
        raise BusinessRuleError("密码至少需要 8 位")
    if len(password) > 128:
        raise BusinessRuleError("密码不能超过 128 位")
    return password


def _temporary_password() -> str:
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))


def _generate_invite_code() -> str:
    return "".join(secrets.choice(INVITATION_CODE_ALPHABET) for _ in range(8))


class CentralAuthService:
    """All account state transitions for the central service."""

    def __init__(self, db: CentralDB, standalone: bool = False):
        self._db = db
        self._standalone = bool(standalone)
        self._failure_lock = threading.Lock()
        # Keyed by (username.lower(), ip) and ip alone so either dimension can
        # independently lock out repeated failures (see design §10).
        self._failures: dict[tuple[str, str], list[float]] = {}
        self._ip_failures: dict[str, list[float]] = {}
        self._registration_failures: dict[str, list[float]] = {}
        self._setup_failures: dict[str, list[float]] = {}
        self._ticket_lock = threading.Lock()
        # One-time admin SSO tickets issued to an already-authenticated client.
        self._admin_tickets: dict[str, tuple[str, float]] = {}

    # --- configuration / setup -------------------------------------------

    @property
    def setup_allowed(self) -> bool:
        """Whether public first-run admin initialization is available.

        The standalone desktop distribution never allows creating an admin
        account from the client UI; administrators are provisioned explicitly
        by the maintainer (CLI / server-side setup token).
        """

        return not self._standalone

    def has_admin(self) -> bool:
        with self._db.read() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM users WHERE role = 'admin'"
            ).fetchone()
            return int(row["count"]) > 0

    def get_registration_mode(self) -> str:
        with self._db.read() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = 'registration_mode'"
            ).fetchone()
        if row:
            value = row["value"]
            return value if value in ("invite", "open", "closed") else "invite"
        # Fresh standalone installs have no admin yet; allow ordinary users to
        # self-register as role=user without an invitation code.
        if self._standalone and not self.has_admin():
            return "open"
        return "invite"

    def config(self) -> CentralAuthConfig:
        return CentralAuthConfig(
            initialized=self.has_admin(),
            registration_mode=self.get_registration_mode(),
            setup_allowed=self.setup_allowed,
        )

    def setup(
        self,
        payload: CentralSetupRequest,
        user_agent: str = "",
        ip: str = "",
    ) -> CentralSessionView:
        if self._standalone:
            raise WorkbenchError(
                "AUTH_SETUP_FORBIDDEN",
                "独立版不支持创建管理员账号，请直接注册普通用户",
                403,
            )
        username = _validate_username(payload.username)
        display_name = _validate_display_name(payload.display_name)
        password = _validate_password(payload.password)
        now = _utc_now()
        with self._db.write() as conn:
            if conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'admin'").fetchone()["c"] > 0:
                raise ConflictError("系统已初始化，不能重复创建管理员")
            user_id = f"u-{secrets.token_hex(8)}"
            conn.execute(
                """INSERT INTO users
                   (id, username, display_name, password_hash, role, status,
                    must_change_password, signup_source, created_at)
                   VALUES (?, ?, ?, ?, 'admin', 'active', 0, 'admin', ?)""",
                (user_id, username, display_name, hash_password(password), _iso(now)),
            )
            token, csrf, expires = self._insert_session(conn, user_id, user_agent)
            self._audit(conn, username, user_id, True, "setup", ip)
            return self._session_view(conn, user_id, token, csrf, expires)

    # --- login / register ------------------------------------------------

    def login(
        self,
        payload: CentralLoginRequest,
        ip: str = "",
        user_agent: str = "",
    ) -> CentralSessionView:
        username = payload.username.strip()
        key = (username.lower(), ip or "")
        self._check_rate_limit(key, ip)
        with self._db.read() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username,)
            ).fetchone()
        if row is None or not verify_password(payload.password, row["password_hash"]):
            with self._db.write() as conn:
                self._audit(conn, username, row["id"] if row else None, False, "bad_credentials", ip)
            self._record_failure(key, ip)
            raise WorkbenchError("AUTH_INVALID_CREDENTIALS", "用户名或密码错误", 401)
        if row["status"] != "active":
            # Record the real reason for admin audit, but return the same
            # external error as bad credentials to prevent account enumeration.
            with self._db.write() as conn:
                self._audit(conn, username, row["id"], False, "disabled", ip)
            self._record_failure(key, ip)
            raise WorkbenchError("AUTH_INVALID_CREDENTIALS", "用户名或密码错误", 401)
        now = _utc_now()
        with self._db.write() as conn:
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (_iso(now),))
            token, csrf, expires = self._insert_session(conn, row["id"], user_agent)
            conn.execute(
                "UPDATE users SET last_login_at = ? WHERE id = ?", (_iso(now), row["id"])
            )
            self._audit(conn, username, row["id"], True, "login", ip)
            session = self._session_view(conn, row["id"], token, csrf, expires)
        self._clear_failures(key)
        return session

    def register(
        self,
        payload: CentralRegisterRequest,
        ip: str = "",
        user_agent: str = "",
    ) -> CentralSessionView:
        self.check_registration_rate_limit(ip)
        try:
            session = self._register(payload, ip=ip, user_agent=user_agent)
        except WorkbenchError:
            self._record_registration_failure(ip)
            raise
        self._clear_registration_failures(ip)
        return session

    def _register(
        self,
        payload: CentralRegisterRequest,
        ip: str = "",
        user_agent: str = "",
    ) -> CentralSessionView:
        mode = self.get_registration_mode()
        if mode == "closed":
            raise BusinessRuleError("当前未开放注册，请联系管理员开通账号")
        username = _validate_username(payload.username)
        display_name = _validate_display_name(payload.display_name)
        password = _validate_password(payload.password)
        now = _utc_now()
        with self._db.write() as conn:
            invite_row = None
            if mode == "invite":
                code = (payload.invite_code or "").strip().upper()
                if not code:
                    raise BusinessRuleError("请输入邀请码")
                invite_row = conn.execute(
                    "SELECT * FROM invitations WHERE code = ?", (code,)
                ).fetchone()
                if (
                    invite_row is None
                    or invite_row["status"] != "active"
                    or (
                        invite_row["expires_at"]
                        and _parse(invite_row["expires_at"]) <= now
                    )
                    or invite_row["used_count"] >= invite_row["max_uses"]
                ):
                    raise BusinessRuleError("邀请码无效、已过期或已用完")
            user_id = f"u-{secrets.token_hex(8)}"
            try:
                conn.execute(
                    """INSERT INTO users
                       (id, username, display_name, password_hash, role, status,
                        must_change_password, signup_source, created_at)
                       VALUES (?, ?, ?, ?, 'user', 'active', 0, ?, ?)""",
                    (
                        user_id, username, display_name, hash_password(password),
                        "invite" if mode == "invite" else "open", _iso(now),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise BusinessRuleError("用户名已被使用") from exc
            if invite_row is not None:
                used = int(invite_row["used_count"]) + 1
                new_status = "used" if used >= int(invite_row["max_uses"]) else "active"
                conn.execute(
                    "UPDATE invitations SET used_count = ?, status = ? WHERE id = ?",
                    (used, new_status, invite_row["id"]),
                )
            token, csrf, expires = self._insert_session(conn, user_id, user_agent)
            self._audit(conn, username, user_id, True, "register", ip)
            return self._session_view(conn, user_id, token, csrf, expires)

    def authenticate(self, token: str) -> tuple[CentralUserView, dict]:
        if not token:
            raise AuthenticationError("请先登录")
        token_hash = _hash_token(token)
        now = _utc_now()
        with self._db.read() as conn:
            row = conn.execute(
                """SELECT s.token_hash, s.csrf_token, s.expires_at, s.user_id, u.*
                   FROM sessions s JOIN users u ON u.id = s.user_id
                   WHERE s.token_hash = ?""",
                (token_hash,),
            ).fetchone()
        if row is None or _parse(row["expires_at"]) <= now:
            if row is not None:
                with self._db.write() as conn:
                    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
            raise AuthenticationError("登录已失效，请重新登录")
        if row["status"] != "active":
            raise AuthenticationError("账号已被停用")
        user = self._row_to_user(row)
        session = {
            "token_hash": row["token_hash"],
            "csrf_token": row["csrf_token"],
            "user_id": row["user_id"],
            "expires_at": _parse(row["expires_at"]),
        }
        return user, session

    def create_admin_ticket(self, token: str) -> str:
        """Issue a short-lived, single-use ticket for an authenticated admin.

        The client desktop holds a central session for API calls but does not
        share it with the browser. Exchanging this ticket creates a dedicated
        admin session so opening "管理后台" does not require a second login.
        """

        user, _ = self.authenticate(token)
        self.verify_admin(user)
        ticket = secrets.token_urlsafe(32)
        now = time.monotonic()
        with self._ticket_lock:
            self._admin_tickets = {
                key: value
                for key, value in self._admin_tickets.items()
                if value[1] > now
            }
            self._admin_tickets[ticket] = (user.id, now + ADMIN_TICKET_TTL_SECONDS)
        return ticket

    def exchange_admin_ticket(
        self, ticket: str, ip: str = "", user_agent: str = ""
    ) -> CentralSessionView:
        now = time.monotonic()
        with self._ticket_lock:
            entry = self._admin_tickets.pop((ticket or "").strip(), None)
        if entry is None or entry[1] <= now:
            raise AuthenticationError("后台快捷登录票据无效或已过期，请重新登录")
        user_id, _ = entry
        with self._db.write() as conn:
            row = conn.execute(
                "SELECT status, role FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if row is None or row["status"] != "active" or row["role"] != "admin":
                raise AuthenticationError("管理员账号不可用，请重新登录")
            token, csrf, expires = self._insert_session(conn, user_id, user_agent)
            self._audit(conn, self._username_of(conn, user_id), user_id, True, "admin_ticket", ip)
            return self._session_view(conn, user_id, token, csrf, expires)

    @staticmethod
    def _username_of(conn, user_id: str) -> str:
        row = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
        return str(row["username"]) if row else ""

    def logout(self, token_hash: str) -> None:
        with self._db.write() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def change_password(
        self, session: dict, payload: ChangePasswordRequest
    ) -> CentralUserView:
        new_password = _validate_password(payload.new_password)
        user_id = session["user_id"]
        with self._db.write() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                raise AuthenticationError("账号不存在")
            if not verify_password(payload.old_password, row["password_hash"]):
                raise BusinessRuleError("当前密码不正确")
            conn.execute(
                """UPDATE users SET password_hash = ?, must_change_password = 0
                   WHERE id = ?""",
                (hash_password(new_password), user_id),
            )
            conn.execute(
                "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                (user_id, session["token_hash"]),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._row_to_user(updated)

    # --- admin: users ----------------------------------------------------

    def list_users(self) -> list[CentralUserView]:
        with self._db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM users ORDER BY created_at ASC, username ASC"
            ).fetchall()
        return [self._row_to_user(row) for row in rows]

    def create_user(
        self,
        payload: AdminUserCreateRequest,
        actor_id: str = "",
        ip: str = "",
    ) -> CentralUserView:
        username = _validate_username(payload.username)
        display_name = _validate_display_name(payload.display_name)
        password = _validate_password(payload.password)
        now = _utc_now()
        user_id = f"u-{secrets.token_hex(8)}"
        with self._db.write() as conn:
            try:
                conn.execute(
                    """INSERT INTO users
                       (id, username, display_name, password_hash, role, status,
                        must_change_password, signup_source, created_at)
                       VALUES (?, ?, ?, ?, ?, 'active', ?, 'admin', ?)""",
                    (
                        user_id, username, display_name, hash_password(password),
                        payload.role, 1 if payload.must_change_password else 0, _iso(now),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise BusinessRuleError("用户名已被使用") from exc
            self._record_admin_audit(
                conn, actor_id, "user.create", "user", user_id,
                f"username={username} role={payload.role}",
            )
            self._audit(conn, username, user_id, True, f"admin_create:{actor_id}", ip)
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._row_to_user(row)

    def update_user(
        self, target_id: str, payload: AdminUserUpdateRequest, actor_id: str
    ) -> CentralUserView:
        with self._db.write() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
            if row is None:
                raise NotFoundError("账号不存在")
            new_role = payload.role if payload.role is not None else row["role"]
            new_status = payload.status if payload.status is not None else row["status"]
            new_display = (
                _validate_display_name(payload.display_name)
                if payload.display_name is not None
                else row["display_name"]
            )
            if target_id == actor_id and new_status != "active":
                raise BusinessRuleError("不能停用当前登录账号")
            if target_id == actor_id and new_role != "admin":
                raise BusinessRuleError("不能取消自己的管理员角色")
            removing_active_admin = (
                row["role"] == "admin"
                and row["status"] == "active"
                and (new_role != "admin" or new_status != "active")
            )
            if removing_active_admin:
                others = conn.execute(
                    "SELECT COUNT(*) AS c FROM users WHERE role = 'admin' AND status = 'active' AND id != ?",
                    (target_id,),
                ).fetchone()["c"]
                if int(others) == 0:
                    raise BusinessRuleError("至少保留一名启用的管理员")
            conn.execute(
                "UPDATE users SET display_name = ?, role = ?, status = ? WHERE id = ?",
                (new_display, new_role, new_status, target_id),
            )
            if new_status != "active":
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (target_id,))
            self._record_admin_audit(
                conn, actor_id, "user.update", "user", target_id,
                f"role={new_role} status={new_status}",
            )
            self._audit(conn, row["username"], target_id, True, f"admin_update:{actor_id}", "")
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
            return self._row_to_user(updated)

    def reset_password(
        self, target_id: str, new_password: str | None, actor_id: str
    ) -> AdminResetPasswordResult:
        password = _validate_password(new_password) if new_password else _temporary_password()
        with self._db.write() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
            if row is None:
                raise NotFoundError("账号不存在")
            conn.execute(
                "UPDATE users SET password_hash = ?, must_change_password = 1 WHERE id = ?",
                (hash_password(password), target_id),
            )
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (target_id,))
            self._record_admin_audit(
                conn, actor_id, "user.reset_password", "user", target_id, ""
            )
            self._audit(conn, row["username"], target_id, True, f"admin_reset:{actor_id}", "")
        return AdminResetPasswordResult(user_id=target_id, temporary_password=password)

    # --- admin: invitations & registration mode --------------------------

    def create_invitation(
        self, actor_id: str, payload: InvitationCreateRequest
    ) -> InvitationView:
        now = _utc_now()
        if payload.expires_at is not None and payload.expires_at <= now:
            raise BusinessRuleError("邀请码有效期必须晚于当前时间")
        with self._db.write() as conn:
            code = _generate_invite_code()
            while conn.execute("SELECT 1 FROM invitations WHERE code = ?", (code,)).fetchone():
                code = _generate_invite_code()
            invitation_id = f"inv-{secrets.token_hex(6)}"
            conn.execute(
                """INSERT INTO invitations
                   (id, code, created_by, expires_at, max_uses, used_count, status, note, created_at)
                   VALUES (?, ?, ?, ?, ?, 0, 'active', ?, ?)""",
                (
                    invitation_id, code, actor_id,
                    _iso(payload.expires_at) if payload.expires_at else None,
                    payload.max_uses, payload.note.strip(), _iso(now),
                ),
            )
            row = conn.execute("SELECT * FROM invitations WHERE id = ?", (invitation_id,)).fetchone()
            self._record_admin_audit(
                conn, actor_id, "invitation.create", "invitation", invitation_id,
                f"maxUses={payload.max_uses}",
            )
            return self._row_to_invitation(row, now)

    def list_invitations(self) -> list[InvitationView]:
        now = _utc_now()
        with self._db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM invitations ORDER BY created_at DESC"
            ).fetchall()
        return [self._row_to_invitation(row, now) for row in rows]

    def revoke_invitation(self, invitation_id: str, actor_id: str = "") -> None:
        with self._db.write() as conn:
            row = conn.execute(
                "SELECT * FROM invitations WHERE id = ?", (invitation_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("邀请码不存在")
            if row["status"] == "revoked":
                return
            conn.execute(
                "UPDATE invitations SET status = 'revoked' WHERE id = ?", (invitation_id,)
            )
            self._record_admin_audit(
                conn, actor_id, "invitation.revoke", "invitation", invitation_id, ""
            )

    def get_registration_settings(self) -> RegistrationSettingsView:
        return RegistrationSettingsView(registration_mode=self.get_registration_mode())

    def set_registration_settings(
        self, payload: RegistrationSettingsUpdateRequest, actor_id: str
    ) -> RegistrationSettingsView:
        now = _utc_now()
        with self._db.write() as conn:
            conn.execute(
                """INSERT INTO app_settings (key, value, updated_by, updated_at)
                   VALUES ('registration_mode', ?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET
                     value = excluded.value, updated_by = excluded.updated_by,
                     updated_at = excluded.updated_at""",
                (payload.registration_mode, actor_id, _iso(now)),
            )
            self._record_admin_audit(
                conn, actor_id, "settings.registration", "settings", "registration_mode",
                f"registrationMode={payload.registration_mode}",
            )
        return self.get_registration_settings()

    # --- client stats / admin overview -----------------------------------

    def report_client_stats(
        self, user_id: str, payload: ClientStatsReport
    ) -> ClientStatsView:
        now = _utc_now()
        with self._db.write() as conn:
            conn.execute(
                """INSERT INTO client_stats
                   (user_id, work_count, chapter_count, total_words, today_words,
                    client_version, reported_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET
                     work_count = excluded.work_count,
                     chapter_count = excluded.chapter_count,
                     total_words = excluded.total_words,
                     today_words = excluded.today_words,
                     client_version = excluded.client_version,
                     reported_at = excluded.reported_at""",
                (
                    user_id, payload.work_count, payload.chapter_count,
                    payload.total_words, payload.today_words,
                    payload.client_version.strip()[:50], _iso(now),
                ),
            )
            row = conn.execute(
                "SELECT * FROM client_stats WHERE user_id = ?", (user_id,)
            ).fetchone()
        return self._row_to_client_stats(row)

    def list_admin_users(self) -> list[AdminUserView]:
        with self._db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM users ORDER BY created_at ASC, username ASC"
            ).fetchall()
            stats_rows = conn.execute("SELECT * FROM client_stats").fetchall()
            model_rows = conn.execute(
                """SELECT g.user_id AS user_id, COUNT(*) AS c
                   FROM model_grants g
                   JOIN model_channels c ON c.id = g.channel_id
                   WHERE g.status = 'active' AND c.active = 1
                   GROUP BY g.user_id"""
            ).fetchall()
        stats_by_user = {
            row["user_id"]: self._row_to_client_stats(row) for row in stats_rows
        }
        active_models = {row["user_id"]: int(row["c"] or 0) for row in model_rows}
        return [
            AdminUserView(
                user=self._row_to_user(row),
                stats=stats_by_user.get(row["id"]),
                active_model_count=active_models.get(row["id"], 0),
            )
            for row in rows
        ]

    def stats_overview(self) -> AdminOverview:
        now = _utc_now()
        today_start = today_start_utc(now)
        month_start = month_start_utc(now)
        week_start = now - timedelta(days=7)
        stale_before = now - timedelta(seconds=CLIENT_STATS_STALE_SECONDS)
        today_iso = _iso(today_start)
        month_iso = _iso(month_start)
        week_iso = _iso(week_start)
        with self._db.read() as conn:
            account_total = int(conn.execute(
                "SELECT COUNT(*) AS c FROM users"
            ).fetchone()["c"])
            account_active = int(conn.execute(
                "SELECT COUNT(*) AS c FROM users WHERE status = 'active'"
            ).fetchone()["c"])
            account_new_today = int(conn.execute(
                "SELECT COUNT(*) AS c FROM users WHERE created_at >= ?", (today_iso,)
            ).fetchone()["c"])
            active_today = int(conn.execute(
                """SELECT COUNT(DISTINCT user_id) AS c FROM login_audit
                   WHERE ok = 1 AND user_id IS NOT NULL AND created_at >= ?
                     AND reason IN ('login', 'setup', 'register')""",
                (today_iso,),
            ).fetchone()["c"])
            active_week = int(conn.execute(
                """SELECT COUNT(DISTINCT user_id) AS c FROM login_audit
                   WHERE ok = 1 AND user_id IS NOT NULL AND created_at >= ?
                     AND reason IN ('login', 'setup', 'register')""",
                (week_iso,),
            ).fetchone()["c"])
            active_ids = {
                row["id"] for row in conn.execute(
                    "SELECT id FROM users WHERE status = 'active'"
                ).fetchall()
            }
            stats_rows = conn.execute("SELECT * FROM client_stats").fetchall()
            ai_today = conn.execute(
                """SELECT COUNT(*) AS calls, COALESCE(SUM(cost), 0.0) AS cost
                   FROM model_usage WHERE created_at >= ?""",
                (today_iso,),
            ).fetchone()
            ai_month = conn.execute(
                """SELECT COUNT(*) AS calls,
                          COALESCE(SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END), 0) AS failed,
                          COALESCE(SUM(total_tokens), 0) AS tokens,
                          COALESCE(SUM(cost), 0.0) AS cost
                   FROM model_usage WHERE created_at >= ?""",
                (month_iso,),
            ).fetchone()
            ai_week = conn.execute(
                """SELECT COALESCE(SUM(cost), 0.0) AS cost
                   FROM model_usage WHERE created_at >= ?""",
                (week_iso,),
            ).fetchone()
        work_total = chapter_total = word_total = today_word_total = 0
        reported_account_count = stale_account_count = 0
        last_reported_at: datetime | None = None
        for row in stats_rows:
            work_total += int(row["work_count"] or 0)
            chapter_total += int(row["chapter_count"] or 0)
            word_total += int(row["total_words"] or 0)
            today_word_total += int(row["today_words"] or 0)
            reported_at = _parse(row["reported_at"])
            if last_reported_at is None or reported_at > last_reported_at:
                last_reported_at = reported_at
            if row["user_id"] in active_ids:
                reported_account_count += 1
                if reported_at < stale_before:
                    stale_account_count += 1
        stale_account_count += max(0, len(active_ids) - reported_account_count)
        return AdminOverview(
            account_total=account_total,
            account_active=account_active,
            account_new_today=account_new_today,
            active_today=active_today,
            active_last_7_days=active_week,
            work_total=work_total,
            chapter_total=chapter_total,
            word_total=word_total,
            today_word_total=today_word_total,
            reported_account_count=reported_account_count,
            stale_account_count=stale_account_count,
            last_reported_at=last_reported_at,
            server_time=now,
            ai_calls_today=int(ai_today["calls"] or 0),
            ai_calls_month=int(ai_month["calls"] or 0),
            ai_failed_month=int(ai_month["failed"] or 0),
            ai_tokens_month=int(ai_month["tokens"] or 0),
            ai_cost_today=round(float(ai_today["cost"] or 0.0), 6),
            ai_cost_month=round(float(ai_month["cost"] or 0.0), 6),
            ai_cost_7_days=round(float(ai_week["cost"] or 0.0), 6),
        )

    def list_admin_audit(
        self, limit: int = 100, offset: int = 0, action: str = ""
    ) -> list[AdminAuditView]:
        safe_limit = max(1, min(int(limit), 500))
        safe_offset = max(0, int(offset))
        action_filter = (action or "").strip()
        clauses: list[str] = []
        params: list[object] = []
        if action_filter:
            clauses.append("a.action LIKE ?")
            params.append(f"{action_filter}%")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._db.read() as conn:
            rows = conn.execute(
                f"""SELECT a.*, COALESCE(u.username, '') AS actor_username
                   FROM admin_audit a LEFT JOIN users u ON u.id = a.actor_id
                   {where}
                   ORDER BY a.id DESC LIMIT ? OFFSET ?""",
                (*params, safe_limit, safe_offset),
            ).fetchall()
        return [
            AdminAuditView(
                id=int(row["id"]),
                actor_id=row["actor_id"],
                actor_username=row["actor_username"],
                action=row["action"],
                target_type=row["target_type"] or "",
                target_id=row["target_id"] or "",
                detail=row["detail"] or "",
                created_at=_parse(row["created_at"]),
            )
            for row in rows
        ]

    def list_login_audit(
        self,
        username: str = "",
        ok: str | None = None,
        start: str | None = None,
        end: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> LoginAuditPage:
        safe_limit = max(1, min(int(limit), 200))
        safe_offset = max(0, int(offset))
        clauses: list[str] = []
        params: list[object] = []
        name = (username or "").strip()
        if name:
            clauses.append("username LIKE ?")
            params.append(f"%{name}%")
        ok_text = (ok or "").strip().lower()
        if ok_text in ("true", "1", "ok"):
            clauses.append("ok = 1")
        elif ok_text in ("false", "0", "fail"):
            clauses.append("ok = 0")
        start_iso = parse_filter_time_utc(start)
        end_iso = parse_filter_time_utc(end, end=True)
        if start_iso:
            clauses.append("created_at >= ?")
            params.append(start_iso)
        if end_iso:
            clauses.append("created_at < ?")
            params.append(end_iso)
        if start_iso and end_iso and start_iso >= end_iso:
            raise BusinessRuleError("开始时间必须早于结束时间")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._db.read() as conn:
            total = int(conn.execute(
                f"SELECT COUNT(*) AS c FROM login_audit {where}", params
            ).fetchone()["c"])
            rows = conn.execute(
                f"""SELECT * FROM login_audit {where}
                    ORDER BY id DESC LIMIT ? OFFSET ?""",
                (*params, safe_limit, safe_offset),
            ).fetchall()
        return LoginAuditPage(
            items=[
                LoginAuditView(
                    id=int(row["id"]),
                    username=row["username"] or "",
                    user_id=row["user_id"],
                    ok=bool(row["ok"]),
                    reason=row["reason"] or "",
                    ip=row["ip"] or "",
                    created_at=_parse(row["created_at"]),
                )
                for row in rows
            ],
            total=total,
            limit=safe_limit,
            offset=safe_offset,
        )

    # --- helpers ---------------------------------------------------------

    def _insert_session(self, conn, user_id: str, user_agent: str):
        now = _utc_now()
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24)
        expires = now + SESSION_TTL
        conn.execute(
            """INSERT INTO sessions
               (token_hash, user_id, csrf_token, created_at, expires_at, last_seen_at, user_agent)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                _hash_token(token), user_id, csrf, _iso(now), _iso(expires),
                _iso(now), (user_agent or "")[:300],
            ),
        )
        return token, csrf, expires

    def _session_view(self, conn, user_id: str, token: str, csrf: str, expires: datetime):
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return CentralSessionView(
            token=token, csrf_token=csrf, expires_at=expires, user=self._row_to_user(row)
        )

    @staticmethod
    def _row_to_user(row) -> CentralUserView:
        return CentralUserView(
            id=row["id"],
            username=row["username"],
            display_name=row["display_name"],
            role=row["role"],
            status=row["status"],
            must_change_password=bool(row["must_change_password"]),
            signup_source=row["signup_source"],
            created_at=_parse(row["created_at"]),
            last_login_at=_parse(row["last_login_at"]) if row["last_login_at"] else None,
        )

    @staticmethod
    def _row_to_client_stats(row) -> ClientStatsView:
        return ClientStatsView(
            user_id=row["user_id"],
            work_count=int(row["work_count"] or 0),
            chapter_count=int(row["chapter_count"] or 0),
            total_words=int(row["total_words"] or 0),
            today_words=int(row["today_words"] or 0),
            client_version=row["client_version"] or "",
            reported_at=_parse(row["reported_at"]),
        )

    @staticmethod
    def _record_admin_audit(
        conn,
        actor_id: str,
        action: str,
        target_type: str = "",
        target_id: str = "",
        detail: str = "",
    ) -> None:
        conn.execute(
            """INSERT INTO admin_audit
               (actor_id, action, target_type, target_id, detail, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (actor_id or "", action, target_type, target_id, detail[:500], _iso(_utc_now())),
        )

    @staticmethod
    def _row_to_invitation(row, now: datetime) -> InvitationView:
        status = row["status"]
        expires_at = _parse(row["expires_at"]) if row["expires_at"] else None
        if status == "active":
            if expires_at is not None and expires_at <= now:
                status = "expired"
            elif row["used_count"] >= row["max_uses"]:
                status = "used"
        return InvitationView(
            id=row["id"],
            code=row["code"],
            created_by=row["created_by"],
            expires_at=expires_at,
            max_uses=row["max_uses"],
            used_count=row["used_count"],
            status=status,
            note=row["note"] or "",
            created_at=_parse(row["created_at"]),
        )

    @staticmethod
    def _audit(conn, username: str, user_id, ok: bool, reason: str, ip: str) -> None:
        conn.execute(
            """INSERT INTO login_audit (username, user_id, ok, reason, ip, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (username, user_id, 1 if ok else 0, reason, ip, _iso(_utc_now())),
        )

    @staticmethod
    def _prune(
        store: dict, key, cutoff: float
    ) -> list[float]:
        attempts = [item for item in store.get(key, []) if item > cutoff]
        if attempts:
            store[key] = attempts
        else:
            store.pop(key, None)
        return attempts

    def _check_window(
        self,
        store: dict,
        key,
        limit: int,
        message: str,
        code: str = "AUTH_RATE_LIMITED",
    ) -> None:
        cutoff = time.monotonic() - LOGIN_FAILURE_WINDOW_SECONDS
        with self._failure_lock:
            attempts = self._prune(store, key, cutoff)
            if len(attempts) >= limit:
                raise WorkbenchError(code, message, 429)

    def _record_window(self, store: dict, key) -> None:
        cutoff = time.monotonic() - LOGIN_FAILURE_WINDOW_SECONDS
        with self._failure_lock:
            attempts = self._prune(store, key, cutoff)
            attempts.append(time.monotonic())
            store[key] = attempts

    def _check_rate_limit(self, key: tuple[str, str], ip: str = "") -> None:
        self._check_window(
            self._failures, key, LOGIN_FAILURE_LIMIT, "登录尝试过于频繁，请稍后再试"
        )
        if ip:
            self._check_window(
                self._ip_failures, ip, LOGIN_FAILURE_LIMIT, "登录尝试过于频繁，请稍后再试"
            )

    def _record_failure(self, key: tuple[str, str], ip: str = "") -> None:
        self._record_window(self._failures, key)
        if ip:
            self._record_window(self._ip_failures, ip)

    def _clear_failures(self, key: tuple[str, str]) -> None:
        with self._failure_lock:
            self._failures.pop(key, None)

    # Registration / invitation-code verification is rate limited per IP as well.
    def check_registration_rate_limit(self, ip: str) -> None:
        if ip:
            self._check_window(
                self._registration_failures,
                ip,
                LOGIN_FAILURE_LIMIT,
                "注册或邀请码校验过于频繁，请稍后再试",
                code="AUTH_REGISTRATION_RATE_LIMITED",
            )

    def _record_registration_failure(self, ip: str) -> None:
        if ip:
            self._record_window(self._registration_failures, ip)

    def _clear_registration_failures(self, ip: str) -> None:
        if ip:
            with self._failure_lock:
                self._registration_failures.pop(ip, None)

    # Initial admin setup is a one-time public endpoint: cap probing per IP.
    def check_setup_rate_limit(self, ip: str) -> None:
        if ip:
            self._check_window(
                self._setup_failures,
                ip,
                LOGIN_FAILURE_LIMIT,
                "初始化尝试过于频繁，请稍后再试",
                code="AUTH_SETUP_RATE_LIMITED",
            )

    def record_setup_failure(self, ip: str) -> None:
        if ip:
            self._record_window(self._setup_failures, ip)

    def verify_admin(self, user: CentralUserView) -> None:
        if user.role != "admin":
            raise AuthorizationError("需要管理员权限")


__all__ = [
    "CentralAuthService",
    "hash_password",
    "verify_password",
    "SESSION_TTL",
]