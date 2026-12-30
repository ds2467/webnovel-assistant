"""Memory 2.0 domain: extraction prompt, tolerant JSON parsing, excerpt fitting.

The model reads one saved chapter plus a compact list of known characters and
open foreshadows, and returns only *changes*: character states, relationship
changes and foreshadow changes. Everything is bounded so single-chapter
extraction cost stays capped (one call, clipped input, clipped output).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.foreshadow import planted_paragraph
from app.domain.json_extract import require_json_output
from app.domain.text import normalize_text


MAX_CHAPTER_CHARS = 6000
MAX_CHARACTERS = 12
MAX_RELATIONSHIPS = 8
MAX_FORESHADOWS = 8
MAX_NAME_CHARS = 100
MAX_SUMMARY_CHARS = 600
MAX_DETAIL_CHARS = 1200
MAX_EVIDENCE_CHARS = 300
MAX_EXCERPT_CHARS = 300
MAX_TYPE_CHARS = 50
MAX_OPEN_FORESHADOWS = 20


@dataclass(frozen=True)
class ExtractedCharacter:
    name: str
    state: str
    evidence: str = ""


@dataclass(frozen=True)
class ExtractedRelationship:
    source: str
    target: str
    change: str
    evidence: str = ""


@dataclass(frozen=True)
class ExtractedForeshadow:
    action: str
    type: str
    subject: str
    change: str
    evidence: str = ""
    target_id: str = ""


@dataclass(frozen=True)
class ExtractionDraft:
    characters: list[ExtractedCharacter] = field(default_factory=list)
    relationships: list[ExtractedRelationship] = field(default_factory=list)
    foreshadows: list[ExtractedForeshadow] = field(default_factory=list)


def _clip(text: object, limit: int) -> str:
    value = str(text or "").strip()
    return value if len(value) <= limit else value[:limit] + "…"


def _clean(text: object, limit: int) -> str:
    """Clip without appending an ellipsis (safe for verbatim excerpts)."""

    value = " ".join(str(text or "").split())
    return value[:limit]


def build_extraction_messages(
    *,
    chapter_title: str,
    chapter_number: int,
    chapter_body: str,
    characters: list[str] | None = None,
    open_foreshadows: list[dict] | None = None,
) -> list[dict]:
    """Render the bounded extraction prompt for one saved chapter."""

    system = (
        "你是长篇连载的「记忆管理员」。请通读本章正文，只抽取相对既有设定发生的"
        "新变化：人物状态变化、人物关系变化、伏笔变化。没有变化的不要硬凑，不要重复"
        "已知设定，不要编造正文里没有依据的内容。evidence 必须摘录正文原句（可直接"
        "在正文中检索到的连续片段）。只输出 JSON，不要解释。"
        '格式：{"characters":[{"name":"角色名","state":"本章结束时的新状态'
        '（身份、处境、伤势、心态、持有物等变化）","evidence":"原文摘句"}],'
        '"relationships":[{"source":"角色A","target":"角色B","change":"关系变化",'
        '"evidence":"原文摘句"}],'
        '"foreshadows":[{"action":"plant|advance|resolve","type":"伏笔类型（如 信物/身世/仇怨）",'
        '"subject":"涉及的伏笔关键词","change":"埋下/推进/回收了什么",'
        '"targetId":"推进或回收时填下方未回收伏笔 id，否则留空","evidence":"原文摘句"}]}。'
        "没有某类变化时对应数组为空。"
    )
    names = [name for name in (characters or []) if name][:60]
    foreshadows = (open_foreshadows or [])[:MAX_OPEN_FORESHADOWS]
    foreshadow_lines = [
        f"- {item['id']}｜{_clip(item.get('type', ''), 30)}｜{_clip(item.get('excerpt', ''), 80)}"
        for item in foreshadows
    ]
    user = (
        f"【章节】第 {chapter_number} 章《{chapter_title or '未定'}》\n"
        f"【已知角色】{'、'.join(names) if names else '（暂无角色库，请按正文中的人名抽取）'}\n"
        f"【未回收伏笔】\n{chr(10).join(foreshadow_lines) if foreshadow_lines else '（暂无）'}\n\n"
        f"【本章正文（节选）】\n{_clip(chapter_body, MAX_CHAPTER_CHARS)}\n\n"
        "请输出 JSON。"
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


_ACTION_ALIASES = {
    "plant": "plant", "埋下": "plant", "埋设": "plant", "新增": "plant",
    "advance": "advance", "推进": "advance", "发展": "advance", "强化": "advance",
    "resolve": "resolve", "回收": "resolve", "揭晓": "resolve", "兑现": "resolve",
}


def normalize_action(raw: object) -> str:
    text = str(raw or "").strip().lower()
    return _ACTION_ALIASES.get(text, "plant")


def parse_extraction(
    raw: str,
    *,
    open_foreshadow_ids: set[str] | None = None,
    known_characters: list[str] | None = None,
) -> ExtractionDraft:
    """Parse a model reply into a bounded, normalized extraction draft.

    Malformed items are skipped rather than fabricated. ``advance``/``resolve``
    without a matching open foreshadow id degrade to ``plant`` so a confirm
    never points at a non-existent ledger row.
    """

    payload = require_json_output(raw, label="memory")
    if not isinstance(payload, dict):
        raise ValueError("memory output has no object")
    open_ids = set(open_foreshadow_ids or set())
    known = {name.strip() for name in (known_characters or []) if name and name.strip()}

    characters: list[ExtractedCharacter] = []
    raw_chars = payload.get("characters")
    if isinstance(raw_chars, list):
        for item in raw_chars:
            if not isinstance(item, dict):
                continue
            name = _clean(item.get("name"), MAX_NAME_CHARS)
            state = _clean(item.get("state"), MAX_SUMMARY_CHARS)
            if not name or not state:
                continue
            if known and name not in known:
                # New names are still valid: authors may introduce characters
                # before adding them to the bible.
                pass
            characters.append(ExtractedCharacter(
                name=name, state=state, evidence=_clean(item.get("evidence"), MAX_EVIDENCE_CHARS),
            ))
            if len(characters) >= MAX_CHARACTERS:
                break

    relationships: list[ExtractedRelationship] = []
    raw_rels = payload.get("relationships")
    if isinstance(raw_rels, list):
        for item in raw_rels:
            if not isinstance(item, dict):
                continue
            source = _clean(item.get("source"), MAX_NAME_CHARS)
            target = _clean(item.get("target"), MAX_NAME_CHARS)
            change = _clean(item.get("change"), MAX_SUMMARY_CHARS)
            if not source or not target or not change or source == target:
                continue
            relationships.append(ExtractedRelationship(
                source=source, target=target, change=change,
                evidence=_clean(item.get("evidence"), MAX_EVIDENCE_CHARS),
            ))
            if len(relationships) >= MAX_RELATIONSHIPS:
                break

    foreshadows: list[ExtractedForeshadow] = []
    raw_fores = payload.get("foreshadows")
    if isinstance(raw_fores, list):
        for item in raw_fores:
            if not isinstance(item, dict):
                continue
            change = _clean(item.get("change"), MAX_SUMMARY_CHARS)
            if not change:
                continue
            action = normalize_action(item.get("action"))
            target_id = _clean(item.get("target_id") or item.get("targetId"), 64)
            if target_id not in open_ids:
                target_id = ""
            if action in ("advance", "resolve") and not target_id:
                action = "plant"
            foreshadows.append(ExtractedForeshadow(
                action=action,
                type=_clean(item.get("type"), MAX_TYPE_CHARS) or "伏笔",
                subject=_clean(item.get("subject"), MAX_NAME_CHARS),
                change=change,
                evidence=_clean(item.get("evidence"), MAX_EVIDENCE_CHARS),
                target_id=target_id,
            ))
            if len(foreshadows) >= MAX_FORESHADOWS:
                break

    return ExtractionDraft(
        characters=characters, relationships=relationships, foreshadows=foreshadows,
    )


def item_signature(kind: str, subject: str, counterpart: str, action: str, summary: str) -> tuple:
    """Stable dedupe key for extracted items across repeated extractions."""

    return (
        kind,
        subject.strip().lower(),
        counterpart.strip().lower(),
        action.strip().lower(),
        " ".join(summary.split()).lower(),
    )


def fit_planted_excerpt(body: str, evidence: str, subject: str = "") -> str:
    """Return a verbatim excerpt from ``body`` that can anchor a foreshadow row.

    Prefers the extracted evidence when it exists in one paragraph; otherwise
    falls back to the paragraph mentioning the evidence prefix or the subject,
    then to the first paragraph. The result is always a contiguous substring of
    a normalized paragraph so ``planted_paragraph`` can locate it again.
    """

    normalized = normalize_text(body or "")
    if not normalized.strip():
        return ""
    clean_evidence = normalize_text(evidence or "").strip()
    if clean_evidence and planted_paragraph(normalized, clean_evidence) is not None:
        return clean_evidence[:MAX_EXCERPT_CHARS]
    paragraphs = [p.strip() for p in normalized.split("\n\n") if p.strip()]
    if not paragraphs:
        return ""
    probe = clean_evidence[:16]
    if len(probe) >= 4:
        for paragraph in paragraphs:
            if probe in paragraph:
                return paragraph[:MAX_EXCERPT_CHARS]
    if subject:
        for paragraph in paragraphs:
            if subject in paragraph:
                return paragraph[:MAX_EXCERPT_CHARS]
    return paragraphs[0][:MAX_EXCERPT_CHARS]
