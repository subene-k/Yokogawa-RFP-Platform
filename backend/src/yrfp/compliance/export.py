"""Compliance matrix export: Table of Compliance + Deviation List, as XLSX or DOCX, in any vocabulary.

Layout follows the Yokogawa house Table of Compliance (legend, then Paragraph | Description | one column per code
marked "Y" | Clarification). Codes are converted to the chosen vocabulary through their canonical status; a code
with no counterpart blocks the export with a clear message (M08 acceptance). Skipped rows are left out.
The optional "Internal review" sheet (AI status, risk, verification) is for the bid team only.
Cell text that a spreadsheet could read as a formula is prefixed with an apostrophe (formula-injection guard).
"""

from __future__ import annotations

import io
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from yrfp.auth.principal import Principal
from yrfp.compliance import service as svc
from yrfp.compliance import vocab as V
from yrfp.compliance.schemas import ComplianceRowOut
from yrfp.core.errors import AppError
from yrfp.models import ComplianceRow, ComplianceVocabulary, Rfp
from yrfp.rfps import access

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: object) -> object:
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


@dataclass
class ExportRow:
    row: ComplianceRowOut
    code: str | None  # in the target vocabulary


@dataclass
class ExportData:
    rfp: Rfp
    vocabulary: ComplianceVocabulary
    rows: list[ExportRow]
    unverified: int


def prepare(db: Session, principal: Principal, rfp_id: uuid.UUID, vocabulary_id: uuid.UUID | None) -> ExportData:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    current = svc.rfp_vocabulary(db, rfp)
    db.commit()
    target = current
    if vocabulary_id is not None and vocabulary_id != current.id:
        options = {o.id: o for o in svc._vocab_options(db, rfp)}
        if vocabulary_id not in options:
            raise AppError("This vocabulary cannot be used for this RFP.", code="invalid_vocabulary")
        target = options[vocabulary_id]
    rows = [r for r in svc.build_rows(db, principal, rfp, svc.requirement_sections(db, rfp.id)) if not r.skipped]
    stored = {
        str(r.section_id): r for r in db.execute(select(ComplianceRow).where(ComplianceRow.rfp_id == rfp.id)).scalars()
    }
    vocabs = {
        v.id: v
        for v in db.execute(
            select(ComplianceVocabulary).where(ComplianceVocabulary.tenant_id == rfp.tenant_id)
        ).scalars()
    }
    out: list[ExportRow] = []
    problems: list[str] = []
    for r in rows:
        code = None
        if r.code:
            src_id = stored[r.section_id].vocabulary_id if r.section_id in stored else None
            src = vocabs.get(src_id) if src_id else current
            code = V.convert(src or current, r.code, target)
            if code is None:
                problems.append(f"{r.number or r.path} ({r.code})")
        out.append(ExportRow(row=r, code=code))
    if problems:
        raise svc.Unprocessable(
            f"{len(problems)} compliance code(s) have no equivalent in {target.name!r}: {', '.join(problems[:5])}"
            f"{' …' if len(problems) > 5 else ''}. Choose another code for these rows or map the code in the "
            "vocabulary.",
            code="unmapped_compliance_codes",
            extra={"rows": problems},
        )
    unverified = sum(1 for e in out if e.code and e.row.verification != "verified")
    return ExportData(rfp=rfp, vocabulary=target, rows=out, unverified=unverified)


def _deviations(data: ExportData) -> list[ExportRow]:
    return [e for e in data.rows if e.code and V.canonical_of(data.vocabulary, e.code) in V.DEVIATION_CANONICAL]


