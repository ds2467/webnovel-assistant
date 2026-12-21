"""Local compliance check + one-click formatting service (no model calls)."""

from __future__ import annotations

from app.domain.compliance import check_text
from app.domain.formatting import format_manuscript
from app.models import (
    ComplianceCheckResult,
    FormatRequest,
    FormatResult,
    TextAuditRequest,
)


class ComplianceService:
    """Pure local text audits; nothing is read from or written to disk."""

    def check(self, payload: TextAuditRequest) -> ComplianceCheckResult:
        issues = check_text(payload.text)
        high = sum(1 for issue in issues if issue.severity == "high")
        medium = sum(1 for issue in issues if issue.severity == "medium")
        low = sum(1 for issue in issues if issue.severity == "low")
        return ComplianceCheckResult(
            issueCount=len(issues),
            highCount=high,
            mediumCount=medium,
            lowCount=low,
            issues=issues,
        )

    def format(self, payload: FormatRequest) -> FormatResult:
        text, total, changed = format_manuscript(
            payload.text,
            indent=payload.indent,
            normalize_punctuation=payload.normalizePunctuation,
            trim_trailing=payload.trimTrailing,
            collapse_blank_lines=payload.collapseBlankLines,
        )
        return FormatResult(
            text=text,
            totalParagraphs=total,
            changedParagraphs=changed,
        )