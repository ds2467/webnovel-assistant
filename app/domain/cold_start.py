"""Pure rule-based proper-name candidate extraction for setting cold start.

This module owns no filesystem and calls no AI. It reads chapter prose, counts
candidate terms by literal frequency, classifies them into four coarse kinds,
and never writes anything: adoption is an explicit, separate decision.

The heuristics are intentionally conservative (minimum frequency + curated
suffix/context markers + stopwords) so the wizard presents a short, useful list
instead of dumping every bigram onto the author. All n-grams of length 2..6 are
counted; only those carrying a classification signal survive, and repeated
names win on frequency while inconsistent context prefixes wash out.
"""

import re

from app.domain.text import ENGLISH_WORD_PATTERN, count_words, hash_bytes, normalize_text
from app.models import (
    COLD_START_CATEGORY_TYPE,
    ColdStartCategory,
    ColdStartScanResult,
    NameCandidate,
)


CJK_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")

# Curated ending markers. A term ending in one of these is a place/faction/skill.
_MARKERS: list[tuple[str, ColdStartCategory]] = [
    ("山脉", ColdStartCategory.PLACE), ("森林", ColdStartCategory.PLACE),
    ("山谷", ColdStartCategory.PLACE), ("湖泊", ColdStartCategory.PLACE),
    ("岛屿", ColdStartCategory.PLACE), ("大陆", ColdStartCategory.PLACE),
    ("帝国", ColdStartCategory.PLACE), ("王国", ColdStartCategory.PLACE),
    ("王朝", ColdStartCategory.PLACE), ("洞府", ColdStartCategory.PLACE),
    ("心法", ColdStartCategory.SKILL), ("剑法", ColdStartCategory.SKILL),
    ("刀法", ColdStartCategory.SKILL), ("拳法", ColdStartCategory.SKILL),
    ("身法", ColdStartCategory.SKILL), ("内功", ColdStartCategory.SKILL),
    ("真经", ColdStartCategory.SKILL), ("宝典", ColdStartCategory.SKILL),
    ("功法", ColdStartCategory.SKILL), ("法诀", ColdStartCategory.SKILL),
    ("门派", ColdStartCategory.FACTION), ("教派", ColdStartCategory.FACTION),
    ("商会", ColdStartCategory.FACTION), ("世家", ColdStartCategory.FACTION),
    ("宗门", ColdStartCategory.FACTION),
    ("诀", ColdStartCategory.SKILL), ("功", ColdStartCategory.SKILL),
    ("术", ColdStartCategory.SKILL), ("经", ColdStartCategory.SKILL),
    ("典", ColdStartCategory.SKILL),
    ("宗", ColdStartCategory.FACTION), ("门", ColdStartCategory.FACTION),
    ("派", ColdStartCategory.FACTION), ("教", ColdStartCategory.FACTION),
    ("盟", ColdStartCategory.FACTION), ("阁", ColdStartCategory.FACTION),
    ("殿", ColdStartCategory.FACTION), ("会", ColdStartCategory.FACTION),
    ("城", ColdStartCategory.PLACE), ("山", ColdStartCategory.PLACE),
    ("海", ColdStartCategory.PLACE), ("江", ColdStartCategory.PLACE),
    ("河", ColdStartCategory.PLACE), ("湖", ColdStartCategory.PLACE),
    ("岛", ColdStartCategory.PLACE), ("峰", ColdStartCategory.PLACE),
    ("谷", ColdStartCategory.PLACE), ("林", ColdStartCategory.PLACE),
    ("原", ColdStartCategory.PLACE), ("国", ColdStartCategory.PLACE),
    ("郡", ColdStartCategory.PLACE), ("镇", ColdStartCategory.PLACE),
    ("村", ColdStartCategory.PLACE), ("关", ColdStartCategory.PLACE),
    ("塔", ColdStartCategory.PLACE), ("寺", ColdStartCategory.PLACE),
    ("观", ColdStartCategory.PLACE), ("府", ColdStartCategory.PLACE),
    ("宫", ColdStartCategory.PLACE),
]

_MARKER_TAIL = {marker: category for marker, category in _MARKERS}
_MARKER_LENGTHS = sorted({len(marker) for marker in _MARKER_TAIL}, reverse=True)