def to_xlsx(data: ExportData, include_internal: bool) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    codes = V.codes(data.vocabulary)
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Table of Compliance"
    bold = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="DDE6F0")
    wrap = Alignment(wrap_text=True, vertical="top")
    ws.append([safe_cell(f"Table of Compliance - {data.rfp.title}")])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([safe_cell(f"Vocabulary: {data.vocabulary.name}")])
    ws.append(["Legend"])
    ws["A3"].font = bold
    for c in codes:
        ws.append([safe_cell(f"{c['code']} : {c.get('label') or c['code']}")])
    ws.append([])
    header = ["Paragraph", "Description", *[c["code"] for c in codes], "Clarification"]
    ws.append(header)
    hrow = ws.max_row
    for cell in ws[hrow]:
        cell.font, cell.fill = bold, head_fill
    for e in data.rows:
        r = e.row
        marks = ["Y" if e.code == c["code"] else "" for c in codes]
        ws.append(
            [safe_cell(r.number or r.path), safe_cell(r.requirement_text or r.name), *marks, safe_cell(r.remark or "")]
        )
        for cell in ws[ws.max_row]:
            cell.alignment = wrap
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 70
    last = chr(ord("A") + len(header) - 1) if len(header) <= 26 else "Z"
    ws.column_dimensions[last].width = 50
    ws.freeze_panes = ws.cell(row=hrow + 1, column=1)

    dv = wb.create_sheet("Deviation List")
    dv.append(
        [
            "Sr.No",
            "Reference Clause",
            "Requirement",
            "Deviation / Clarification",
            "Code",
            "Impact (Cost/Schedule)",
            "Status",
        ]
    )
    for cell in dv[1]:
        cell.font, cell.fill = bold, head_fill
    for i, e in enumerate(_deviations(data), start=1):
        r = e.row
        dv.append(
            [
                i,
                safe_cell(r.number or r.path),
                safe_cell(r.requirement_text or r.name),
                safe_cell(r.remark or ""),
                safe_cell(e.code or ""),
                safe_cell(r.impact or ""),
                "Open",
            ]
        )
        for cell in dv[dv.max_row]:
            cell.alignment = wrap
    for col, width in zip("ABCDEFG", (7, 16, 60, 50, 8, 26, 10), strict=True):
        dv.column_dimensions[col].width = width

    if include_internal:
        it = wb.create_sheet("Internal review")
        it.append(["INTERNAL - remove this sheet before sending to the customer"])
        it["A1"].font = Font(bold=True, color="C00000")
        it.append(
            [
                "Paragraph",
                "Requirement",
                "Level",
                "Answer version",
                "AI status",
                "Risk",
                "AI reason",
                "Suggested fix",
                "Assessment stale",
                "Code",
                "Verification",
                "Verified by",
                "Evidence linked",
                "Evidence required",
            ]
        )
        for cell in it[2]:
            cell.font, cell.fill = bold, head_fill
        for e in data.rows:
            r = e.row
            v = r.verdict
            it.append(
                [
                    safe_cell(r.number or r.path),
                    safe_cell(r.name),
                    r.required_level or "",
                    r.response_version or "",
                    v.ai_status if v else "not assessed",
                    v.risk if v else "",
                    safe_cell(v.reason if v else ""),
                    safe_cell(v.suggested_fix if v else ""),
                    "yes" if v and v.stale else "",
                    safe_cell(e.code or ""),
                    r.verification,
                    safe_cell(r.verified_by.display_name if r.verified_by else ""),
                    r.evidence_count,
                    "yes" if r.evidence_required else "",
                ]
            )
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_docx(data: ExportData) -> bytes:
    from docx import Document
    from docx.shared import Pt

    codes = V.codes(data.vocabulary)
    doc = Document()
    doc.add_heading(f"Table of Compliance - {data.rfp.title}", level=1)
    doc.add_paragraph(f"Vocabulary: {data.vocabulary.name}")
    legend = doc.add_paragraph()
    legend.add_run("Legend: ").bold = True
    legend.add_run("; ".join(f"{c['code']} = {c.get('label') or c['code']}" for c in codes))
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    for cell, text in zip(
        table.rows[0].cells, ("Paragraph", "Description", "Compliance", "Clarification"), strict=True
    ):
        cell.text = text
        for run in cell.paragraphs[0].runs:
            run.bold = True
    for e in data.rows:
        r = e.row
        cells = table.add_row().cells
        cells[0].text = r.number or r.path
        cells[1].text = r.requirement_text or r.name
        cells[2].text = e.code or ""
        cells[3].text = r.remark or ""
    for row in table.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(9)
    devs = _deviations(data)
    doc.add_heading("Deviation List", level=1)
    if not devs:
        doc.add_paragraph("No deviations.")
    else:
        dt = doc.add_table(rows=1, cols=5)
        dt.style = "Table Grid"
        for cell, text in zip(
            dt.rows[0].cells,
            ("Sr.No", "Reference Clause", "Requirement", "Deviation / Clarification", "Impact"),
            strict=True,
        ):
            cell.text = text
        for i, e in enumerate(devs, start=1):
            r = e.row
            cells = dt.add_row().cells
            cells[0].text = str(i)
            cells[1].text = r.number or r.path
            cells[2].text = r.requirement_text or r.name
            cells[3].text = f"{e.code}: {r.remark or ''}".strip()
            cells[4].text = r.impact or ""
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
