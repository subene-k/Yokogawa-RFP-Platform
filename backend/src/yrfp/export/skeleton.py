"""Build export templates from past Yokogawa proposals (D-091), so exports follow the real proposal structure.

* ``from_docx`` — a past proposal in Word (e.g. TLS-20-14-016 BAPCO TMS): the document itself becomes the template, so
  cover page, styles, numbering, headers / footers and the heading tree are Yokogawa's own. Project-specific text is
  removed: under every heading an instruction "[Write ...]" replaces the old content, except in chapters listed as
  standard (kept verbatim, e.g. module descriptions). Commercial chapters and "Internal Use Only" chapters are dropped.
  Customer names, titles and references are replaced by placeholders; the cover revision table is reset to one row
  of placeholders (no names of the people who prepared the old proposal).
* ``from_pdf_toc`` — a past proposal only available as PDF (e.g. AMB-15-13-018 Taneco blending): the chapter tree is
  read from its table of contents and a clean Word master is built with the same chapters.

The result is uploaded like any template and reviewed in the manifest editor (chapter depth 2: every chapter and
sub-chapter can be written from approved answers, training proposals and the content library).
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterable
from typing import Any

from docx import Document
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from docx.shared import Pt

from yrfp.export import docx_tools as dt
from yrfp.export.samples import _field

_INTERNAL = re.compile(r"internal\s+use\s+only", re.I)
_COMMERCIAL = re.compile(r"^\s*(commercial|price|pricing)\b", re.I)
_TOC_LINE = re.compile(r"^\s*(\d+(?:\.\d+){0,3})\.?\s+(.+?)\s*\.{3,}\s*\d+\s*$")
_REV_HEADER = {
    "rev": "<<Revision>>",
    "date": "<<Date>>",
    "prepared": "<<Prepared By>>",
    "checked": "<<Checked By>>",
    "approved": "<<Approved By>>",
    "status": "Issued for proposal",
    "purpose": "Issued for proposal",
    "description": "Issued for proposal",
    "change": "Issued for proposal",
    "page": "All",
    "section": "All",
    "no": "1",
}


def replace_literal(doc: Any, mapping: dict[str, str]) -> int:
    """Replace literal texts everywhere (body, tables, headers, footers), also when Word split them over runs."""
    if not mapping:
        return 0
    rx = re.compile("|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)))
    total = 0
    for _, root in dt.all_story_roots(doc):
        for p in dt.paragraphs(root):
            ts = dt.own_texts(p)
            text = "".join(t.text or "" for t in ts)
            matches = list(rx.finditer(text))
            if not matches:
                continue
            bounds, pos = [], 0
            for t in ts:
                bounds.append((pos, pos + len(t.text or "")))
                pos += len(t.text or "")
            for m in reversed(matches):
                s, e, value = m.start(), m.end(), mapping[m.group(0)]
                first = next(i for i, (a, b) in enumerate(bounds) if a <= s < b)
                last = next(i for i, (a, b) in enumerate(bounds) if a < e <= b)
                a0, al = bounds[first][0], bounds[last][0]
                if first == last:
                    old = ts[first].text or ""
                    dt._set_text(ts[first], old[: s - a0] + value + old[e - a0 :])
                else:
                    dt._set_text(ts[first], (ts[first].text or "")[: s - a0] + value)
                    for i in range(first + 1, last):
                        dt._set_text(ts[i], "")
                    dt._set_text(ts[last], (ts[last].text or "")[e - al :])
                total += 1
    return total


def _cell_text(tc: Any) -> str:
    return " ".join(" ".join(dt.para_text(p).split()) for p in tc.iter(qn("w:p"))).strip()


def _set_cell(tc: Any, value: str) -> None:
    ps = tc.findall(qn("w:p"))
    texts = [t for p in ps for t in dt.own_texts(p)]
    if texts:
        dt._set_text(texts[0], value)
        for t in texts[1:]:
            dt._set_text(t, "")


def reset_revision_tables(blocks: Iterable[Any]) -> int:
    """Cover-page revision tables: keep the header row(s) and one data row, filled with placeholders."""
    done = 0
    for el in blocks:
        if el.tag != qn("w:tbl"):
            continue
        rows = el.findall(qn("w:tr"))
        texts = [[_cell_text(tc).lower() for tc in r.findall(qn("w:tc"))] for r in rows]
        header_idx = [i for i, cells in enumerate(texts) if any(c.startswith("rev") for c in cells)
                      and any("date" in c or "change" in c for c in cells)]  # fmt: skip
        if not header_idx:
            continue
        h = header_idx[0]
        header = texts[h]
        data = [i for i in range(len(rows)) if i not in header_idx and any(texts[i])]
        if not data:
            continue
        keep = min(data, key=lambda i: abs(i - h))  # the row next to the header (history can run bottom-up)
        for i in data:
            if i != keep:
                el.remove(rows[i])
        for col, tc in enumerate(rows[keep].findall(qn("w:tc"))):
            label = header[col] if col < len(header) else ""
            value = next((v for k, v in _REV_HEADER.items() if label.startswith(k) or f" {k}" in f" {label}"), "")
            _set_cell(tc, value)
        done += 1
    return done


def from_docx(
    data: bytes,
    *,
    replacements: dict[str, str],
    keep_chapters: Iterable[str] = (),
    drop_chapters: Iterable[str] = (),
) -> tuple[bytes, dict[str, Any]]:
    doc = dt.load(data)
    styles = dt.style_info(doc)
    hs = dt.headings(doc, styles)
    blocks = dt.body_blocks(doc)
    keep = {k.lower() for k in keep_chapters}
    drop = {d.lower() for d in drop_chapters}
    stats: dict[str, Any] = {"kept": [], "dropped": [], "emptied": 0}
    first = hs[0].index if hs else len(blocks)
    stats["revisionTables"] = reset_revision_tables(blocks[:first])

    def chapter_end(k: int) -> int:
        lvl = hs[k].level
        nxt = next((x.index for x in hs[k + 1 :] if x.level <= lvl), len(blocks))
        return nxt

    keep_ranges: list[tuple[int, int]] = []
    drop_ranges: list[tuple[int, int]] = []
    for k, h in enumerate(hs):
        text = h.text.lower()
        if text in drop or _INTERNAL.search(h.text) or (h.level == hs[0].level and _COMMERCIAL.match(h.text)):
            drop_ranges.append((h.index, chapter_end(k)))
            stats["dropped"].append(h.text)
        elif text in keep:
            keep_ranges.append((h.index, chapter_end(k)))
            stats["kept"].append(h.text)

    def inside(i: int, ranges: list[tuple[int, int]]) -> bool:
        return any(a <= i < b for a, b in ranges)

    heading_at = {h.index: h for h in hs}
    body_style = dt.common_body_style(doc, styles)
    for i in range(len(blocks) - 1, first - 1, -1):  # backwards: indexes stay valid while removing
        el = blocks[i]
        if inside(i, drop_ranges):
            dt.remove_block(el)
            continue
        if i in heading_at or inside(i, keep_ranges):
            continue
        dt.remove_block(el)
    # Instruction under every remaining heading that is not kept verbatim.
    for k, h in enumerate(hs):
        if inside(h.index, drop_ranges) or inside(h.index, keep_ranges):
            continue
        nxt = hs[k + 1] if k + 1 < len(hs) else None
        has_children = nxt is not None and nxt.level > h.level and not inside(nxt.index, drop_ranges)
        if has_children:
            continue  # the sub-chapters carry the content
        blocks[h.index].addnext(dt.make_paragraph(f"[Write the '{h.text}' section for <<Customer>>.]", body_style))
        stats["emptied"] += 1
    stats["replacements"] = replace_literal(doc, replacements)
    dt.strip_comments(doc)
    dt.set_update_fields(doc)
    core = doc.core_properties
    core.title, core.author, core.last_modified_by, core.comments = "Proposal template", "Yokogawa", "Yokogawa", ""
    return dt.save(doc), stats


_SMALL = {"and", "of", "the", "for", "to", "in", "on", "with", "by", "at", "a", "an", "or"}
_ACRONYMS = {
    "DCS",
    "BPC",
    "BRC",
    "PLC",
    "TMS",
    "OPC",
    "HMI",
    "ERP",
    "LIMS",
    "NIR",
    "FTIR",
    "SIS",
    "ESD",
    "UPS",
    "FAT",
    "SAT",
    "API",
    "GUI",
    "SQL",
    "KPI",
    "VP",
    "TAS",
    "OLB",
    "ILB",
    "ASTM",
    "RON",
    "MON",
    "RVP",
    "QA",
    "QC",
    "YRU",
    "YEA",
    "YMA",
    "YIN",
    "YKGW",
}


def _title_case(text: str) -> str:
    words = []
    for k, w in enumerate(text.split()):
        core = w.strip("(),:;")
        if core in _ACRONYMS or any(ch.isdigit() for ch in core):
            words.append(w)
        elif k and core.lower() in _SMALL:
            words.append(w.lower())
        else:
            words.append(w.capitalize())
    return " ".join(words)


def parse_toc(text: str) -> list[tuple[int, str]]:
    """``"2.1 MASTER INFORMATION .......... 8"`` → ``(2, "Master Information")``."""
    out: list[tuple[int, str]] = []
    for line in text.splitlines():
        m = _TOC_LINE.match(line)
        if not m:
            continue
        level = m.group(1).count(".") + 1
        title = " ".join(m.group(2).split())
        if title.isupper():
            title = _title_case(title)
        out.append((level, title))
    return out


def from_pdf_toc(
    pdf: bytes, *, replacements: dict[str, str], document_title: str, max_level: int = 3, toc_pages: int = 8
) -> tuple[bytes, dict[str, Any]]:
    import pypdfium2 as pdfium

    pdfdoc = pdfium.PdfDocument(pdf)
    text = "\n".join(pdfdoc[i].get_textpage().get_text_range() for i in range(min(toc_pages, len(pdfdoc))))
    entries = []
    skip_below: int | None = None
    for lvl, t in parse_toc(text):
        if skip_below is not None and lvl > skip_below:
            continue
        skip_below = lvl if _COMMERCIAL.match(t) or _INTERNAL.search(t) else None
        if skip_below is None and lvl <= max_level:
            entries.append((lvl, t))
    keys = sorted(replacements, key=len, reverse=True)
    rx = re.compile("|".join(re.escape(k) for k in keys), re.I) if keys else None
    lowered = {k.lower(): v for k, v in replacements.items()}

    def repl(s: str) -> str:
        return rx.sub(lambda m: lowered[m.group(0).lower()], s) if rx else s

    doc = Document()
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].font.size = Pt(10)
    doc.add_paragraph(document_title, style="Title")
    doc.add_paragraph("<<Tender Title>>", style="Subtitle")
    cover = ["Customer: <<Customer>>", "Customer RFQ: <<RFQ No>>", "Proposal No.: <<Yokogawa Ref>>",
             "Revision: <<Revision>>", "Date: <<Date>>", "Prepared by: <<Prepared By>>"]  # fmt: skip
    for line in cover:
        doc.add_paragraph(line)
    table = doc.add_table(rows=2, cols=6)
    table.style = doc.styles["Table Grid"]
    for i, h in enumerate(("Rev.", "Date", "Document status", "Prepared by", "Checked by", "Approved by")):
        table.rows[0].cells[i].text = h
    for i, v in enumerate(("<<Revision>>", "<<Date>>", "Issued for proposal", "<<Prepared By>>", "<<Checked By>>",
                           "<<Approved By>>")):  # fmt: skip
        table.rows[1].cells[i].text = v
    doc.add_paragraph("Table of Contents").runs[0].bold = True
    _field(doc.add_paragraph(), 'TOC \\o "1-3" \\h \\z \\u', "Right-click and update the table of contents.")
    doc.add_section(WD_SECTION.NEW_PAGE)
    sect = doc.sections[0]
    sect.header.paragraphs[0].text = "<<Tender Title>> — Proposal No. <<Yokogawa Ref>> Rev. <<Revision>>"
    fp = sect.footer.paragraphs[0]
    fp.add_run("Yokogawa — Confidential — Page ")
    _field(fp, "PAGE", "1")
    for k, (lvl, title) in enumerate(entries):
        doc.add_paragraph(repl(title), style=f"Heading {lvl}")
        nxt = entries[k + 1] if k + 1 < len(entries) else None
        if nxt is None or nxt[0] <= lvl:
            doc.add_paragraph(f"[Write the '{repl(title)}' section for <<Customer>>.]")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue(), {"chapters": len(entries)}
