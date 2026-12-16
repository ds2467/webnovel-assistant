"""Pure TXT book import: validate a plain-text manuscript and split it into chapters."""

from dataclasses import dataclass
import re

from app.domain.text import normalize_text
from app.models import BusinessRuleError


TXT_IMPORT_VOLUME = "卷一"
MAX_TXT_CHARS = 2_000_000
MAX_TXT_CHAPTERS = 300
PREFACE_TITLE = "序章"
DEFAULT_CHAPTER_TITLE = "正文"
CHAPTER_TITLE_MAX_CHARS = 80
_HEADING_LINE_MAX_CHARS = 60

# 只认独占一行的「第 X 章/回/节/篇」标题；带正文的长句不会被当成章名。
_CHAPTER_HEADING = re.compile(
    r"^第[0-9０-９零〇一二三四五六七八九十百千万两]+[章回节篇](?:[ \t　:：、.．\-—]*[^\n]{0,48})?$"
)
# 含句读的长句更像正文（如「第一章写得很糟，他想。」），不当作章标题。
_SENTENCE_PUNCT = re.compile(r"[。！？!?，,；;]")


def _is_heading(line: str) -> bool:
    return (
        bool(line)
        and len(line) <= _HEADING_LINE_MAX_CHARS
        and not _SENTENCE_PUNCT.search(line)
        and bool(_CHAPTER_HEADING.match(line))
    )
# 含句读的长句更像正文（如「第一章写得很糟，他想。」），不当作章标题。
_SENTENCE_PUNCT = re.compile(r"[。！？!?，,；;]")


def _is_heading(line: str) -> bool:
    return (
        bool(line)
        and len(line) <= _HEADING_LINE_MAX_CHARS
        and not _SENTENCE_PUNCT.search(line)
        and bool(_CHAPTER_HEADING.match(line))
    )


@dataclass(frozen=True)
class ImportedChapter:
    """One chapter parsed from a TXT file, before it is persisted."""

    title: str
    body: str


def parse_txt_chapters(filename: str, content: str) -> list[ImportedChapter]:
    """Validate TXT-only input and split it by chapter headings.

    Rules stay intentionally predictable for a first framework pass:
    - only ``.txt`` files are accepted;
    - a standalone line starting with 第N章/回/节/篇 begins a new chapter;
    - text before the first heading becomes 「序章」 if it is not blank;
    - with no headings the whole file is one chapter titled from the filename.
    """

    if not filename.strip().lower().endswith(".txt"):
        raise BusinessRuleError("仅支持导入 TXT 格式的文本文件")
    text = normalize_text(content.lstrip("\ufeff"))
    if not text.strip():
        raise BusinessRuleError("TXT 文件内容为空")
    if len(text) > MAX_TXT_CHARS:
        raise BusinessRuleError(f"TXT 文件超过 {MAX_TXT_CHARS} 字上限，请拆分后再导入")

    blocks: list[tuple[str, list[str]]] = []
    preface: list[str] = []
    current_title: str | None = None
    current_lines: list[str] = []

    for raw in text.split("\n"):
        stripped = raw.strip()
        if _is_heading(stripped):
            if current_title is not None:
                blocks.append((current_title, current_lines))
            current_title = stripped[:CHAPTER_TITLE_MAX_CHARS]
            current_lines = []
            continue
        if current_title is None:
            preface.append(raw)
        else:
            current_lines.append(raw)

    if current_title is not None:
        blocks.append((current_title, current_lines))
    else:
        blocks.append((_title_from_filename(filename), preface))

    if preface and current_title is not None and "".join(preface).strip():
        blocks.insert(0, (PREFACE_TITLE, preface))

    chapters = [
        ImportedChapter(title=title, body="\n".join(lines).strip())
        for title, lines in blocks
        if "\n".join(lines).strip()
    ]
    if not chapters:
        raise BusinessRuleError("TXT 文件中没有可导入的正文内容")
    if len(chapters) > MAX_TXT_CHAPTERS:
        raise BusinessRuleError(f"TXT 文件超过 {MAX_TXT_CHAPTERS} 章上限，请拆分后再导入")
    return chapters


def _title_from_filename(filename: str) -> str:
    stem = filename.strip().replace("\\", "/").split("/")[-1]
    if stem.lower().endswith(".txt"):
        stem = stem[:-4]
    stem = stem.strip()
    return (stem or DEFAULT_CHAPTER_TITLE)[:CHAPTER_TITLE_MAX_CHARS]
