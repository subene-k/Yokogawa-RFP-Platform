"""Deterministic text extraction. Every parser returns pages; nothing here calls an AI model.

Page conventions (all 1-based ``page_no``):
* PDF  - one page per PDF page (pages without a text layer are listed for OCR).
* Word - consecutive blocks of ~``text_page_chars`` characters, split at paragraph boundaries; the label is the
  nearest heading so citations stay readable.
* Excel - one page per visible sheet. Hidden sheets are NOT extracted (they often contain other customers'
  projects) and are listed in ``flags.hiddenSheets`` for review.
* PowerPoint - one page per slide.
* Text / Markdown / CSV / e-mail body - ~``text_page_chars`` character blocks.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, BinaryIO

MIN_ALNUM = 3  # a PDF page with fewer letters/digits than this has no usable text layer (likely a scan)


@dataclass
class Page:
    text: str
    label: str | None = None
    source: str = "text"


@dataclass
class ParseResult:
    pages: list[Page] = field(default_factory=list)
    flags: dict[str, Any] = field(default_factory=dict)
    # Pages (1-based) that need OCR: PDF pages without a text layer.
    image_pages: list[int] = field(default_factory=list)


class ParseError(Exception):
    pass


def _clean(text: str) -> str:
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    out: list[str] = []
    blank = False
    for ln in lines:
        if not ln.strip():
            if not blank and out:
                out.append("")
            blank = True
        else:
            out.append(ln)
            blank = False
    return "\n".join(out).strip()


def chunk_blocks(blocks: Sequence[tuple[str | None, str]], size: int) -> list[Page]:
    """Group (heading, paragraph) blocks into pages of about ``size`` characters."""
    pages: list[Page] = []
    buf: list[str] = []
    length = 0
    label: str | None = None
    current_heading: str | None = None
    for heading, text in blocks:
        if heading is not None:
            current_heading = heading
        if not text.strip():
            continue
        if buf and length + len(text) > size:
            pages.append(Page(_clean("\n".join(buf)), label))
            buf, length = [], 0
        if not buf:
            label = current_heading
        buf.append(text)
        length += len(text) + 1
    if buf:
        pages.append(Page(_clean("\n".join(buf)), label))
    return pages


def parse_pdf(stream: BinaryIO, max_pages: int) -> ParseResult:
    import pypdfium2 as pdfium

    stream.seek(0)
    try:
        pdf = pdfium.PdfDocument(stream.read())
    except pdfium.PdfiumError as exc:
        raise ParseError("The PDF could not be opened (damaged or password-protected).") from exc
    result = ParseResult()
    try:
        n = len(pdf)
        if n > max_pages:
            result.flags["pagesTruncatedFrom"] = n
            n = max_pages
        for i in range(n):
            page = pdf[i]
            textpage = page.get_textpage()
            text = _clean(textpage.get_text_range())
            textpage.close()
            page.close()
            if sum(ch.isalnum() for ch in text) < MIN_ALNUM:
                result.image_pages.append(i + 1)
            result.pages.append(Page(text))
    finally:
        pdf.close()
    if result.image_pages:
        result.flags["pagesWithoutText"] = result.image_pages
    return result


def render_pdf_page_png(stream: BinaryIO, page_no: int, scale: float = 2.5) -> bytes:
    """Render one PDF page to PNG (for OCR or vision)."""
    import pypdfium2 as pdfium

    stream.seek(0)
    pdf = pdfium.PdfDocument(stream.read())
    try:
        page = pdf[page_no - 1]
        image = page.render(scale=scale).to_pil()
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        return buf.getvalue()
    finally:
        pdf.close()


def parse_docx(stream: BinaryIO, page_chars: int) -> ParseResult:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    stream.seek(0)
    try:
        document = docx.Document(stream)
    except Exception as exc:  # python-docx raises several types for corrupt packages
        raise ParseError("The Word document could not be opened.") from exc

    blocks: list[tuple[str | None, str]] = []
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, document)
            text = para.text.strip()
            style = (para.style.name if para.style is not None else "") or ""
            heading = text if text and (style.lower().startswith("heading") or style.lower() == "title") else None
            blocks.append((heading, text))
        elif tag == "tbl":
            table = Table(child, document)
            rows = []
            for row in table.rows:
                cells: list[str] = []
                for cell in row.cells:
                    value = " ".join(cell.text.split())
                    if not cells or cells[-1] != value:  # merged cells repeat; keep one copy
                        cells.append(value)
                if any(cells):
                    rows.append(" | ".join(cells))
            blocks.append((None, "\n".join(rows)))
    return ParseResult(pages=chunk_blocks(blocks, page_chars))


def parse_xlsx(stream: BinaryIO) -> ParseResult:
    import openpyxl

    stream.seek(0)
    try:
        wb = openpyxl.load_workbook(stream, data_only=True, read_only=False)
    except Exception as exc:
        raise ParseError("The Excel workbook could not be opened.") from exc
    result = ParseResult()
    hidden: list[str] = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            hidden.append(ws.title)
            continue
        rows: list[str] = []
        for row in ws.iter_rows(values_only=True):
            cells = ["" if v is None else " ".join(str(v).split()) for v in row]
            while cells and not cells[-1]:
                cells.pop()
            if any(cells):
                rows.append(" | ".join(cells))
        result.pages.append(Page(_clean("\n".join(rows)), label=ws.title))
    if hidden:
        result.flags["hiddenSheets"] = hidden
    return result


def parse_pptx(stream: BinaryIO) -> ParseResult:
    from pptx import Presentation

    stream.seek(0)
    try:
        prs = Presentation(stream)
    except Exception as exc:
        raise ParseError("The PowerPoint file could not be opened.") from exc
    result = ParseResult()
    for slide in prs.slides:
        texts: list[str] = []
        title = None
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
                if title is None and shape == getattr(slide.shapes, "title", None):
                    title = shape.text_frame.text.strip()
                texts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    texts.append(" | ".join(" ".join(c.text.split()) for c in row.cells))
        result.pages.append(Page(_clean("\n".join(texts)), label=title))
    return result


def decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def parse_text(stream: BinaryIO, page_chars: int) -> ParseResult:
    stream.seek(0)
    text = decode_text(stream.read())
    blocks = [(None, para) for para in text.replace("\r\n", "\n").split("\n\n")]
    return ParseResult(pages=chunk_blocks(blocks, page_chars))
