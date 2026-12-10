"""Canonical text, frontmatter, hashing, and word-count rules."""

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from typing import Any

import yaml


CHINESE_PATTERN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
ENGLISH_WORD_PATTERN = re.compile(r"[A-Za-z]+(?:['-][A-Za-z]+)*")
HASH_CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class MarkdownDocument:
    """Parsed Markdown with metadata separated from the authoritative body."""

    metadata: dict[str, Any]
    body: str


def normalize_text(value: str) -> str:
    """Normalize all supported newline sequences to LF."""

    return value.replace("\r\n", "\n").replace("\r", "\n")


def split_frontmatter(markdown: str) -> MarkdownDocument:
    """Parse optional YAML frontmatter without including it in the body."""

    text = normalize_text(markdown)
    if not text.startswith("---\n"):
        return MarkdownDocument(metadata={}, body=text)

    closing_end = _find_frontmatter_closing(text)
    raw_metadata = text[4:closing_end]
    try:
        metadata = yaml.safe_load(raw_metadata) or {}
    except yaml.YAMLError as exc:
        raise ValueError("Invalid frontmatter YAML") from exc
    if not isinstance(metadata, dict):
        raise ValueError("Invalid frontmatter: expected a mapping")

    body_start = closing_end + 5
    return MarkdownDocument(metadata=metadata, body=text[body_start:])


def _find_frontmatter_closing(text: str) -> int:
    """Return the newline offset immediately before the closing delimiter."""

    closing = text.find("\n---\n", 4)
    if closing >= 0:
        return closing
    if text.endswith("\n---"):
        return len(text) - 4
    raise ValueError("Invalid frontmatter: missing closing delimiter")


def serialize_markdown(metadata: dict[str, Any], body: str) -> str:
    """Serialize a chapter using stable UTF-8/LF-friendly Markdown."""

    normalized_body = normalize_text(body)
    if not metadata:
        return normalized_body
    frontmatter = yaml.safe_dump(
        metadata,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )
    return f"---\n{frontmatter}---\n{normalized_body}"


def content_hash(markdown: str) -> str:
    """Hash only the normalized body, excluding all frontmatter fields."""

    return body_hash(split_frontmatter(markdown).body)


def body_hash(body: str) -> str:
    """Hash normalized body text without requiring a Markdown wrapper."""

    return hashlib.sha256(normalize_text(body).encode("utf-8")).hexdigest()


def normalized_file_hash(markdown: str) -> str:
    """Hash the complete normalized UTF-8 file content used for new writes."""

    return hash_bytes(normalize_text(markdown).encode("utf-8"))


def hash_bytes(value: bytes) -> str:
    """Return a SHA-256 hex digest for bytes."""

    return hashlib.sha256(value).hexdigest()


def file_hash(path: Path) -> str:
    """Hash the complete on-disk file bytes without newline normalization."""

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(HASH_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def count_words(value: str) -> int:
    """Count Chinese characters plus English words, excluding punctuation."""

    normalized = normalize_text(value)
    chinese_count = len(CHINESE_PATTERN.findall(normalized))
    english_count = len(ENGLISH_WORD_PATTERN.findall(normalized))
    return chinese_count + english_count
