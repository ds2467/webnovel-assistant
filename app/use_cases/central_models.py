"""Central model channels, per-user grants/quotas, AI gateway and usage ledger."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import secrets
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Callable

from app.contracts.central_models import (
    AdminModelGrantView,
    AdminUsageBucket,
    AdminUsageRecordView,
    AdminUsageReport,
    AdminUsageSummary,
    AiGenerateRequest,
    AiGenerateResult,
    ModelChannelCreateRequest,
    ModelChannelTestResult,
    ModelChannelUpdateRequest,
    ModelChannelView,
    ModelGrantApproveRequest,
    ModelGrantUpdateRequest,
    ModelMineView,
    UserModelChannelView,
)
from app.llm_credentials import ModelConfig
from app.llm_gateway import (
    DEFAULT_INPUT_CNY_PER_M,
    DEFAULT_OUTPUT_CNY_PER_M,
    LLMUnavailableError,
    StreamTransport,
    default_stream_transport,
    estimate_tokens,
    parse_token_usage,
    stream_chunk_piece,
)
from app.model_compat import is_kimi_k3_model
from app.models import BusinessRuleError, NotFoundError, WorkbenchError
from app.storage.central_db import CentralDB
from app.streaming import DeltaSink, StreamCancelled
from app.upstream_guard import validate_upstream_url
from app.timeutil import (
    QUOTA_TIMEZONE_NAME,
    month_start_utc,
    next_month_start_utc,
    parse_filter_time_utc,
)

logger = logging.getLogger("writing_workbench")

Transport = Callable[[str, dict, bytes, int], tuple[int, str]]

GRANT_STATUSES = ("pending", "active", "rejected", "disabled")
DEFAULT_UPSTREAM_TIMEOUT = 60
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF = 0.4
IDEMPOTENCY_TTL_SECONDS = 24 * 3600


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _month_start(now: datetime) -> datetime:
    """Quota months reset at 00:00 on day 1 in Beijing time."""

    return month_start_utc(now)


def _elapsed_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Never forward Authorization headers to a redirect target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _default_transport(url: str, headers: dict, body: bytes, timeout: int) -> tuple[int, str]:
    validate_upstream_url(url)
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirectHandler())
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def _mask_key(api_key: str) -> str:
    key = api_key or ""
    if len(key) <= 4:
        return "****"
    return f"****{key[-4:]}"


def _parse_filter_time(value: str | None, *, end: bool = False) -> str | None:
    """Accept YYYY-MM-DD (Beijing day) or ISO datetime and return a UTC ISO bound."""

    return parse_filter_time_utc(value, end=end)


CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value):
    """Neutralize spreadsheet formula injection for user-controlled CSV cells.

    Excel/LibreOffice treat leading ``= + - @`` (and control whitespace) as a
    formula even when the field is quoted. Prefixing ``'`` forces text while
    leaving numeric cells untouched.
    """

    if not isinstance(value, str):
        return value
    stripped = value.lstrip(" \t\r\n")
    if stripped.startswith(CSV_FORMULA_PREFIXES):
        return "'" + value
    return value


class CentralModelService:
    """Owns model channels, grants, quota checks and metered upstream calls."""

    def __init__(
        self,
        db: CentralDB,
        transport: Transport | None = None,
        timeout: int = DEFAULT_UPSTREAM_TIMEOUT,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        backoff: float = DEFAULT_BACKOFF,
        sleep: Callable[[float], None] = time.sleep,
        stream_transport: StreamTransport | None = None,
    ):
        self._db = db
        self._transport = transport or _default_transport
        self._stream_transport = stream_transport or default_stream_transport
        self._timeout = timeout
        self._max_attempts = max_attempts
        self._backoff = backoff
        self._sleep = sleep
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    # --- channel administration -----------------------------------------

    def list_channels(self) -> list[ModelChannelView]:
        with self._db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM model_channels ORDER BY active DESC, name ASC, id ASC"
            ).fetchall()
        return [self._channel_view(row) for row in rows]

    def get_channel(self, channel_id: str) -> ModelChannelView:
        with self._db.read() as conn:
            row = self._fetch_channel(conn, channel_id)
        return self._channel_view(row)

    def create_channel(
        self, payload: ModelChannelCreateRequest, actor_id: str
    ) -> ModelChannelView:
        name = payload.name.strip()
        if not name:
            raise BusinessRuleError("通道名称不能为空")
        api_key = payload.api_key.strip()
        if not api_key:
            raise BusinessRuleError("API Key 不能为空")
        config = ModelConfig.normalize(payload.provider, payload.base_url, payload.model)
        description = payload.description.strip()
        channel_id = f"mc-{secrets.token_hex(8)}"
        now = _utc_now()
        with self._db.write() as conn:
            conn.execute(
                """INSERT INTO model_channels
                   (id, name, provider, base_url, model, api_key, active, price_in, price_out,
                    disable_thinking, description, updated_by, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    channel_id, name, config.provider, config.base_url, config.model,
                    api_key, 1 if payload.active else 0, payload.price_in, payload.price_out,
                    1 if payload.disable_thinking else 0, description, actor_id, _iso(now),
                ),
            )
            self._audit(
                conn, actor_id, "model.channel.create", "model_channel", channel_id,
                f"name={name} provider={config.provider} model={config.model} "
                f"active={int(payload.active)} disableThinking={int(payload.disable_thinking)}",
            )
            row = self._fetch_channel(conn, channel_id)
        return self._channel_view(row)

    def update_channel(
        self, channel_id: str, payload: ModelChannelUpdateRequest, actor_id: str
    ) -> ModelChannelView:
        with self._db.write() as conn:
            row = self._fetch_channel(conn, channel_id)
            name = row["name"]
            provider = row["provider"]
            base_url = row["base_url"]
            model = row["model"]
            api_key = row["api_key"]
            active = bool(row["active"])
            price_in = row["price_in"]
            price_out = row["price_out"]
            disable_thinking = bool(row["disable_thinking"])
            description = row["description"] or ""
            key_updated = False
            if payload.name is not None:
                name = payload.name.strip()
                if not name:
                    raise BusinessRuleError("通道名称不能为空")
            if payload.provider is not None:
                provider = payload.provider
            if payload.base_url is not None:
                base_url = payload.base_url
            if payload.model is not None:
                model = payload.model
            config = ModelConfig.normalize(provider, base_url, model)
            if payload.api_key is not None and payload.api_key.strip():
                api_key = payload.api_key.strip()
                key_updated = True
            if payload.active is not None:
                active = payload.active
            if "price_in" in payload.model_fields_set:
                price_in = payload.price_in
            if "price_out" in payload.model_fields_set:
                price_out = payload.price_out
            if payload.disable_thinking is not None:
                disable_thinking = payload.disable_thinking
            if payload.description is not None:
                description = payload.description.strip()
            conn.execute(
                """UPDATE model_channels
                   SET name = ?, provider = ?, base_url = ?, model = ?, api_key = ?,
                       active = ?, price_in = ?, price_out = ?, disable_thinking = ?,
                       description = ?, updated_by = ?, updated_at = ?
                   WHERE id = ?""",
                (
                    name, config.provider, config.base_url, config.model, api_key,
                    1 if active else 0, price_in, price_out,
                    1 if disable_thinking else 0, description, actor_id, _iso(_utc_now()),
                    channel_id,
                ),
            )
            self._audit(
                conn, actor_id, "model.channel.update", "model_channel", channel_id,
                f"name={name} model={config.model} active={int(active)} "
                f"disableThinking={int(disable_thinking)} keyUpdated={key_updated}",
            )
            row = self._fetch_channel(conn, channel_id)
        return self._channel_view(row)

    def disable_channel(self, channel_id: str, actor_id: str) -> ModelChannelView:
        with self._db.write() as conn:
            row = self._fetch_channel(conn, channel_id)
            conn.execute(
                "UPDATE model_channels SET active = 0, updated_by = ?, updated_at = ? WHERE id = ?",
                (actor_id, _iso(_utc_now()), channel_id),
            )
            self._audit(
                conn, actor_id, "model.channel.disable", "model_channel", channel_id,
                f"name={row['name']} model={row['model']}",
            )
            row = self._fetch_channel(conn, channel_id)
        return self._channel_view(row)

    def test_channel(self, channel_id: str) -> ModelChannelTestResult:
        with self._db.read() as conn:
            channel = self._fetch_channel(conn, channel_id)
        started = time.monotonic()
        try:
            outcome = self._call_upstream(
                channel,
                [{"role": "user", "content": "只回复一个字：好"}],
                temperature=0.0,
                # 64（而非 8）给部分模型关闭思考后残留的一两个思考 token 留余量；
                # Kimi K3 系列默认带思考，多留一些预算避免探测时只输出思考而内容为空。
                max_tokens=256 if is_kimi_k3_model(channel["model"]) else 64,
                max_attempts=1,
            )
            return ModelChannelTestResult(
                ok=True,
                latency_ms=outcome["latency_ms"],
                model=channel["model"],
            )
        except LLMUnavailableError as exc:
            return ModelChannelTestResult(
                ok=False,
                latency_ms=_elapsed_ms(started),
                model=channel["model"],
                code=exc.code,
                message=str(exc),
            )

    # --- user-facing service & requests ---------------------------------

    def list_mine(self, user_id: str, now: datetime | None = None) -> ModelMineView:
        current = now or _utc_now()
        month_start = _month_start(current)
        month_iso = _iso(month_start)
        with self._db.read() as conn:
            rows = conn.execute(
                """SELECT c.*,
                          g.user_id AS grant_user_id,
                          g.status AS grant_status,
                          g.monthly_quota AS grant_quota,
                          g.balance AS grant_balance,
                          g.approved_by AS grant_approved_by,
                          g.note AS grant_note,
                          g.updated_at AS grant_updated_at
                   FROM model_channels c
                   LEFT JOIN model_grants g
                     ON g.channel_id = c.id AND g.user_id = ?
                   WHERE c.active = 1 OR g.user_id IS NOT NULL
                   ORDER BY
                     CASE COALESCE(g.status, '') WHEN 'active' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END,
                     c.name ASC, c.id ASC""",
                (user_id,),
            ).fetchall()
            usage_rows = conn.execute(
                """SELECT channel_id, COUNT(*) AS calls,
                          COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                          COALESCE(SUM(completion_tokens), 0) AS completion_tokens,
                          COALESCE(SUM(total_tokens), 0) AS total_tokens,
                          COALESCE(SUM(cost), 0) AS cost
                   FROM model_usage
                   WHERE user_id = ? AND created_at >= ?
                   GROUP BY channel_id""",
                (user_id, month_iso),
            ).fetchall()
        usage = {row["channel_id"]: row for row in usage_rows}
        channels: list[UserModelChannelView] = []
        total_calls = total_tokens = 0
        total_cost = 0.0
        active_count = pending_count = 0
        for row in rows:
            u = usage.get(row["id"])
            cost = round(float(u["cost"] or 0.0), 6) if u else 0.0
            status = row["grant_status"]
            quota = float(row["grant_quota"]) if row["grant_quota"] is not None else None
            remaining = (
                round(max(0.0, quota - cost), 6)
                if status == "active" and quota is not None
                else None
            )
            if status == "active" and row["active"]:
                active_count += 1
            elif status == "pending":
                pending_count += 1
            usage_calls = int(u["calls"] or 0) if u else 0
            usage_tokens = int(u["total_tokens"] or 0) if u else 0
            total_calls += usage_calls
            total_tokens += usage_tokens
            total_cost = round(total_cost + cost, 6)
            channels.append(UserModelChannelView(
                channel_id=row["id"],
                channel_name=row["name"],
                provider=row["provider"],
                model=row["model"],
                description=row["description"] or "",
                channel_active=bool(row["active"]),
                status=status,
                monthly_quota=quota,
                balance=float(row["grant_balance"]) if row["grant_balance"] is not None else None,
                month_calls=usage_calls,
                month_prompt_tokens=int(u["prompt_tokens"] or 0) if u else 0,
                month_completion_tokens=int(u["completion_tokens"] or 0) if u else 0,
                month_tokens=usage_tokens,
                month_cost=cost,
                remaining_quota=remaining,
                updated_at=_parse(row["grant_updated_at"]),
            ))
        return ModelMineView(
            channels=channels,
            total_month_calls=total_calls,
            total_month_tokens=total_tokens,
            total_month_cost=total_cost,
            active_count=active_count,
            pending_count=pending_count,
            quota_timezone=QUOTA_TIMEZONE_NAME,
            quota_month_start=month_start,
            quota_reset_at=next_month_start_utc(current),
        )

    def request_model(self, user_id: str, channel_id: str) -> ModelMineView:
        now = _utc_now()
        with self._db.write() as conn:
            channel = self._fetch_channel(conn, channel_id)
            if not channel["active"]:
                raise BusinessRuleError("该 AI 模型通道已停用，无法申请")
            existing = conn.execute(
                "SELECT * FROM model_grants WHERE user_id = ? AND channel_id = ?",
                (user_id, channel_id),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """INSERT INTO model_grants
                       (user_id, channel_id, status, monthly_quota, balance, approved_by, note, updated_at)
                       VALUES (?, ?, 'pending', NULL, NULL, NULL, '', ?)""",
                    (user_id, channel_id, _iso(now)),
                )
                self._audit(
                    conn, user_id, "model.request.create", "model_channel", channel_id,
                    f"channel={channel['name']}",
                )
            elif existing["status"] in ("rejected", "disabled"):
                conn.execute(
                    """UPDATE model_grants
                       SET status = 'pending', approved_by = NULL, note = '', updated_at = ?
                       WHERE user_id = ? AND channel_id = ?""",
                    (_iso(now), user_id, channel_id),
                )
                self._audit(
                    conn, user_id, "model.request.reopen", "model_channel", channel_id,
                    f"channel={channel['name']} previous={existing['status']}",
                )
        return self.list_mine(user_id, now=now)

    # --- admin grant management -----------------------------------------

    def list_grants(
        self, status: str | None = None, user_id: str | None = None
    ) -> list[AdminModelGrantView]:
        if status and status not in GRANT_STATUSES:
            raise BusinessRuleError("不支持的授权状态筛选")
        now = _utc_now()
        month_iso = _iso(_month_start(now))
        clauses = ["1 = 1"]
        params: list = []
        if status:
            clauses.append("g.status = ?")
            params.append(status)
        if user_id:
            clauses.append("g.user_id = ?")
            params.append(user_id)
        where = " AND ".join(clauses)
        with self._db.read() as conn:
            rows = conn.execute(
                f"""SELECT g.*, u.username AS username, u.display_name AS display_name,
                           c.name AS channel_name, c.model AS channel_model,
                           COALESCE(a.username, '') AS approved_by_username,
                           COALESCE(m.calls, 0) AS month_calls,
                           COALESCE(m.tokens, 0) AS month_tokens,
                           COALESCE(m.cost, 0.0) AS month_cost
                    FROM model_grants g
                    JOIN users u ON u.id = g.user_id
                    JOIN model_channels c ON c.id = g.channel_id
                    LEFT JOIN users a ON a.id = g.approved_by
                    LEFT JOIN (
                      SELECT user_id, channel_id, COUNT(*) AS calls,
                             COALESCE(SUM(total_tokens), 0) AS tokens,
                             COALESCE(SUM(cost), 0.0) AS cost
                      FROM model_usage WHERE created_at >= ?
                      GROUP BY user_id, channel_id
                    ) m ON m.user_id = g.user_id AND m.channel_id = g.channel_id
                    WHERE {where}
                    ORDER BY CASE g.status WHEN 'pending' THEN 0 ELSE 1 END,
                             g.updated_at DESC""",
                [month_iso, *params],
            ).fetchall()
        return [
            AdminModelGrantView(
                user_id=row["user_id"],
                username=row["username"],
                display_name=row["display_name"],
                channel_id=row["channel_id"],
                channel_name=row["channel_name"],
                channel_model=row["channel_model"] or "",
                status=row["status"],
                monthly_quota=float(row["monthly_quota"]) if row["monthly_quota"] is not None else None,
                balance=float(row["balance"]) if row["balance"] is not None else None,
                approved_by=row["approved_by"],
                approved_by_username=row["approved_by_username"],
                note=row["note"] or "",
                updated_at=_parse(row["updated_at"]),
                month_calls=int(row["month_calls"] or 0),
                month_tokens=int(row["month_tokens"] or 0),
                month_cost=round(float(row["month_cost"] or 0.0), 6),
            )
            for row in rows
        ]

    def approve_grant(
        self,
        user_id: str,
        channel_id: str,
        payload: ModelGrantApproveRequest,
        actor_id: str,
    ) -> AdminModelGrantView:
        with self._db.write() as conn:
            self._require_user(conn, user_id)
            channel = self._fetch_channel(conn, channel_id)
            existing = conn.execute(
                "SELECT * FROM model_grants WHERE user_id = ? AND channel_id = ?",
                (user_id, channel_id),
            ).fetchone()
            now = _iso(_utc_now())
            if existing is None:
                conn.execute(
                    """INSERT INTO model_grants
                       (user_id, channel_id, status, monthly_quota, balance, approved_by, note, updated_at)
                       VALUES (?, ?, 'active', ?, ?, ?, '', ?)""",
                    (user_id, channel_id, payload.monthly_quota, payload.balance, actor_id, now),
                )
            else:
                conn.execute(
                    """UPDATE model_grants
                       SET status = 'active', monthly_quota = ?, balance = ?,
                           approved_by = ?, note = '', updated_at = ?
                       WHERE user_id = ? AND channel_id = ?""",
                    (payload.monthly_quota, payload.balance, actor_id, now, user_id, channel_id),
                )
            self._audit(
                conn, actor_id, "model.grant.approve", "model_grant", f"{user_id}:{channel_id}",
                f"userId={user_id} channel={channel['name']} monthlyQuota={payload.monthly_quota}",
            )
        return self._grant_view(user_id, channel_id)

    def reject_grant(
        self, user_id: str, channel_id: str, actor_id: str, reason: str = ""
    ) -> AdminModelGrantView:
        with self._db.write() as conn:
            existing = conn.execute(
                "SELECT * FROM model_grants WHERE user_id = ? AND channel_id = ?",
                (user_id, channel_id),
            ).fetchone()
            if existing is None:
                raise NotFoundError("未找到该模型申请")
            conn.execute(
                """UPDATE model_grants
                   SET status = 'rejected', approved_by = ?, note = ?, updated_at = ?
                   WHERE user_id = ? AND channel_id = ?""",
                (actor_id, (reason or "").strip()[:200], _iso(_utc_now()), user_id, channel_id),
            )
            self._audit(
                conn, actor_id, "model.grant.reject", "model_grant", f"{user_id}:{channel_id}",
                f"userId={user_id} reason={(reason or '').strip()[:200]}",
            )
        return self._grant_view(user_id, channel_id)

    def update_grant(
        self,
        user_id: str,
        channel_id: str,
        payload: ModelGrantUpdateRequest,
        actor_id: str,
    ) -> AdminModelGrantView:
        with self._db.write() as conn:
            self._require_user(conn, user_id)
            channel = self._fetch_channel(conn, channel_id)
            existing = conn.execute(
                "SELECT * FROM model_grants WHERE user_id = ? AND channel_id = ?",
                (user_id, channel_id),
            ).fetchone()
            now = _iso(_utc_now())
            if existing is None:
                status = payload.status or "active"
                quota = payload.monthly_quota
                balance = payload.balance
                note = (payload.note or "").strip()[:200]
                conn.execute(
                    """INSERT INTO model_grants
                       (user_id, channel_id, status, monthly_quota, balance, approved_by, note, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (user_id, channel_id, status, quota, balance, actor_id, note, now),
                )
            else:
                status = payload.status if payload.status is not None else existing["status"]
                quota = (
                    payload.monthly_quota
                    if "monthly_quota" in payload.model_fields_set
                    else existing["monthly_quota"]
                )
                balance = (
                    payload.balance
                    if "balance" in payload.model_fields_set
                    else existing["balance"]
                )
                note = (
                    (payload.note or "").strip()[:200]
                    if payload.note is not None
                    else (existing["note"] or "")
                )
                conn.execute(
                    """UPDATE model_grants
                       SET status = ?, monthly_quota = ?, balance = ?, approved_by = ?,
                           note = ?, updated_at = ?
                       WHERE user_id = ? AND channel_id = ?""",
                    (status, quota, balance, actor_id, note, now, user_id, channel_id),
                )
            self._audit(
                conn, actor_id, "model.grant.update", "model_grant", f"{user_id}:{channel_id}",
                f"userId={user_id} channel={channel['name']} status={status} monthlyQuota={quota}",
            )
        return self._grant_view(user_id, channel_id)

    # --- metered AI gateway ---------------------------------------------

    def generate(
        self,
        user_id: str,
        payload: AiGenerateRequest,
        idempotency_key: str = "",
        *,
        sink: DeltaSink | None = None,
    ) -> AiGenerateResult:
        """Run one metered generation.

        ``sink`` turns the call into a streaming one: every text delta is
        forwarded as it arrives while quota, idempotency and usage accounting
        behave exactly like the blocking path.  A replayed idempotent key
        re-emits the cached answer as a single delta instead of paying twice.
        """

        key = (idempotency_key or "").strip()[:128]
        request_hash = hashlib.sha256(
            json.dumps(
                payload.model_dump(by_alias=True), sort_keys=True, ensure_ascii=False
            ).encode("utf-8")
        ).hexdigest()
        if key:
            cached = self._cached_idempotent(user_id, key, request_hash)
            if cached is not None:
                self._replay(cached, sink)
                return cached
        lock = self._user_lock(user_id)
        with lock:
            if key:
                cached = self._cached_idempotent(user_id, key, request_hash)
                if cached is not None:
                    self._replay(cached, sink)
                    return cached
            return self._generate_locked(user_id, payload, key, request_hash, sink=sink)

    @staticmethod
    def _replay(cached: AiGenerateResult, sink: DeltaSink | None) -> None:
        if sink is not None and cached.text:
            sink(cached.text)

    def _generate_locked(
        self,
        user_id: str,
        payload: AiGenerateRequest,
        key: str,
        request_hash: str,
        *,
        sink: DeltaSink | None = None,
    ) -> AiGenerateResult:
        """Resolve quotas and execute one upstream generation under the user lock."""

        with self._db.read() as conn:
            channel, grant = self._resolve_grant(conn, user_id, payload.channel_id)
            spent = self._month_cost(conn, user_id, channel["id"])
            total_spent = self._month_cost(conn, user_id, None)
            user_quota = self._user_month_quota(conn, user_id)
        quota = float(grant["monthly_quota"]) if grant["monthly_quota"] is not None else None
        if quota is not None and spent >= quota - 1e-9:
            raise WorkbenchError(
                "MODEL_QUOTA_EXCEEDED", "本月 AI 额度不足，请联系管理员调整额度", 429,
            )
        if user_quota is not None and total_spent >= user_quota - 1e-9:
            raise WorkbenchError(
                "MODEL_QUOTA_EXCEEDED", "本月 AI 总额度不足，请联系管理员调整额度", 429,
            )
        balance = float(grant["balance"]) if grant["balance"] is not None else None
        if balance is not None and balance <= 1e-9:
            raise WorkbenchError(
                "MODEL_BALANCE_EXCEEDED", "该模型通道的预付余额已用尽，请联系管理员充值", 429,
            )
        messages = [{"role": m.role, "content": m.content} for m in payload.messages]
        started = time.monotonic()
        operation = payload.operation.strip()[:50]
        chunks: list[str] = []
        prompt_chars = sum(len(str(m.get("content", ""))) for m in messages)

        def emit(text: str) -> None:
            chunks.append(text)
            if sink is not None:
                sink(text)

        try:
            if sink is None:
                outcome = self._call_upstream(
                    channel,
                    messages,
                    temperature=payload.temperature,
                    max_tokens=payload.max_tokens,
                    max_attempts=self._max_attempts,
                )
            else:
                outcome = self._call_upstream_stream(
                    channel,
                    messages,
                    temperature=payload.temperature,
                    max_tokens=payload.max_tokens,
                    max_attempts=self._max_attempts,
                    sink=emit,
                )
        except (StreamCancelled, LLMUnavailableError) as exc:
            if chunks:
                # The provider already generated (and bills) these tokens: a
                # cancelled or interrupted stream is charged from the text
                # delivered so far and booked as consumed usage.
                self._record_partial_usage(
                    user_id=user_id,
                    channel=channel,
                    chunks=chunks,
                    prompt_chars=prompt_chars,
                    error_code=(
                        "E_STREAM_CANCELLED"
                        if isinstance(exc, StreamCancelled)
                        else exc.code
                    ),
                    operation=operation,
                    started=started,
                    deduct_balance=balance is not None,
                )
            elif isinstance(exc, LLMUnavailableError):
                self._record_usage(
                    user_id=user_id,
                    channel=channel,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost=0.0,
                    ok=False,
                    error_code=exc.code,
                    operation=operation,
                    latency_ms=_elapsed_ms(started),
                    usage_reported=False,
                )
            raise
        prompt_tokens = outcome["prompt_tokens"]
        completion_tokens = outcome["completion_tokens"]
        cost = self._compute_cost(channel, prompt_tokens, completion_tokens)
        self._record_usage(
            user_id=user_id,
            channel=channel,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost=cost,
            ok=True,
            error_code="",
            operation=operation,
            latency_ms=outcome["latency_ms"],
            usage_reported=outcome["usage_reported"],
            deduct_balance=balance is not None,
        )
        remaining = None if quota is None else round(max(0.0, quota - spent - cost), 6)
        result = AiGenerateResult(
            text=outcome["text"],
            model=channel["model"],
            channel_id=channel["id"],
            channel_name=channel["name"],
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            latency_ms=outcome["latency_ms"],
            attempts=outcome["attempts"],
            estimated_cost_cny=cost,
            usage_reported=outcome["usage_reported"],
            truncated=outcome["finish_reason"] == "length",
            finish_reason=outcome["finish_reason"],
            monthly_quota=quota,
            remaining_quota=remaining,
        )
        if key:
            self._save_idempotent(user_id, key, request_hash, result)
        return result

    def _record_partial_usage(
        self,
        *,
        user_id: str,
        channel,
        chunks: list[str],
        prompt_chars: int,
        error_code: str,
        operation: str,
        started: float,
        deduct_balance: bool,
    ) -> None:
        text = "".join(chunks)
        prompt_tokens = estimate_tokens("x" * prompt_chars)
        completion_tokens = estimate_tokens(text)
        cost = self._compute_cost(channel, prompt_tokens, completion_tokens)
        self._record_usage(
            user_id=user_id,
            channel=channel,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost=cost,
            ok=True,
            error_code=error_code,
            operation=operation,
            latency_ms=_elapsed_ms(started),
            usage_reported=False,
            deduct_balance=deduct_balance,
        )

    def _cached_idempotent(
        self, user_id: str, key: str, request_hash: str
    ) -> AiGenerateResult | None:
        with self._db.read() as conn:
            row = conn.execute(
                """SELECT request_hash, result_json, created_at FROM ai_generate_idempotency
                   WHERE user_id = ? AND idempotency_key = ?""",
                (user_id, key),
            ).fetchone()
        if row is None:
            return None
        created_at = _parse(row["created_at"])
        cutoff = _utc_now() - timedelta(seconds=IDEMPOTENCY_TTL_SECONDS)
        if created_at is None or created_at < cutoff:
            return None
        if row["request_hash"] != request_hash:
            raise WorkbenchError("IDEMPOTENCY_KEY_CONFLICT", "幂等键已用于不同的请求", 409)
        return AiGenerateResult.model_validate_json(row["result_json"])

    def _save_idempotent(
        self, user_id: str, key: str, request_hash: str, result: AiGenerateResult
    ) -> None:
        cutoff = _iso(_utc_now() - timedelta(seconds=IDEMPOTENCY_TTL_SECONDS))
        with self._db.write() as conn:
            conn.execute(
                "DELETE FROM ai_generate_idempotency WHERE created_at < ?", (cutoff,)
            )
            conn.execute(
                """INSERT OR REPLACE INTO ai_generate_idempotency
                   (user_id, idempotency_key, request_hash, result_json, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    user_id,
                    key,
                    request_hash,
                    result.model_dump_json(by_alias=True),
                    _iso(_utc_now()),
                ),
            )

    def _user_lock(self, user_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._locks.get(user_id)
            if lock is None:
                lock = threading.Lock()
                self._locks[user_id] = lock
            return lock

    def _resolve_grant(self, conn, user_id: str, channel_id: str | None):
        if channel_id:
            row = conn.execute(
                """SELECT g.status AS grant_status, g.monthly_quota AS monthly_quota,
                          g.balance AS balance, g.updated_at AS grant_updated_at,
                          c.*
                   FROM model_grants g
                   JOIN model_channels c ON c.id = g.channel_id
                   WHERE g.user_id = ? AND g.channel_id = ?""",
                (user_id, channel_id),
            ).fetchone()
            if row is None:
                raise WorkbenchError(
                    "MODEL_NOT_GRANTED",
                    "尚未开通该 AI 模型，请在账号菜单的「AI 服务」中申请开通",
                    403,
                )
        else:
            # Stable default: earliest active grant wins, so editing an
            # unrelated channel does not silently switch everyone's billing.
            row = conn.execute(
                """SELECT g.status AS grant_status, g.monthly_quota AS monthly_quota,
                          g.balance AS balance, g.updated_at AS grant_updated_at,
                          c.*
                   FROM model_grants g
                   JOIN model_channels c ON c.id = g.channel_id
                   WHERE g.user_id = ? AND g.status = 'active' AND c.active = 1
                   ORDER BY g.rowid ASC
                   LIMIT 1""",
                (user_id,),
            ).fetchone()
            if row is None:
                disabled = conn.execute(
                    """SELECT 1 FROM model_grants g
                       JOIN model_channels c ON c.id = g.channel_id
                       WHERE g.user_id = ? AND g.status = 'active' AND c.active = 0
                       LIMIT 1""",
                    (user_id,),
                ).fetchone()
                if disabled is not None:
                    raise WorkbenchError(
                        "MODEL_CHANNEL_DISABLED",
                        "该 AI 模型通道已停用，请联系管理员",
                        403,
                    )
                pending = conn.execute(
                    "SELECT COUNT(*) AS c FROM model_grants WHERE user_id = ? AND status = 'pending'",
                    (user_id,),
                ).fetchone()["c"]
                message = (
                    "AI 模型开通申请正在等待管理员审批"
                    if pending
                    else "尚未开通 AI 模型，请在账号菜单的「AI 服务」中申请开通"
                )
                raise WorkbenchError("MODEL_NOT_GRANTED", message, 403)
        status = row["grant_status"]
        if status == "pending":
            raise WorkbenchError("MODEL_NOT_GRANTED", "AI 模型开通申请正在等待管理员审批", 403)
        if status == "rejected":
            raise WorkbenchError("MODEL_NOT_GRANTED", "AI 模型开通申请未通过，请重新申请或联系管理员", 403)
        if status == "disabled":
            raise WorkbenchError("MODEL_NOT_GRANTED", "该 AI 模型授权已停用，请联系管理员", 403)
        if not row["active"]:
            raise WorkbenchError("MODEL_CHANNEL_DISABLED", "该 AI 模型通道已停用，请联系管理员", 403)
        return row, row

    def _month_cost(
        self, conn, user_id: str, channel_id: str | None, now: datetime | None = None
    ) -> float:
        month_iso = _iso(_month_start(now or _utc_now()))
        sql = """SELECT COALESCE(SUM(cost), 0.0) AS cost FROM model_usage
                 WHERE user_id = ? AND created_at >= ?"""
        params: list = [user_id, month_iso]
        if channel_id is not None:
            sql += " AND channel_id = ?"
            params.append(channel_id)
        row = conn.execute(sql, params).fetchone()
        return round(float(row["cost"] or 0.0), 6)

    def set_user_monthly_quota(
        self, quota: float | None, actor_id: str = ""
    ) -> float | None:
        """Configure an explicit per-user monthly cap (None removes the override)."""

        with self._db.write() as conn:
            if quota is None:
                conn.execute(
                    "DELETE FROM app_settings WHERE key = 'user_monthly_quota'"
                )
            else:
                cleaned = round(max(0.0, float(quota)), 6)
                conn.execute(
                    """INSERT INTO app_settings (key, value, updated_by, updated_at)
                       VALUES ('user_monthly_quota', ?, ?, ?)
                       ON CONFLICT(key) DO UPDATE SET
                           value = excluded.value,
                           updated_by = excluded.updated_by,
                           updated_at = excluded.updated_at""",
                    (str(cleaned), actor_id, _iso(_utc_now())),
                )
                return cleaned
        return None

    def _user_month_quota(self, conn, user_id: str) -> float | None:
        """Explicit user cap if configured, else the sum of active channel quotas.

        Any unlimited active channel makes the fallback cap unlimited.
        """

        setting = conn.execute(
            "SELECT value FROM app_settings WHERE key = 'user_monthly_quota'"
        ).fetchone()
        if setting is not None:
            try:
                return round(max(0.0, float(setting["value"])), 6)
            except (TypeError, ValueError):
                pass
        rows = conn.execute(
            """SELECT g.monthly_quota FROM model_grants g
               JOIN model_channels c ON c.id = g.channel_id
               WHERE g.user_id = ? AND g.status = 'active' AND c.active = 1""",
            (user_id,),
        ).fetchall()
        if not rows:
            return None
        quotas = [
            float(row["monthly_quota"])
            for row in rows
            if row["monthly_quota"] is not None
        ]
        if len(quotas) < len(rows):
            return None
        return round(sum(quotas), 6)

    def _call_upstream(
        self,
        channel,
        messages: list[dict],
        *,
        temperature: float,
        max_tokens: int,
        max_attempts: int,
    ) -> dict:
        url = f"{validate_upstream_url(str(channel['base_url']))}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {channel['api_key']}",
        }
        body_payload = {
            "model": channel["model"],
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": False,
        }
        # Kimi K3 系列只接受固定温度（如 0.6 / 1.0），传入其它值会直接报
        # InvalidParameter；省略 temperature 让上游使用其默认值即可兼容。
        if not is_kimi_k3_model(channel["model"]):
            body_payload["temperature"] = temperature
        if channel["disable_thinking"]:
            # Ark-compatible switch: keeps reasoning tokens from eating the
            # max_tokens budget (which otherwise yields empty content).
            body_payload["thinking"] = {"type": "disabled"}
        body = json.dumps(body_payload, ensure_ascii=False).encode("utf-8")
        started = time.monotonic()
        last_code = "E_LLM_UNAVAILABLE"
        for attempt in range(1, max_attempts + 1):
            try:
                status, raw = self._transport(url, headers, body, self._timeout)
            except (urllib.error.URLError, TimeoutError, OSError):
                last_code = "E_LLM_TIMEOUT" if attempt == max_attempts else last_code
                if attempt < max_attempts:
                    self._sleep(self._backoff * attempt)
                continue
            if status == 200:
                return self._parse_upstream_success(raw, channel, messages, started, attempt)
            if status in (401, 403):
                raise LLMUnavailableError("E_LLM_AUTH", "模型密钥无效或无权限，请联系管理员检查通道配置")
            if status == 429:
                last_code = "E_LLM_QUOTA_EXCEEDED"
                if attempt < max_attempts:
                    self._sleep(self._backoff * attempt)
                continue
            if 500 <= status < 600:
                last_code = "E_LLM_UNAVAILABLE"
                if attempt < max_attempts:
                    self._sleep(self._backoff * attempt)
                continue
            raise LLMUnavailableError("E_LLM_BAD_REQUEST", "模型请求被拒绝，请稍后重试")
        if last_code == "E_LLM_QUOTA_EXCEEDED":
            raise LLMUnavailableError(last_code, "模型服务被限流，请稍后重试")
        if last_code == "E_LLM_TIMEOUT":
            raise LLMUnavailableError(last_code, "模型响应超时，已重试仍不可用")
        raise LLMUnavailableError(last_code, "模型服务暂不可用，已重试仍失败")

    def _stream_body(
        self,
        channel,
        messages: list[dict],
        *,
        temperature: float,
        max_tokens: int,
        include_usage: bool,
    ) -> bytes:
        body_payload: dict[str, object] = {
            "model": channel["model"],
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": True,
        }
        if include_usage:
            body_payload["stream_options"] = {"include_usage": True}
        if not is_kimi_k3_model(channel["model"]):
            body_payload["temperature"] = temperature
        if channel["disable_thinking"]:
            body_payload["thinking"] = {"type": "disabled"}
        return json.dumps(body_payload, ensure_ascii=False).encode("utf-8")

    def _call_upstream_stream(
        self,
        channel,
        messages: list[dict],
        *,
        temperature: float,
        max_tokens: int,
        max_attempts: int,
        sink: DeltaSink,
    ) -> dict:
        """Stream one upstream completion, forwarding deltas to ``sink``.

        Retry rules mirror the blocking call: auth and bad requests fail fast,
        quota/5xx retry while nothing has been delivered yet; once a delta has
        reached the caller an interruption fails immediately so the reader
        never sees duplicated prose.
        """

        url = f"{validate_upstream_url(str(channel['base_url']))}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Authorization": f"Bearer {channel['api_key']}",
        }
        started = time.monotonic()
        last_code = "E_LLM_UNAVAILABLE"
        include_usage = True
        attempt = 0
        while attempt < max_attempts:
            attempt += 1
            body = self._stream_body(
                channel,
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                include_usage=include_usage,
            )
            chunks: list[str] = []
            state: dict = {"usage": None, "finish_reason": ""}

            def on_data(data: str, chunks=chunks, state=state) -> None:
                piece = stream_chunk_piece(data, state)
                if piece:
                    chunks.append(piece)
                    sink(piece)

            try:
                status = self._stream_transport(url, headers, body, self._timeout, on_data)
            except StreamCancelled:
                raise
            except LLMUnavailableError:
                raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if chunks:
                    raise LLMUnavailableError(
                        "E_LLM_STREAM_INTERRUPTED", "模型连接中断，生成未完成，请重试"
                    ) from None
                last_code = "E_LLM_TIMEOUT" if attempt == max_attempts else last_code
                if attempt < max_attempts:
                    self._sleep(self._backoff * attempt)
                continue

            if status == 400 and include_usage:
                # Older OpenAI-compatible gateways reject stream_options.
                include_usage = False
                attempt -= 1
                continue
            if status == 200:
                text = "".join(chunks)
                if not text.strip():
                    raise LLMUnavailableError("E_LLM_EMPTY", "模型返回空内容")
                prompt_tokens, completion_tokens, usage_reported = parse_token_usage(
                    state.get("usage")
                )
                if not usage_reported:
                    prompt_chars = sum(len(str(m.get("content", ""))) for m in messages)
                    prompt_tokens = estimate_tokens("x" * prompt_chars)
                    completion_tokens = estimate_tokens(text)
                finish_reason = state.get("finish_reason") or ""
                return {
                    "text": text,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "usage_reported": usage_reported,
                    "finish_reason": finish_reason if isinstance(finish_reason, str) else "",
                    "latency_ms": _elapsed_ms(started),
                    "attempts": attempt,
                }
            if chunks:
                raise LLMUnavailableError(
                    "E_LLM_STREAM_INTERRUPTED", "模型连接中断，生成未完成，请重试"
                )
            if status in (401, 403):
                raise LLMUnavailableError("E_LLM_AUTH", "模型密钥无效或无权限，请联系管理员检查通道配置")
            if status == 429:
                last_code = "E_LLM_QUOTA_EXCEEDED"
                if attempt < max_attempts:
                    self._sleep(self._backoff * attempt)
                continue
            if 500 <= status < 600:
                last_code = "E_LLM_UNAVAILABLE"
                if attempt < max_attempts:
                    self._sleep(self._backoff * attempt)
                continue
            raise LLMUnavailableError("E_LLM_BAD_REQUEST", "模型请求被拒绝，请稍后重试")
        if last_code == "E_LLM_QUOTA_EXCEEDED":
            raise LLMUnavailableError(last_code, "模型服务被限流，请稍后重试")
        if last_code == "E_LLM_TIMEOUT":
            raise LLMUnavailableError(last_code, "模型响应超时，已重试仍不可用")
        raise LLMUnavailableError(last_code, "模型服务暂不可用，已重试仍失败")

    def _parse_upstream_success(
        self, raw: str, channel, messages: list[dict], started: float, attempt: int
    ) -> dict:
        try:
            payload = json.loads(raw)
            choice = payload["choices"][0]
            text = choice["message"]["content"]
            finish_reason = choice.get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMUnavailableError("E_LLM_BAD_RESPONSE", "模型返回内容无法解析") from exc
        if not isinstance(text, str) or not text.strip():
            raise LLMUnavailableError("E_LLM_EMPTY", "模型返回空内容")
        usage = payload.get("usage") if isinstance(payload, dict) else None
        prompt_tokens, completion_tokens, usage_reported = parse_token_usage(usage)
        if not usage_reported:
            prompt_chars = sum(len(str(m.get("content", ""))) for m in messages)
            prompt_tokens = estimate_tokens("x" * prompt_chars)
            completion_tokens = estimate_tokens(text)
        return {
            "text": text,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "usage_reported": usage_reported,
            "finish_reason": finish_reason if isinstance(finish_reason, str) else "",
            "latency_ms": _elapsed_ms(started),
            "attempts": attempt,
        }

    def _compute_cost(self, channel, prompt_tokens: int, completion_tokens: int) -> float:
        price_in = (
            float(channel["price_in"])
            if channel["price_in"] is not None
            else DEFAULT_INPUT_CNY_PER_M
        )
        price_out = (
            float(channel["price_out"])
            if channel["price_out"] is not None
            else DEFAULT_OUTPUT_CNY_PER_M
        )
        return round(
            prompt_tokens / 1_000_000 * price_in + completion_tokens / 1_000_000 * price_out,
            6,
        )

    def _record_usage(
        self,
        *,
        user_id: str,
        channel,
        prompt_tokens: int,
        completion_tokens: int,
        cost: float,
        ok: bool,
        error_code: str,
        operation: str,
        latency_ms: int,
        usage_reported: bool,
        deduct_balance: bool = False,
    ) -> None:
        total_tokens = prompt_tokens + completion_tokens
        with self._db.write() as conn:
            if deduct_balance and cost > 0:
                conn.execute(
                    """UPDATE model_grants
                       SET balance = MAX(0.0, COALESCE(balance, 0.0) - ?)
                       WHERE user_id = ? AND channel_id = ? AND balance IS NOT NULL""",
                    (cost, user_id, channel["id"]),
                )
            conn.execute(
                """INSERT INTO model_usage
                   (user_id, channel_id, model, prompt_tokens, completion_tokens, total_tokens,
                    cost, ok, error_code, operation, latency_ms, usage_reported, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    user_id, channel["id"], channel["model"], prompt_tokens, completion_tokens,
                    total_tokens, cost, 1 if ok else 0, error_code, operation, latency_ms,
                    1 if usage_reported else 0, _iso(_utc_now()),
                ),
            )

    # --- admin usage report ---------------------------------------------

    def _query_usage_rows(
        self, where: str, params: list, safe_limit: int
    ) -> tuple[list, list, list]:
        """Read detail rows and both aggregate dimensions in one transaction."""

        with self._db.read() as conn:
            records = conn.execute(
                f"""SELECT u.*, COALESCE(usr.username, '') AS username,
                           COALESCE(usr.display_name, '') AS display_name,
                           COALESCE(c.name, '') AS channel_name
                    FROM model_usage u
                    LEFT JOIN users usr ON usr.id = u.user_id
                    LEFT JOIN model_channels c ON c.id = u.channel_id
                    WHERE {where}
                    ORDER BY u.id DESC
                    LIMIT ?""",
                [*params, safe_limit],
            ).fetchall()
            user_rows = conn.execute(
                f"""SELECT u.user_id AS key,
                           COALESCE(usr.username, u.user_id) AS username,
                           COALESCE(usr.display_name, '') AS display_name,
                           COUNT(*) AS calls,
                           SUM(CASE WHEN u.ok = 0 THEN 1 ELSE 0 END) AS failed_calls,
                           COALESCE(SUM(u.prompt_tokens), 0) AS prompt_tokens,
                           COALESCE(SUM(u.completion_tokens), 0) AS completion_tokens,
                           COALESCE(SUM(u.total_tokens), 0) AS total_tokens,
                           COALESCE(SUM(u.cost), 0.0) AS cost
                    FROM model_usage u
                    LEFT JOIN users usr ON usr.id = u.user_id
                    WHERE {where}
                    GROUP BY u.user_id
                    ORDER BY cost DESC, calls DESC""",
                params,
            ).fetchall()
            channel_rows = conn.execute(
                f"""SELECT u.channel_id AS key,
                           COALESCE(c.name, u.channel_id) AS label,
                           COUNT(*) AS calls,
                           SUM(CASE WHEN u.ok = 0 THEN 1 ELSE 0 END) AS failed_calls,
                           COALESCE(SUM(u.prompt_tokens), 0) AS prompt_tokens,
                           COALESCE(SUM(u.completion_tokens), 0) AS completion_tokens,
                           COALESCE(SUM(u.total_tokens), 0) AS total_tokens,
                           COALESCE(SUM(u.cost), 0.0) AS cost
                    FROM model_usage u
                    LEFT JOIN model_channels c ON c.id = u.channel_id
                    WHERE {where}
                    GROUP BY u.channel_id
                    ORDER BY cost DESC, calls DESC""",
                params,
            ).fetchall()
        return records, user_rows, channel_rows

    @staticmethod
    def _usage_summary(by_user: list[AdminUsageBucket]) -> AdminUsageSummary:
        """Summarize totals from the authoritative per-user aggregation."""

        calls = sum(bucket.calls for bucket in by_user)
        failed = sum(bucket.failed_calls for bucket in by_user)
        return AdminUsageSummary(
            calls=calls,
            failed_calls=failed,
            success_rate=round((calls - failed) / calls, 4) if calls else 1.0,
            prompt_tokens=sum(bucket.prompt_tokens for bucket in by_user),
            completion_tokens=sum(bucket.completion_tokens for bucket in by_user),
            total_tokens=sum(bucket.total_tokens for bucket in by_user),
            cost=round(sum(bucket.cost for bucket in by_user), 6),
        )

    def usage_report(
        self,
        *,
        user_id: str | None = None,
        channel_id: str | None = None,
        start: str | None = None,
        end: str | None = None,
        limit: int = 200,
    ) -> AdminUsageReport:
        start_iso = _parse_filter_time(start)
        end_iso = _parse_filter_time(end, end=True)
        if start_iso and end_iso and start_iso >= end_iso:
            raise BusinessRuleError("开始时间必须早于结束时间")
        clauses = ["1 = 1"]
        params: list = []
        if user_id:
            clauses.append("u.user_id = ?")
            params.append(user_id)
        if channel_id:
            clauses.append("u.channel_id = ?")
            params.append(channel_id)
        if start_iso:
            clauses.append("u.created_at >= ?")
            params.append(start_iso)
        if end_iso:
            clauses.append("u.created_at < ?")
            params.append(end_iso)
        where = " AND ".join(clauses)
        safe_limit = max(1, min(int(limit), 5000))
        records, user_rows, channel_rows = self._query_usage_rows(where, params, safe_limit)
        view_records = [
            AdminUsageRecordView(
                id=int(row["id"]),
                user_id=row["user_id"],
                username=row["username"],
                display_name=row["display_name"],
                channel_id=row["channel_id"],
                channel_name=row["channel_name"],
                model=row["model"],
                prompt_tokens=int(row["prompt_tokens"] or 0),
                completion_tokens=int(row["completion_tokens"] or 0),
                total_tokens=int(row["total_tokens"] or 0),
                cost=round(float(row["cost"] or 0.0), 6),
                ok=bool(row["ok"]),
                error_code=row["error_code"] or "",
                operation=row["operation"] or "",
                latency_ms=int(row["latency_ms"] or 0),
                created_at=_parse(row["created_at"]),
            )
            for row in records
        ]
        by_user = [
            AdminUsageBucket(
                key=row["key"],
                label=(
                    f"{row['display_name']}（{row['username']}）"
                    if row["display_name"] else row["username"]
                ),
                calls=int(row["calls"] or 0),
                failed_calls=int(row["failed_calls"] or 0),
                prompt_tokens=int(row["prompt_tokens"] or 0),
                completion_tokens=int(row["completion_tokens"] or 0),
                total_tokens=int(row["total_tokens"] or 0),
                cost=round(float(row["cost"] or 0.0), 6),
            )
            for row in user_rows
        ]
        by_channel = [
            AdminUsageBucket(
                key=row["key"],
                label=row["label"],
                calls=int(row["calls"] or 0),
                failed_calls=int(row["failed_calls"] or 0),
                prompt_tokens=int(row["prompt_tokens"] or 0),
                completion_tokens=int(row["completion_tokens"] or 0),
                total_tokens=int(row["total_tokens"] or 0),
                cost=round(float(row["cost"] or 0.0), 6),
            )
            for row in channel_rows
        ]
        summary = self._usage_summary(by_user)
        return AdminUsageReport(
            summary=summary,
            by_user=by_user,
            by_channel=by_channel,
            records=view_records,
            start=start or None,
            end=end or None,
        )

    def usage_csv(
        self,
        *,
        user_id: str | None = None,
        channel_id: str | None = None,
        start: str | None = None,
        end: str | None = None,
    ) -> str:
        report = self.usage_report(
            user_id=user_id, channel_id=channel_id, start=start, end=end, limit=5000
        )
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow([
            "时间", "用户", "账号", "通道", "模型", "操作类型", "输入Token", "输出Token",
            "总Token", "预估费用(元)", "成功", "错误码", "耗时(ms)",
        ])
        for record in report.records:
            writer.writerow([
                _csv_safe(record.created_at.isoformat() if record.created_at else ""),
                _csv_safe(record.display_name), _csv_safe(record.username),
                _csv_safe(record.channel_name), _csv_safe(record.model),
                _csv_safe(record.operation), record.prompt_tokens, record.completion_tokens,
                record.total_tokens, _csv_safe(f"{record.cost:.6f}"), "是" if record.ok else "否",
                _csv_safe(record.error_code), record.latency_ms,
            ])
        return "\ufeff" + buffer.getvalue()

    # --- helpers ---------------------------------------------------------

    @staticmethod
    def _fetch_channel(conn, channel_id: str):
        row = conn.execute(
            "SELECT * FROM model_channels WHERE id = ?", (channel_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("未找到该 AI 模型通道")
        return row

    @staticmethod
    def _require_user(conn, user_id: str):
        row = conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise NotFoundError("未找到该账号")

    @staticmethod
    def _channel_view(row) -> ModelChannelView:
        return ModelChannelView(
            id=row["id"],
            name=row["name"],
            provider=row["provider"],
            base_url=row["base_url"],
            model=row["model"],
            key_configured=bool(row["api_key"]),
            key_hint=_mask_key(row["api_key"]),
            active=bool(row["active"]),
            price_in=float(row["price_in"]) if row["price_in"] is not None else None,
            price_out=float(row["price_out"]) if row["price_out"] is not None else None,
            disable_thinking=bool(row["disable_thinking"]),
            description=row["description"] or "",
            updated_by=row["updated_by"] or "",
            updated_at=_parse(row["updated_at"]),
        )

    def _grant_view(self, user_id: str, channel_id: str) -> AdminModelGrantView:
        grants = self.list_grants(user_id=user_id)
        for grant in grants:
            if grant.channel_id == channel_id:
                return grant
        raise NotFoundError("未找到该模型授权")

    @staticmethod
    def _audit(
        conn,
        actor_id: str,
        action: str,
        target_type: str,
        target_id: str,
        detail: str,
    ) -> None:
        conn.execute(
            """INSERT INTO admin_audit
               (actor_id, action, target_type, target_id, detail, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (actor_id or "", action, target_type, target_id, detail[:500], _iso(_utc_now())),
        )


__all__ = ["CentralModelService"]