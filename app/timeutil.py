"""Shared Beijing-time (UTC+8) helpers for quota periods and date filters."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import BusinessRuleError

# China Standard Time has no DST, so a fixed offset avoids tzdata dependence.
CN_TZ = timezone(timedelta(hours=8))
QUOTA_TIMEZONE_NAME = "Asia/Shanghai"


def to_cn(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(CN_TZ)


def today_start_utc(now: datetime) -> datetime:
    local = to_cn(now)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def month_start_utc(now: datetime) -> datetime:
    local = to_cn(now)
    return local.replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    ).astimezone(timezone.utc)


def next_month_start_utc(now: datetime) -> datetime:
    local = to_cn(now)
    year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    return local.replace(
        year=year, month=month, day=1, hour=0, minute=0, second=0, microsecond=0
    ).astimezone(timezone.utc)


def parse_filter_time_utc(value: str | None, *, end: bool = False) -> str | None:
    """Accept YYYY-MM-DD (Beijing day) or ISO datetime and return a UTC ISO bound."""

    text = (value or "").strip()
    if not text:
        return None
    try:
        if len(text) == 10:
            parsed = datetime.fromisoformat(text).replace(tzinfo=CN_TZ)
            if end:
                parsed = parsed + timedelta(days=1)
            return parsed.astimezone(timezone.utc).isoformat()
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=CN_TZ)
        return parsed.astimezone(timezone.utc).isoformat()
    except ValueError as exc:
        raise BusinessRuleError("时间筛选格式不正确") from exc