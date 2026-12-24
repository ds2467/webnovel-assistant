"""Tolerant JSON extraction for model outputs.

Model replies often wrap JSON in Markdown code fences or add a sentence of
prose around it. This module centralises the small amount of parsing logic
needed by every AI feature so the rules stay identical everywhere.
"""

from __future__ import annotations

import json
import re
from typing import Any

_FENCE = re.compile(r"```(?:json)?\s*|\s*```", re.IGNORECASE)


def strip_code_fence(raw: str | None) -> str:
    """Remove Markdown code-fence markers and surrounding whitespace."""

    return _FENCE.sub("", (raw or "").strip()).strip()


def _outermost_json_slice(text: str) -> str | None:
    """Return the substring spanning the outermost object or array, if any.

    When both an object and an array exist, the one that starts first wins so
    prose such as "说明 [1]：{...}" does not pick the bracketed note.
    """

    obj_start, obj_end = text.find("{"), text.rfind("}")
    arr_start, arr_end = text.find("["), text.rfind("]")
    if obj_start != -1 and obj_end > obj_start and (arr_start == -1 or obj_start < arr_start):
        return text[obj_start : obj_end + 1]
    if arr_start != -1 and arr_end > arr_start:
        return text[arr_start : arr_end + 1]
    return None


def extract_json(raw: str | None) -> Any | None:
    """Best-effort JSON parse; return ``None`` when the output is unusable."""

    cleaned = strip_code_fence(raw)
    if not cleaned:
        return None
    try:
        return json.loads(cleaned)
    except ValueError:
        pass
    sliced = _outermost_json_slice(cleaned)
    if sliced is None:
        return None
    try:
        return json.loads(sliced)
    except ValueError:
        return None


def require_json_output(raw: str | None, *, label: str) -> Any:
    """Parse JSON from a model reply or raise ``ValueError`` with a stable message.

    ``label`` names the feature (for example ``"outline"``) so error messages
    stay consistent with the previous per-module wording.
    """

    cleaned = strip_code_fence(raw)
    if not cleaned:
        raise ValueError(f"empty {label} output")
    try:
        return json.loads(cleaned)
    except ValueError:
        pass
    sliced = _outermost_json_slice(cleaned)
    if sliced is None:
        raise ValueError(f"{label} output is not JSON")
    try:
        return json.loads(sliced)
    except ValueError as exc:
        raise ValueError(f"{label} output is not valid JSON") from exc