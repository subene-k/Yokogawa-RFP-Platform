"""Fictional sample export templates (Q-23 default), shaped like the Yokogawa masters seen in the training packs.

* ``des_tms`` — TLS-style TMS proposal: cover with placeholders, revision table, table of contents, custom heading
  style based on Heading 1, chapters from Executive Summary to a "Response to Customer Requirements" chapter.
* ``des_blending`` — AMB-style Blending proposal with built-in headings and no response chapter (appended).
* ``rsbm_a11`` — RSBM A1.1 "Basis & Assumptions" with a custom chapter style that only has an outline level and a
  "Table of Compliance" chapter.

All names, numbers and texts are invented. Each template has a header and footer with placeholders and a PAGE field,
a section break after the cover page, a logo image, an instruction paragraph and a review comment, so that the
fidelity tests can check that those survive (or are removed) as intended.
"""

from __future__ import annotations

import io
import struct
import zlib

from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.paragraph import Paragraph


def _png(width: int = 60, height: int = 20, rgb: tuple[int, int, int] = (0, 84, 166)) -> bytes:
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def _field(paragraph: Paragraph, instruction: str, shown: str) -> None:
    def fld(kind: str) -> None:
        r = OxmlElement("w:r")
        f = OxmlElement("w:fldChar")
        f.set(qn("w:fldCharType"), kind)
        r.append(f)
        paragraph._p.append(r)

    fld("begin")
    r = OxmlElement("w:r")
    it = OxmlElement("w:instrText")
    it.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    it.text = f" {instruction} "
    r.append(it)
    paragraph._p.append(r)
    fld("separate")
    paragraph.add_run(shown)
    fld("end")


def _base(title_style_font: str = "Arial") -> DocxDocument:
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = title_style_font
    normal.font.size = Pt(10)
    return doc


def _cover(doc: DocxDocument, kind: str) -> None:
    doc.add_picture(io.BytesIO(_png()), width=Cm(4))
    doc.add_paragraph(kind, style="Title")
    p = doc.add_paragraph()
    # A placeholder split over two runs with different formatting, as Word often stores it.
    p.add_run("Prepared for ")
    p.add_run("<<Cust").bold = True
    p.add_run("omer>>")
    doc.add_paragraph("<<Tender Title>>", style="Subtitle")
    doc.add_paragraph("Customer RFQ: <<RFQ No>>")
    doc.add_paragraph("Our reference: <<Yokogawa Ref>>   Revision: <<Revision>>   Date: <<Date>>")
    doc.add_paragraph("Prepared by: <<Prepared By>>")
    table = doc.add_table(rows=2, cols=3)
    table.style = doc.styles["Table Grid"]
    for i, h in enumerate(("Rev.", "Date", "Description")):
        table.rows[0].cells[i].text = h
    table.rows[1].cells[0].text = "<<Revision>>"
    table.rows[1].cells[1].text = "<<Date>>"
    table.rows[1].cells[2].text = "Issued for proposal"
    toc = doc.add_paragraph("Table of Contents", style="Heading 9")
    toc.style = doc.styles["Normal"]
    toc.runs[0].bold = True
    _field(doc.add_paragraph(), 'TOC \\o "1-3" \\h \\z \\u', "Right-click and update the table of contents.")
    doc.add_section(WD_SECTION.NEW_PAGE)


def _header_footer(doc: DocxDocument, label: str) -> None:
    sect = doc.sections[0]
    sect.header.paragraphs[0].text = f"{label} — <<Yokogawa Ref>> Rev. <<Revision>>"
    fp = sect.footer.paragraphs[0]
    fp.add_run("Fictional Engineering Co. — Confidential — Page ")
    _field(fp, "PAGE", "1")


def _comment(doc: DocxDocument, paragraph: Paragraph, text: str) -> None:
    if paragraph.runs and hasattr(doc, "add_comment"):
        doc.add_comment(paragraph.runs, text=text, author="Template Owner", initials="TO")