# A term immediately before a speech verb is likely a person's name.
_SPEECH_CUES = tuple(sorted(
    ["说道", "问道", "答道", "笑道", "喊道", "叫道", "沉声道", "低声道",
     "冷冷道", "喃喃道", "喝道", "传音道", "说", "问", "答"],
    key=len, reverse=True,
))

# An honorific is part of the name term itself (e.g. 陈先生, 李公子).
_HONORIFICS = tuple(sorted(
    ["公子", "少爷", "小姐", "姑娘", "夫人", "先生", "将军", "大人",
     "长老", "真人", "道人", "陛下", "殿下", "掌门", "门主", "教主"],
    key=len, reverse=True,
))

# Leading verb/particle characters trimmed from a marker term's head so that
# 修炼青云诀 → 青云诀 and 走出青云宗 → 青云宗. Only leading chars are trimmed.
_VERB_LEAD = frozenset(
    "走出进来到达修炼炼使用让给从向着正在已经又再才就都也与及被把说笑喊叫问答想看听带拿找遇见过回返离开要去建立创飞越包围"
)

_STOPWORDS = frozenset(
    "办法 方法 无法 合法 想法 说法 做法 看法 用法 书法 功夫 成功 功能 功劳 "
    "魔法 法术 佛法 道法 国法 家法 手法 技法 战术 武术 仙术 妖术 法门 "
    "世界 国家 大家 家人 天下 东西 南北 左右 前后 上下 内外 "
    "大人 小人 男人 女人 老人 好人 坏人 众人 世人 主人 客人 敌人 "
    "大门 城门 宫门 师门 佛门 入门 出门 关门 开门 门派 "
    "大会 会议 机会 社会 关系 学会 工会 教会 协会 委员会 "
    "功力 内力 外力 魔力 法力 精力 劳力 能力 权力 势力 "
    "山海 江山 河水 海水 天空 大地 森林 草原 地方 "
    "本书 本章 第一 第二 第三 一个 一些 一种 一样 一般 "
    "没有 可以 因为 所以 但是 然后 如果 虽然 也许 似乎 "
    "自己 他们 我们 你们 她们 这个 那个 什么 怎么 为什么"
    .split()
)

MIN_CANDIDATE_LEN = 2
MAX_CANDIDATE_LEN = 6
DEFAULT_MIN_COUNT = 2
DEFAULT_LIMIT = 120
_SAMPLE_RADIUS = 18


def scan_candidates(
    bodies: list[str],
    existing_terms: set[str],
    ignored: set[str],
    *,
    min_count: int = DEFAULT_MIN_COUNT,
    limit: int = DEFAULT_LIMIT,
) -> ColdStartScanResult:
    """Scan prose and return ranked name suggestions without writing anything.

    ``existing_terms`` are names/aliases already in the bible; ``ignored`` are
    terms the author dismissed. Both are filtered out of the result.
    """

    min_count = max(1, min_count)
    limit = max(1, limit)
    normalized = [normalize_text(body) for body in bodies]
    words = sum(count_words(body) for body in normalized)

    # Count every n-gram for its true corpus frequency, but only keep terms
    # that also carry a classification signal. This way a name repeated in
    # varied contexts still surfaces by frequency instead of being suppressed.
    counts: dict[str, int] = {}
    reasons: dict[str, ColdStartCategory] = {}
    samples: dict[str, str] = {}

    for body in normalized:
        flat = " ".join(body.split())
        for run_match in CJK_RUN.finditer(flat):
            run = run_match.group(0)
            for term, offset in _all_ngrams(run):
                counts[term] = counts.get(term, 0) + 1
                if term not in samples:
                    samples[term] = _sample_at(
                        flat, run_match.start() + offset, len(term)
                    )
            for term, category in _signalled_terms(run):
                reasons.setdefault(term, category)
        for match in ENGLISH_WORD_PATTERN.finditer(flat):
            term = match.group(0)
            if len(term) < 3 or term.lower() in _STOPWORDS:
                continue
            counts[term] = counts.get(term, 0) + 1
            reasons.setdefault(term, ColdStartCategory.CHARACTER)
            if term not in samples:
                samples[term] = _sample_at(flat, match.start(), len(term))

    excluded = {term.strip() for term in existing_terms | ignored if term and term.strip()}
    kept = _dedupe_overlaps(counts, reasons, min_count)

    result: list[NameCandidate] = []
    for term, count in kept.items():
        if term not in reasons or term in excluded or term in _STOPWORDS:
            continue
        category = reasons[term]
        result.append(
            NameCandidate(
                key=f"n-{hash_bytes(term.encode('utf-8'))[:12]}",
                name=term,
                category=category,
                type=COLD_START_CATEGORY_TYPE[category],
                count=count,
                samples=[samples[term]],
            )
        )

    result.sort(key=lambda item: (-item.count, item.category.value, item.name))
    return ColdStartScanResult(
        candidates=result[:limit],
        chapters_scanned=len(bodies),
        words_scanned=words,
        ignored_count=len(ignored),
    )


