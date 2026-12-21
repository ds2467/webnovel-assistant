"""Deterministic manuscript formatting (one-click typesetting preview).

Pure function over text: no model, no network, no persistence. The result is a
preview string; the frontend applies it to the editor buffer only when the
author clicks "应用排版", and a snapshot is taken first so it can be rolled
back.

Default web-novel style: every non-empty paragraph is trimmed, half-width
punctuation next to Chinese is normalized to full-width, ``...`` becomes
``……``, paragraphs get a two full-width-space indent, and blank lines are
collapsed. The transform is idempotent.
"""

from __future__ import annotations

import re

_INDENT = "　　"  # two full-width spaces

_HALF_TO_FULL = {
    ",": "，",
    ".": "。",
    ";": "；",
    ":": "：",
    "!": "！",
    "?": "？",
}

_DOTS_RE = re.compile(r"\.{3,}")
_CJK_DOTS_RE = re.compile(r"。{3,}")


def _is_cjk_context(ch: str) -> bool:
    if not ch:
        return False
    code = ord(ch)
    if 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF:
        return True
    return ch in "“”‘’（）《》「」『』【】："


def _normalize_punctuation(paragraph: str) -> str:
    text = _DOTS_RE.sub("……", paragraph)
    text = _CJK_DOTS_RE.sub("……", text)

    chars = list(text)
    length = len(chars)
    for index, ch in enumerate(chars):
        if ch not in _HALF_TO_FULL:
            continue
        prev = chars[index - 1] if index > 0 else ""
        nxt = chars[index + 1] if index + 1 < length else ""
        if ch == ".":
            if prev.isdigit() or nxt.isdigit():
                continue
        if _is_cjk_context(prev) or _is_cjk_context(nxt):
            chars[index] = _HALF_TO_FULL[ch]
    text = "".join(chars)

    # Pair straight double quotes only when balanced inside Chinese text.
    if text.count('"') >= 2 and text.count('"') % 2 == 0 and any(
        0x4E00 <= ord(ch) <= 0x9FFF for ch in text
    ):
        pieces: list[str] = []
        opening = True
        for ch in text:
            if ch == '"':
                pieces.append("“" if opening else "”")
                opening = not opening
            else:
                pieces.append(ch)
        text = "".join(pieces)
    return text


def format_manuscript(
    text: str,
    *,
    indent: bool = True,
    normalize_punctuation: bool = True,
    trim_trailing: bool = True,
    collapse_blank_lines: bool = True,
) -> tuple[str, int, int]:
    """Return ``(formatted_text, total_paragraphs, changed_paragraphs)``."""

    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    result: list[str] = []
    total_paragraphs = 0
    changed_paragraphs = 0

    for raw_line in lines:
        if not raw_line.strip():
            if not collapse_blank_lines:
                if result and result[-1] != "":
                    result.append("")
            continue
        total_paragraphs += 1
        if trim_trailing or indent:
            base = raw_line.strip()
        else:
            base = raw_line
        processed = base
        if normalize_punctuation:
            processed = _normalize_punctuation(processed)
        if indent:
            processed = _INDENT + processed
        if trim_trailing:
            processed = processed.rstrip()
        if processed != raw_line:
            changed_paragraphs += 1
        result.append(processed)

    while result and result[-1] == "":
        result.pop()
    return "\n".join(result), total_paragraphs, changed_paragraphs