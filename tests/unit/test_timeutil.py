"""Tests for Beijing-time quota periods and date filters."""

from __future__ import annotations

from datetime import datetime, timezone

from app.timeutil import (
    month_start_utc,
    next_month_start_utc,
    parse_filter_time_utc,
    today_start_utc,
)


def test_month_boundary_uses_beijing_midnight() -> None:
    now = datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc)  # 2026-12-01 00:00 北京时间
    assert month_start_utc(now).isoformat() == "2026-11-30T16:00:00+00:00"
    assert next_month_start_utc(now).isoformat() == "2026-12-31T16:00:00+00:00"


def test_month_boundary_just_before_beijing_new_month() -> None:
    now = datetime(2026, 11, 30, 15, 59, 59, tzinfo=timezone.utc)  # 北京 11-30 23:59:59
    assert month_start_utc(now).isoformat() == "2026-10-31T16:00:00+00:00"


def test_december_rolls_over_to_next_year() -> None:
    now = datetime(2026, 12, 24, 2, 0, tzinfo=timezone.utc)
    assert next_month_start_utc(now).isoformat() == "2026-12-31T16:00:00+00:00"


def test_today_start_is_beijing_day() -> None:
    now = datetime(2026, 12, 23, 16, 30, tzinfo=timezone.utc)  # 北京 12-24 00:30
    assert today_start_utc(now).isoformat() == "2026-12-23T16:00:00+00:00"


def test_date_filter_is_beijing_natural_day() -> None:
    assert parse_filter_time_utc("2026-12-24") == "2026-12-23T16:00:00+00:00"
    assert parse_filter_time_utc("2026-12-24", end=True) == "2026-12-24T16:00:00+00:00"
    assert parse_filter_time_utc("2026-12-24T08:00:00") == "2026-12-24T00:00:00+00:00"
    assert parse_filter_time_utc("2026-12-24T00:00:00Z") == "2026-12-24T00:00:00+00:00"
    assert parse_filter_time_utc("") is None