def des_tms() -> bytes:
    doc = _base()
    h1 = doc.styles.add_style("YKG Heading 1", WD_STYLE_TYPE.PARAGRAPH)
    h1.base_style = doc.styles["Heading 1"]
    h1.font.size = Pt(16)
    _cover(doc, "Terminal Management System Proposal")
    _header_footer(doc, "TMS Proposal")

    doc.add_paragraph("Executive Summary", style="YKG Heading 1")
    ins = doc.add_paragraph("[Insert an executive summary of the proposed solution for <<Customer>>.]")
    _comment(doc, ins, "Keep this under one page.")
    doc.add_paragraph("Proposed Solution", style="YKG Heading 1")
    doc.add_paragraph("Guidance: describe the proposed TMS architecture and modules.")
    doc.add_paragraph("System Architecture", style="Heading 2")
    doc.add_paragraph("Scope of Supply", style="YKG Heading 1")
    doc.add_paragraph("[Describe hardware, software and services in scope.]")
    doc.add_paragraph("Hardware", style="Heading 2")
    doc.add_paragraph("Software", style="Heading 2")
    doc.add_paragraph("Project Execution Plan", style="YKG Heading 1")
    doc.add_paragraph(
        "The project is executed in phases: kick-off, design, configuration, factory acceptance test, delivery, "
        "site installation, site acceptance test and handover. A project manager is the single point of contact "
        "throughout. Progress is reported every two weeks against the agreed schedule, and risks are reviewed at "
        "each progress meeting. Documents are submitted for review in the agreed format and revision control."
    )
    doc.add_paragraph("Kick-off", style="List Number")
    doc.add_paragraph("Factory acceptance test", style="List Number")
    doc.add_paragraph("Commercial", style="YKG Heading 1")
    doc.add_paragraph("Prices are provided in a separate commercial proposal.")
    doc.add_paragraph("Response to Customer Requirements", style="YKG Heading 1")
    doc.add_paragraph("[Responses are inserted here.]")
    doc.add_paragraph("Standard Module Descriptions", style="YKG Heading 1")
    for name in ("Master Data", "Order Management", "Terminal Operation", "Inventory"):
        doc.add_paragraph(f"{name} Module", style="Heading 2")
        doc.add_paragraph(
            f"The {name} module is part of the standard product. It is configured, not customised, and follows "
            "the terminal's operating procedures. Standard reports and an audit trail are included."
        )
    return _bytes(doc)


def des_blending() -> bytes:
    doc = _base("Calibri")
    _cover(doc, "In-Line Blending Proposal")
    _header_footer(doc, "Blending Proposal")
    doc.add_paragraph("Introduction", style="Heading 1")
    doc.add_paragraph("[Insert an introduction for <<Customer>>.]")
    doc.add_paragraph("Blending Solution", style="Heading 1")
    doc.add_paragraph("Guidance: blend control, optimisation, analysers and integration.")
    doc.add_paragraph("Scope of Supply", style="Heading 1")
    doc.add_paragraph("[List the equipment and services.]")
    doc.add_paragraph("Training", style="Heading 1")
    doc.add_paragraph("[Describe the training courses.]")
    doc.add_paragraph("Warranty and Support", style="Heading 1")
    doc.add_paragraph("[Warranty period and support services.]")
    doc.add_paragraph("Exclusions", style="Heading 1")
    for text in ("Civil and mechanical works.", "Field instruments unless listed.", "Third-party licences."):
        doc.add_paragraph(text, style="List Bullet")
    return _bytes(doc)


def rsbm_a11() -> bytes:
    doc = _base()
    chapter = doc.styles.add_style("Chapter Title", WD_STYLE_TYPE.PARAGRAPH)
    chapter.font.size = Pt(14)
    chapter.font.bold = True
    ppr = chapter.element.get_or_add_pPr()
    lvl = OxmlElement("w:outlineLvl")
    lvl.set(qn("w:val"), "0")
    ppr.append(lvl)
    _cover(doc, "A1.1 Basis and Assumptions")
    _header_footer(doc, "A1.1")
    doc.add_paragraph("1 General", style="Chapter Title")
    doc.add_paragraph(
        "This document states the basis of the proposal and the assumptions made. It forms part of the technical "
        "proposal and must be read together with the system description and the table of compliance. Any item not "
        "explicitly stated as included is excluded. Quantities are based on the documents listed in the tender."
    )
    doc.add_paragraph("2 Basis of Proposal", style="Chapter Title")
    doc.add_paragraph("[List the tender documents and revisions used.]")
    doc.add_paragraph("3 Assumptions", style="Chapter Title")
    doc.add_paragraph("[State the technical assumptions.]")
    doc.add_paragraph("4 Exclusions", style="Chapter Title")
    doc.add_paragraph("Standard exclusions apply as listed in the commercial terms.")
    doc.add_paragraph("5 Table of Compliance", style="Chapter Title")
    doc.add_paragraph("Legend: C = Complies, CC = Complies with clarification, D = Deviation.")
    return _bytes(doc)


def _bytes(doc: DocxDocument) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


SAMPLES = {
    "DES-TMS sample proposal template.docx": des_tms,
    "DES-Blending sample proposal template.docx": des_blending,
    "RSBM A1.1 sample template.docx": rsbm_a11,
}
