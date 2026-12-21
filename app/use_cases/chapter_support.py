"""Shared constants and validation helpers for chapter-domain services."""

from __future__ import annotations

import json

from app.models import BusinessRuleError

CONFLICT_DISPOSE_CONFIRMATION = "确认清理冲突副本"
CONFLICT_RESOLUTION_CONFIRMATION = "确认以内存稿覆盖"
QUARANTINE_DISPOSE_CONFIRMATION = "确认清理隔离区"


def _fingerprint(kind: str, *parts) -> str:
    payload = json.dumps([kind, *map(str, parts)], ensure_ascii=False).encode("utf-8")
    from app.domain.text import hash_bytes

    return hash_bytes(payload)


def _clean_volume(value: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise BusinessRuleError("分卷名称不能为空")
    if len(cleaned) > 100:
        raise BusinessRuleError("分卷名称不能超过 100 个字符")
    if cleaned in (".", "..") or any(character in cleaned for character in '\\/:*?"<>|'):
        raise BusinessRuleError("分卷名称包含非法字符")
    return cleaned