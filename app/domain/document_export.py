"""Dependency-free DOCX and EPUB manuscript renderers."""

from dataclasses import dataclass
import hashlib
from html import escape as html_escape
import io
from uuid import NAMESPACE_URL, uuid5
from xml.sax.saxutils import escape as xml_escape
import zipfile


@dataclass(frozen=True)
class ExportSection:
    volume: str
    heading: str
    body: str


def render_docx(
    sections: list[ExportSection],
    book_name: str,
    outline_text: str = "",
    settings_text: str = "",
) -> bytes:
    """Build a minimal valid WordprocessingML document with headings."""

    paragraphs: list[str] = []
    paragraphs.append(_docx_paragraph(book_name, "Title"))

    def add_manual_section(title: str, text: str) -> None:
        paragraphs.append(_docx_paragraph(title, "Heading1"))
        for block in _blocks(text):
            paragraphs.append(_docx_paragraph(block))

    if outline_text.strip():
        add_manual_section("附录：作品大纲", outline_text)
    if settings_text.strip():
        add_manual_section("附录：作品设定", settings_text)

    current_volume = None
    for section in sections:
        if section.volume != current_volume:
            current_volume = section.volume
            paragraphs.append(_docx_paragraph(current_volume, "Heading1"))
        paragraphs.append(_docx_paragraph(section.heading, "Heading2"))
        for block in _blocks(section.body):
            paragraphs.append(_docx_paragraph(block))

    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        + "".join(paragraphs)
        + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/>'
        "</w:sectPr></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    document_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        "</Relationships>"
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:docDefaults><w:rPrDefault><w:rPr>'
        '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体"/>'
        '<w:sz w:val="24"/><w:szCs w:val="24"/>'
        "</w:rPr></w:rPrDefault></w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
        '<w:pPr><w:spacing w:line="360" w:lineRule="auto"/><w:ind w:firstLine="480"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/>'
        '<w:pPr><w:jc w:val="center"/><w:spacing w:after="240"/></w:pPr>'
        '<w:rPr><w:b/><w:sz w:val="44"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
        '<w:pPr><w:jc w:val="center"/><w:spacing w:before="360" w:after="180"/></w:pPr>'
        '<w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/>'
        '<w:pPr><w:spacing w:before="240" w:after="120"/></w:pPr>'
        '<w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style>'
        "</w:styles>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/_rels/document.xml.rels", document_rels)
        archive.writestr("word/styles.xml", styles)
    return buffer.getvalue()


def render_epub(
    sections: list[ExportSection],
    book_name: str,
    outline_text: str = "",
    settings_text: str = "",
) -> bytes:
    """Build a basic EPUB 3 package with navigation and one XHTML per chapter."""

    pages: list[tuple[str, str, str]] = []  # (id, title, xhtml)
    spine: list[str] = []
    for index, section in enumerate(sections, start=1):
        item_id = f"chap-{index:04d}"
        body_html = "".join(
            f"<p>{html_escape(block)}</p>" for block in _blocks(section.body)
        )
        volume = f"<h1>{html_escape(section.volume)}</h1>" if (
            index == 1 or sections[index - 2].volume != section.volume
        ) else ""
        xhtml = _xhtml_page(
            f"{section.volume} · {section.heading}",
            f"{volume}<h2>{html_escape(section.heading)}</h2>{body_html}",
        )
        pages.append((item_id, f"{section.volume} · {section.heading}", xhtml))
        spine.append(item_id)
    for item_id, title, text in (
        ("appendix-outline", "附录：作品大纲", outline_text),
        ("appendix-settings", "附录：作品设定", settings_text),
    ):
        if text.strip():
            body_html = "".join(f"<p>{html_escape(block)}</p>" for block in _blocks(text))
            pages.append((item_id, title, _xhtml_page(title, f"<h1>{title}</h1>{body_html}")))
            spine.append(item_id)

    identifier = f"urn:uuid:{uuid5(NAMESPACE_URL, book_name + '|' + '|'.join(item[0] for item in pages))}"
    modified = "2026-01-01T00:00:00Z"
    manifest = [
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '<item id="css" href="style.css" media-type="text/css"/>',
    ]
    for item_id, _, _ in pages:
        manifest.append(
            f'<item id="{item_id}" href="{item_id}.xhtml" media-type="application/xhtml+xml"/>'
        )
    nav_items = "".join(
        f'<li><a href="{item_id}.xhtml">{html_escape(title)}</a></li>'
        for item_id, title, _ in pages
    )
    nav = _xhtml_page(
        "目录",
        f'<h1>目录</h1><nav epub:type="toc" id="toc"><ol>{nav_items}</ol></nav>',
        extra_ns=' xmlns:epub="http://www.idpf.org/2007/ops"',
    )
    content_opf = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="book-id">{identifier}</dc:identifier>'
        f"<dc:title>{xml_escape(book_name)}</dc:title>"
        "<dc:language>zh-CN</dc:language>"
        f'<meta property="dcterms:modified">{modified}</meta>'
        "</metadata>"
        f'<manifest>{"".join(manifest)}</manifest>'
        "<spine>" + "".join(f'<itemref idref="{item_id}"/>' for item_id in spine) + "</spine>"
        "</package>"
    )
    container = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        "<rootfiles><rootfile full-path=\"OEBPS/content.opf\" "
        'media-type="application/oebps-package+xml"/></rootfiles></container>'
    )
    css = (
        "body{font-family:serif;line-height:1.8;margin:1em;}"
        "h1,h2{text-align:center;}p{text-indent:2em;margin:0.6em 0;}"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("OEBPS/content.opf", content_opf, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("OEBPS/nav.xhtml", nav, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("OEBPS/style.css", css, compress_type=zipfile.ZIP_DEFLATED)
        for item_id, _, xhtml in pages:
            archive.writestr(f"OEBPS/{item_id}.xhtml", xhtml, compress_type=zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def _docx_paragraph(text: str, style: str | None = None) -> str:
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    safe = xml_escape(text)
    preserve = ' xml:space="preserve"' if text != text.strip() or "  " in text else ""
    return f"<w:p>{props}<w:r><w:t{preserve}>{safe}</w:t></w:r></w:p>"


def _blocks(text: str) -> list[str]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = [block.strip() for block in normalized.split("\n\n") if block.strip()]
    if len(blocks) <= 1 and "\n" in normalized:
        blocks = [line.strip() for line in normalized.splitlines() if line.strip()]
    return blocks


def _xhtml_page(title: str, body: str, extra_ns: str = "") -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<!DOCTYPE html>'
        f'<html xmlns="http://www.w3.org/1999/xhtml"{extra_ns} xml:lang="zh-CN" lang="zh-CN">'
        f"<head><title>{html_escape(title)}</title>"
        '<link rel="stylesheet" type="text/css" href="style.css"/></head>'
        f"<body>{body}</body></html>"
    )