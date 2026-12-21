"""Local deterministic compliance checks (no model, no network, no cost).

Covers common web-novel pre-submission hygiene: risky / advertising terms,
common typos, accidental duplicated function words, punctuation problems,
and paragraph-level formatting smells. Every issue carries a snippet and a
character span in the original text so the UI can show where to look.
"""

from __future__ import annotations

import re

from app.models import ComplianceIssue

MAX_ISSUES = 500

# (term, category, suggestion). Kept generic and non-political on purpose.
_RISK_TERMS: list[tuple[str, str, str]] = [
    ("加微信", "广告导流", "疑似导流用语，建议删除"),
    ("微信号", "广告导流", "疑似导流用语，建议删除"),
    ("加QQ", "广告导流", "疑似导流用语，建议删除"),
    ("QQ群", "广告导流", "疑似导流用语，建议删除"),
    ("微信公众号", "广告导流", "疑似导流用语，建议删除"),
    ("公众号", "广告导流", "疑似导流用语，建议改为剧情内自然表述"),
    ("扫码", "广告导流", "疑似导流用语，建议删除"),
    ("点击链接", "广告导流", "疑似导流用语，建议删除"),
    ("免费领取", "广告导流", "疑似诱导用语，建议删除"),
    ("私信我", "广告导流", "疑似导流用语，建议删除"),
    ("进群", "广告导流", "疑似导流用语，建议删除"),
    ("VX", "广告导流", "疑似站外导流缩写，建议删除"),
    ("vx", "广告导流", "疑似站外导流缩写，建议删除"),
    ("wx", "广告导流", "疑似站外导流缩写，建议删除"),
    ("赌博", "违规内容", "涉赌风险词，建议修改或删除"),
    ("赌场", "违规内容", "涉赌风险词，建议修改或删除"),
    ("毒品", "违规内容", "涉毒风险词，建议修改或删除"),
    ("吸毒", "违规内容", "涉毒风险词，建议修改或删除"),
    ("贩毒", "违规内容", "涉毒风险词，建议修改或删除"),
    ("洗钱", "违规内容", "违法风险词，建议修改或删除"),
    ("诈骗", "违规内容", "违法风险词，建议结合语境谨慎使用"),
    ("传销", "违规内容", "违法风险词，建议修改或删除"),
    ("裸聊", "低俗内容", "低俗风险词，建议删除"),
    ("约炮", "低俗内容", "低俗风险词，建议删除"),
    ("色情", "低俗内容", "低俗风险词，建议修改或删除"),
    ("分尸", "暴力血腥", "血腥描写风险词，建议弱化处理"),
    ("碎尸", "暴力血腥", "血腥描写风险词，建议弱化处理"),
    ("虐杀", "暴力血腥", "暴力描写风险词，建议弱化处理"),
]

# (wrong, right)
_TYPO_MAP: list[tuple[str, str]] = [
    ("迫不急待", "迫不及待"),
    ("按步就班", "按部就班"),
    ("不径而走", "不胫而走"),
    ("走头无路", "走投无路"),
    ("再接再励", "再接再厉"),
    ("一如继往", "一如既往"),
    ("谈笑风声", "谈笑风生"),
    ("美仑美奂", "美轮美奂"),
    ("震憾", "震撼"),
    ("即然", "既然"),
    ("按装", "安装"),
    ("专心致至", "专心致志"),
    ("无动于中", "无动于衷"),
    ("变本加利", "变本加厉"),
    ("出奇不意", "出其不意"),
    ("甘败下风", "甘拜下风"),
    ("兴高彩烈", "兴高采烈"),
    ("怨天由人", "怨天尤人"),
    ("莫名奇妙", "莫名其妙"),
    ("迫不及待", "迫不及待"),
]
_TYPO_MAP = [pair for pair in _TYPO_MAP if pair[0] != pair[1]]

_HALF_TO_FULL = {
    ",": "，",
    ".": "。",
    ";": "；",
    ":": "：",
    "!": "！",
    "?": "？",
}

_REPEAT_RE = re.compile(r"([的了地得是在他她它我你和就都也很不有这那们])\1")
_LONG_EXCLAIM_RE = re.compile(r"[!！]{4,}|[?？]{4,}|[!！？?]{4,}")


def _is_cjk(ch: str) -> bool:
    if not ch:
        return False
    code = ord(ch)
    if 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF:
        return True
    return ch in "“”‘’（）《》「」『』【】"


def _excerpt(text: str, start: int, end: int, pad: int = 12) -> str:
    left = max(0, start - pad)
    right = min(len(text), end + pad)
    return text[left:right].replace("\r", " ").replace("\n", " ").strip()


def _iter_term_occurrences(text: str, term: str):
    lower_text = text.lower()
    lower_term = term.lower()
    if not lower_term:
        return
    start = 0
    while True:
        index = lower_text.find(lower_term, start)
        if index == -1:
            break
        yield index
        start = index + len(lower_term)


def _check_risk_terms(text: str) -> list[ComplianceIssue]:
    issues: list[ComplianceIssue] = []
    for term, category, suggestion in _RISK_TERMS:
        for start in _iter_term_occurrences(text, term):
            end = start + len(term)
            issues.append(ComplianceIssue(
                category="risk",
                severity="high",
                message=f"命中风险词「{term}」（{category}）",
                excerpt=_excerpt(text, start, end),
                start=start,
                end=end,
                suggestion=suggestion,
            ))
    return issues