def _all_ngrams(run: str):
    """Yield every 2..6 char substring with its offset in the CJK run."""

    for length in range(MIN_CANDIDATE_LEN, MAX_CANDIDATE_LEN + 1):
        for start in range(len(run) - length + 1):
            yield run[start:start + length], start


def _signalled_terms(run: str) -> list[tuple[str, ColdStartCategory]]:
    """Return n-grams carrying a marker or person-cue signal from one CJK run."""

    found: dict[str, ColdStartCategory] = {}

    # Terms ending in a curated marker: place / faction / skill. Take up to 4
    # chars before the marker, trim leading verbs, then offer both the full
    # head and its last 2 chars; corpus frequency picks the stable extent.
    for end in range(1, len(run) + 1):
        for length in _MARKER_LENGTHS:
            if length >= end:
                continue
            start = end - length
            category = _MARKER_TAIL.get(run[start:end])
            if category is None:
                continue
            head = run[max(0, start - 4):start]
            while head and head[0] in _VERB_LEAD:
                head = head[1:]
            variants: set[str] = set()
            if head:
                variants.add(head + run[start:end])
                if len(head) >= 2:
                    variants.add(head[-2:] + run[start:end])
            else:
                variants.add(run[start:end])
            for term in variants:
                if MIN_CANDIDATE_LEN <= len(term) <= MAX_CANDIDATE_LEN:
                    found.setdefault(term, category)
            break

    # Terms immediately before a speech verb: character names (exclude the cue).
    for cue in _SPEECH_CUES:
        start = 0
        while True:
            pos = run.find(cue, start)
            if pos < 0:
                break
            for head_len in range(2, min(4, pos) + 1):
                term = run[pos - head_len:pos]
                if MIN_CANDIDATE_LEN <= len(term) <= MAX_CANDIDATE_LEN:
                    found.setdefault(term, ColdStartCategory.CHARACTER)
            start = pos + len(cue)

    # Honorific endings: the name term includes the title (e.g. 陈先生).
    for honorific in _HONORIFICS:
        start = 0
        while True:
            pos = run.find(honorific, start)
            if pos < 0:
                break
            for head_len in range(1, min(4, pos) + 1):
                term = run[pos - head_len:pos + len(honorific)]
                if MIN_CANDIDATE_LEN <= len(term) <= MAX_CANDIDATE_LEN:
                    found.setdefault(term, ColdStartCategory.CHARACTER)
            start = pos + len(honorific)

    return list(found.items())


def _dedupe_overlaps(
    counts: dict[str, int],
    reasons: dict[str, ColdStartCategory],
    min_count: int,
) -> dict[str, int]:
    """Collapse suffix-sharing variants to the most complete frequent term.

    When one term is a suffix of another and both share a category, keep the
    one with the higher corpus frequency; on a tie keep the longer, more
    complete name (青云宗 over 云宗, 陈先生 over 先生).
    """

    eligible = {
        term: count for term, count in counts.items()
        if count >= min_count and term in reasons
    }
    terms = list(eligible)
    drop: set[str] = set()
    for term in terms:
        for length in range(MIN_CANDIDATE_LEN, len(term)):
            other = term[-length:]
            if other not in eligible or reasons[term] != reasons[other]:
                continue
            if (eligible[term], len(term)) > (eligible[other], len(other)):
                drop.add(other)
            else:
                drop.add(term)
    return {term: count for term, count in eligible.items() if term not in drop}


def _sample_at(flat: str, position: int, term_length: int) -> str:
    """Return a compact snippet using the match position known by the scanner."""

    start = max(0, position - _SAMPLE_RADIUS)
    end = min(len(flat), position + term_length + _SAMPLE_RADIUS)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(flat) else ""
    return f"{prefix}{flat[start:end]}{suffix}"
