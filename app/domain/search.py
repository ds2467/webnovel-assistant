"""Pure tokenization, snippets, and name-dictionary matching for S1 search."""

from dataclasses import dataclass
import re

from app.domain.text import ENGLISH_WORD_PATTERN, normalize_text
from app.models import NameMatch, SettingEntryType


CJK_RUN_PATTERN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")
SNIPPET_RADIUS = 60


@dataclass(frozen=True)
class SearchDocument:
    """One authoritative document projected into the disposable search cache."""

    key: str
    kind: str
    resource_id: str
    title: str
    volume: str
    content_hash: str
    body: str


@dataclass(frozen=True)
class SearchHit:
    """Internal ranked hit returned by SQLite before API DTO conversion."""

    document: SearchDocument
    score: float


def search_tokens(value: str) -> list[str]:
    """Tokenize Chinese unigrams/bigrams and English words for SQLite FTS5."""

    normalized = normalize_text(value).lower()
    tokens: list[str] = []
    for run in CJK_RUN_PATTERN.findall(normalized):
        tokens.extend(run)
        tokens.extend(run[index:index + 2] for index in range(len(run) - 1))
    tokens.extend(match.group(0) for match in ENGLISH_WORD_PATTERN.finditer(normalized))
    return list(dict.fromkeys(token for token in tokens if token.strip()))


def snippet_for(body: str, query: str, radius: int = SNIPPET_RADIUS) -> str:
    """Build a compact Unicode-safe snippet around the first literal query term."""

    normalized = " ".join(normalize_text(body).split())
    terms = [term for term in normalize_text(query).split() if term]
    positions = [normalized.find(term) for term in terms if normalized.find(term) >= 0]
    center = min(positions) if positions else 0
    start = max(0, center - radius // 2)
    end = min(len(normalized), center + radius)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(normalized) else ""
    return f"{prefix}{normalized[start:end]}{suffix}"


def match_name_entries(entries: list[dict], text: str) -> list[NameMatch]:
    """Count literal name/alias occurrences without treating regex input as code."""

    matches: list[NameMatch] = []
    for entry in entries:
        terms = list(dict.fromkeys([entry["name"], *entry["aliases"]]))
        matched = [term for term in terms if term and term in text]
        count = sum(text.count(term) for term in matched)
        if not count:
            continue
        matches.append(
            NameMatch(
                setting_id=entry["id"],
                entry_type=SettingEntryType(entry["type"]),
                name=entry["name"],
                matched_terms=matched,
                count=count,
            )
        )
    return sorted(matches, key=lambda item: (-item.count, item.setting_id))