def _check_typos(text: str) -> list[ComplianceIssue]:
    issues: list[ComplianceIssue] = []
    for wrong, right in _TYPO_MAP:
        for start in _iter_term_occurrences(text, wrong):
            end = start + len(wrong)
            issues.append(ComplianceIssue(
                category="typo",
                severity="medium",
                message=f"疑似错别字「{wrong}」，应为「{right}」",
                excerpt=_excerpt(text, start, end),
                start=start,
                end=end,
                suggestion=right,
            ))
    return issues


def _check_repetition(text: str) -> list[ComplianceIssue]:
    issues: list[ComplianceIssue] = []
    for match in _REPEAT_RE.finditer(text):
        start, end = match.start(), match.end()
        issues.append(ComplianceIssue(
            category="repetition",
            severity="low",
            message=f"疑似重复字「{match.group(0)}」",
            excerpt=_excerpt(text, start, end),
            start=start,
            end=end,
            suggestion=f"保留一个「{match.group(1)}」",
        ))
    return issues


def _check_punctuation(text: str) -> list[ComplianceIssue]:
    issues: list[ComplianceIssue] = []
    length = len(text)
    for index, ch in enumerate(text):
        if ch not in _HALF_TO_FULL:
            continue
        if ch == ".":
            prev = text[index - 1] if index > 0 else ""
            nxt = text[index + 1] if index + 1 < length else ""
            if prev == "." or nxt == ".":
                continue  # handled by the ellipsis rule
            if prev.isdigit() or nxt.isdigit():
                continue  # decimals / version numbers
        prev = text[index - 1] if index > 0 else ""
        nxt = text[index + 1] if index + 1 < length else ""
        if _is_cjk(prev) or _is_cjk(nxt):
            full = _HALF_TO_FULL[ch]
            issues.append(ComplianceIssue(
                category="punctuation",
                severity="low",
                message=f"中文语境中使用了半角标点「{ch}」，建议改为「{full}」",
                excerpt=_excerpt(text, index, index + 1),
                start=index,
                end=index + 1,
                suggestion=full,
            ))

    for match in re.finditer(r"(?<!\.)\.{3,}(?!\.)", text):
        start, end = match.start(), match.end()
        issues.append(ComplianceIssue(
            category="punctuation",
            severity="low",
            message="省略号写法不规范，建议使用中文省略号「……」",
            excerpt=_excerpt(text, start, end),
            start=start,
            end=end,
            suggestion="……",
        ))

    for match in _LONG_EXCLAIM_RE.finditer(text):
        start, end = match.start(), match.end()
        issues.append(ComplianceIssue(
            category="punctuation",
            severity="low",
            message="连续感叹号/问号过多，建议精简",
            excerpt=_excerpt(text, start, end),
            start=start,
            end=end,
            suggestion="保留 1–2 个",
        ))

    pairs = [("“", "”", "双引号"), ("‘", "’", "单引号"), ("《", "》", "书名号")]
    for left, right, label in pairs:
        left_count = text.count(left)
        right_count = text.count(right)
        if left_count != right_count:
            anchor = text.find(left) if left_count > right_count else text.find(right)
            if anchor < 0:
                anchor = 0
            issues.append(ComplianceIssue(
                category="punctuation",
                severity="medium",
                message=f"{label}不成对（{left} {left_count} 个 / {right} {right_count} 个）",
                excerpt=_excerpt(text, anchor, min(len(text), anchor + 20)),
                start=anchor,
                end=min(len(text), anchor + 1),
                suggestion="检查并补齐成对符号",
            ))
    return issues


def _check_paragraphs(text: str) -> list[ComplianceIssue]:
    issues: list[ComplianceIssue] = []
    seen: dict[str, tuple[int, int]] = {}
    offset = 0
    paragraph_no = 0
    for line in text.split("\n"):
        line_start = offset
        offset += len(line) + 1
        if not line.strip():
            continue
        paragraph_no += 1
        if line[:1] in (" ", "\t"):
            issues.append(ComplianceIssue(
                category="paragraph",
                severity="low",
                message=f"第 {paragraph_no} 段以半角空白开头，建议删除段首空格",
                excerpt=_excerpt(text, line_start, line_start + min(len(line), 20)),
                start=line_start,
                end=line_start + 1,
                suggestion="删除段首半角空白",
            ))
        if len(line) > 800:
            issues.append(ComplianceIssue(
                category="paragraph",
                severity="low",
                message=f"第 {paragraph_no} 段约 {len(line)} 字，段落偏长，建议适当分段",
                excerpt=_excerpt(text, line_start, line_start + 20),
                start=line_start,
                end=line_start + min(len(line), 1),
                suggestion="拆分为多个自然段",
            ))
        key = line.strip()
        if len(key) >= 20:
            if key in seen:
                first_start, first_no = seen[key]
                issues.append(ComplianceIssue(
                    category="paragraph",
                    severity="low",
                    message=f"第 {paragraph_no} 段与第 {first_no} 段内容重复",
                    excerpt=_excerpt(text, line_start, line_start + min(len(line), 20)),
                    start=line_start,
                    end=line_start + len(line),
                    suggestion=f"核对是否与第 {first_no} 段重复",
                ))
            else:
                seen[key] = (line_start, paragraph_no)
    return issues


def check_text(text: str) -> list[ComplianceIssue]:
    """Run every local check and return issues sorted by position."""

    if not text or not text.strip():
        return []
    issues: list[ComplianceIssue] = []
    issues.extend(_check_risk_terms(text))
    issues.extend(_check_typos(text))
    issues.extend(_check_repetition(text))
    issues.extend(_check_punctuation(text))
    issues.extend(_check_paragraphs(text))
    issues.sort(key=lambda issue: (issue.start, issue.category))
    return issues[:MAX_ISSUES]