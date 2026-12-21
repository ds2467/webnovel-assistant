"""Book import parsers: TXT / Markdown / DOCX.

TXT and Markdown are plain text split by chapter headings. DOCX is read
server-side from ``word/document.xml`` (standard library only) so the browser
never needs a third-party zip library. All parsers share the same limits and
return plain ``ImportedChapter`` records.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
import io
import re
import zipfile
import xml.etree.ElementTree as ET

from app.domain.text import normalize_text
from app.models import BusinessRuleError


TXT_IMPORT_VOLUME = "卷一"
MAX_TXT_CHARS = 2_000_000
MAX_TXT_CHAPTERS = 300
PREFACE_TITLE = "序章"
DEFAULT_CHAPTER_TITLE = "正文"
CHAPTER_TITLE_MAX_CHARS = 80
_HEADING_LINE_MAX_CHARS = 60
MAX_DOCX_ARCHIVE_BYTES = 30_000_000
MAX_DOCX_XML_BYTES = 20_000_000
SUPPORTED_EXTENSIONS = (".txt", ".md", ".markdown", ".docx")

# 只认独占一行的「第 X 章/回/节/篇」标题；带正文的长句不会被当成章名。
_CHAPTER_HEADING = re.compile(
    r"^第[0-9０-９零〇一二三四五六七八九十百千万两]+[章回节篇](?:[ \t　:：、.．\-—]*[^\n]{0,48})?$"
)
# 含句读的长句更像正文（如「第一章写得很糟，他想。」），不当作章标题。
_SENTENCE_PUNCT = re.compile(r"[。！？!?，,；;]")
_ATX_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_DOCX_HEADING_STYLE = re.compile(r"^(heading[ \t]*[1-6]|标题[ \t]*[1-6])$", re.I)


def _is_heading(line: str) -> bool:
    return (
        bool(line)
        and len(line) <= _HEADING_LINE_MAX_CHARS
        and not _SENTENCE_PUNCT.search(line)
        and bool(_CHAPTER_HEADING.match(line))
    )


@dataclass(frozen=True)
class ImportedChapter:
    """One chapter parsed from an import file, before it is persisted."""

    title: str
    body: str


@dataclass(frozen=True)
class ParsedDocument:
    """Parsed import file with its detected format (txt | markdown | docx)."""

    format: str
    chapters: list[ImportedChapter]


def _extension(filename: str) -> str:
    clean = (filename or "").strip().replace("\\", "/").split("/")[-1].lower()
    for ext in SUPPORTED_EXTENSIONS:
        if clean.endswith(ext):
            return ext
    return ""


def _title_from_filename(filename: str, extensions: tuple[str, ...] = (".txt",)) -> str:
    stem = filename.strip().replace("\\", "/").split("/")[-1]
    lowered = stem.lower()
    for ext in extensions:
        if lowered.endswith(ext):
            stem = stem[: -len(ext)]
            break
    stem = stem.strip()
    return (stem or DEFAULT_CHAPTER_TITLE)[:CHAPTER_TITLE_MAX_CHARS]


def _validate_text(text: str, label: str) -> None:
    if not text.strip():
        raise BusinessRuleError(f"{label}内容为空")
    if len(text) > MAX_TXT_CHARS:
        raise BusinessRuleError(f"{label}超过 {MAX_TXT_CHARS} 字上限，请拆分后再导入")


def _finalize(chapters: list[ImportedChapter], label: str) -> list[ImportedChapter]:
    cleaned = [
        ImportedChapter(title=item.title[:CHAPTER_TITLE_MAX_CHARS], body=item.body.strip())
        for item in chapters
        if item.body.strip()
    ]
    if not cleaned:
        raise BusinessRuleError(f"{label}中没有可导入的正文内容")
    if len(cleaned) > MAX_TXT_CHAPTERS:
        raise BusinessRuleError(f"{label}超过 {MAX_TXT_CHAPTERS} 章上限，请拆分后再导入")
    return cleaned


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


def parse_markdown_chapters(filename: str, content: str) -> list[ImportedChapter]:
    """Split Markdown by ATX headings (``#`` .. ``######``).

    A leading H1 equal to the filename stem is treated as the book title and
    skipped when nothing sits between it and the next heading. Text before the
    first chapter heading becomes 「序章」.
    """

    if not filename.strip().lower().endswith((".md", ".markdown")):
        raise BusinessRuleError("仅支持导入 Markdown 文件（.md/.markdown）")
    text = normalize_text(content.lstrip("\ufeff"))
    _validate_text(text, "Markdown 文件")
    lines = text.split("\n")

    headings: list[tuple[int, int, str]] = []
    for index, raw in enumerate(lines):
        matched = _ATX_HEADING.match(raw.strip())
        if not matched:
            continue
        title = matched.group(2).strip()[:CHAPTER_TITLE_MAX_CHARS]
        if title:
            headings.append((index, len(matched.group(1)), title))

    default_title = _title_from_filename(filename, (".markdown", ".md"))
    if not headings:
        return [ImportedChapter(title=default_title, body=text.strip())]

    # Skip a leading book-title H1 when it stands alone above the first chapter.
    first_index, first_level, first_title = headings[0]
    content_start = 0
    if first_level == 1 and len(headings) > 1:
        before = "\n".join(lines[:first_index]).strip()
        between = "\n".join(lines[first_index + 1:headings[1][0]]).strip()
        if not before and not between and first_title == default_title:
            headings = headings[1:]
            content_start = first_index + 1

    blocks: list[tuple[str, str]] = []
    preface = "\n".join(lines[content_start:headings[0][0]]).strip()
    for position, (index, _level, title) in enumerate(headings):
        end = headings[position + 1][0] if position + 1 < len(headings) else len(lines)
        body = "\n".join(lines[index + 1:end]).strip()
        blocks.append((title, body))
    if preface:
        blocks.insert(0, (PREFACE_TITLE, preface))
    return _finalize(
        [ImportedChapter(title=title, body=body) for title, body in blocks],
        "Markdown 文件",
    )


def _decode_docx_payload(content_base64: str) -> bytes:
    cleaned = "".join((content_base64 or "").split())
    if not cleaned:
        raise BusinessRuleError("DOCX 文件需要上传文件内容（base64）")
    try:
        raw = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise BusinessRuleError("DOCX 文件内容损坏（base64 解码失败）") from exc
    if not raw:
        raise BusinessRuleError("DOCX 文件内容为空")
    if len(raw) > MAX_DOCX_ARCHIVE_BYTES:
        raise BusinessRuleError("DOCX 文件超过大小上限，请拆分后再导入")
    return raw


def _docx_paragraphs(raw: bytes) -> list[tuple[str, str]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, OSError) as exc:
        raise BusinessRuleError("DOCX 文件损坏或不是有效的 DOCX 文档") from exc
    with archive:
        try:
            info = archive.getinfo("word/document.xml")
        except KeyError as exc:
            raise BusinessRuleError("DOCX 文件缺少正文内容（word/document.xml）") from exc
        if info.file_size > MAX_DOCX_XML_BYTES:
            raise BusinessRuleError("DOCX 正文超过大小上限，请拆分后再导入")
        try:
            with archive.open(info) as handle:
                xml_bytes = handle.read(MAX_DOCX_XML_BYTES + 1)
        except (KeyError, zipfile.BadZipFile, OSError, RuntimeError) as exc:
            raise BusinessRuleError("DOCX 正文读取失败，文件可能已损坏") from exc
    if len(xml_bytes) > MAX_DOCX_XML_BYTES:
        raise BusinessRuleError("DOCX 正文超过大小上限，请拆分后再导入")
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise BusinessRuleError("DOCX 正文解析失败，文件可能已损坏") from exc

    paragraphs: list[tuple[str, str]] = []
    for paragraph in root.iter(f"{_W}p"):
        style = ""
        style_node = paragraph.find(f"{_W}pPr/{_W}pStyle")
        if style_node is not None:
            style = style_node.get(f"{_W}val", "") or ""
        pieces: list[str] = []
        for node in paragraph.iter():
            if node.tag == f"{_W}t" and node.text:
                pieces.append(node.text)
            elif node.tag == f"{_W}tab":
                pieces.append("\t")
            elif node.tag in (f"{_W}br", f"{_W}cr"):
                pieces.append("\n")
        text = "".join(pieces).strip()
        if text:
            paragraphs.append((text, style))
    return paragraphs


def parse_docx_chapters(filename: str, raw: bytes) -> list[ImportedChapter]:
    """Split DOCX text by styled headings or 第N章 lines."""

    if not filename.strip().lower().endswith(".docx"):
        raise BusinessRuleError("仅支持导入 DOCX 文件（.docx）")
    paragraphs = _docx_paragraphs(raw)
    full_text = "\n".join(text for text, _style in paragraphs)
    if not full_text.strip():
        raise BusinessRuleError("DOCX 文件中没有可导入的正文内容")
    if len(full_text) > MAX_TXT_CHARS:
        raise BusinessRuleError(f"DOCX 文件超过 {MAX_TXT_CHARS} 字上限，请拆分后再导入")

    def is_heading_line(text: str, style: str) -> bool:
        if len(text) > _HEADING_LINE_MAX_CHARS or _SENTENCE_PUNCT.search(text):
            return False
        return _is_heading(text) or bool(_DOCX_HEADING_STYLE.match(style.strip()))

    blocks: list[tuple[str, list[str]]] = []
    preface: list[str] = []
    current_title: str | None = None
    current_lines: list[str] = []
    for text, style in paragraphs:
        if is_heading_line(text, style):
            if current_title is not None:
                blocks.append((current_title, current_lines))
            current_title = text[:CHAPTER_TITLE_MAX_CHARS]
            current_lines = []
        elif current_title is None:
            preface.append(text)
        else:
            current_lines.append(text)
    if current_title is not None:
        blocks.append((current_title, current_lines))
    else:
        blocks.append((_title_from_filename(filename, (".docx",)), preface))
    if preface and current_title is not None and "\n".join(preface).strip():
        blocks.insert(0, (PREFACE_TITLE, preface))
    return _finalize(
        [ImportedChapter(title=title, body="\n".join(lines)) for title, lines in blocks],
        "DOCX 文件",
    )


def parse_document(
    filename: str,
    content: str = "",
    content_base64: str = "",
) -> ParsedDocument:
    """Parse TXT / Markdown text or a DOCX base64 payload into chapters."""

    extension = _extension(filename)
    if extension == ".txt":
        if content_base64 and not content:
            raise BusinessRuleError("TXT 文件请上传文本内容")
        return ParsedDocument("txt", parse_txt_chapters(filename, content))
    if extension in (".md", ".markdown"):
        if content_base64 and not content:
            raise BusinessRuleError("Markdown 文件请上传文本内容")
        return ParsedDocument("markdown", parse_markdown_chapters(filename, content))
    if extension == ".docx":
        if content and not content_base64:
            raise BusinessRuleError("DOCX 文件需要上传文件内容（base64）")
        raw = _decode_docx_payload(content_base64)
        return ParsedDocument("docx", parse_docx_chapters(filename, raw))
    raise BusinessRuleError(
        "仅支持导入 TXT / Markdown / DOCX 格式的文本文件（.txt / .md / .docx）"
    )