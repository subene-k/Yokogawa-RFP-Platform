"""Compliance table in the client's template format (Phase 12, rule 4).

Built from the client's 'DES TMS - Compliance Table Template.xlsx' (assets/): one 'Compliance' sheet per tender
document (every paragraph in the tender's order, headings included and marked 'Heading'), the seven tick columns
E / C / CC / V / A / N / na with exactly one 'x' per clause, the buyer-facing clarification, the proposal section that
answers the clause, the template's Check formula, the grey INTERNAL columns (master ID, owner, internal note), the
Summary sheet with counts and the deviation flag, and the Deviation List built from the V / A rows. When the tender
forbids deviations the Summary says so and the Deviation List reads 'No deviations'.

Customer variant: the INTERNAL columns and the Read me sheet are removed (template rule 4).

Note: the template's Summary flag formula added the A and N columns (F+G); the platform writes V + A (E+F).
"""

from __future__ import annotations

import copy
import io
import re
from typing import Any

import openpyxl
from openpyxl.formatting.rule import Rule
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

CODES = ("E", "C", "CC", "V", "A", "N", "na")
CODE_COL = {c: 3 + i for i, c in enumerate(CODES)}  # C..I
FIRST = 7
TEMPLATE_SHEET = "Compliance - Doc 1"


def _sheet_name(title: str, used: set[str]) -> str:
    base = re.sub(r"[\[\]\*\?/\\:]", " ", title).strip()[:28] or "Document"
    name, n = base, 2
    while name.lower() in used:
        name = f"{base[:25]} ({n})"
        n += 1
    used.add(name.lower())
    return name


def _copy_rules(src: Worksheet, dst: Worksheet, last: int) -> None:
    for dv in src.data_validations.dataValidation:
        new = DataValidation(type=dv.type, formula1=dv.formula1, allow_blank=dv.allow_blank)
        new.add(f"C{FIRST}:I{last}")
        dst.add_data_validation(new)
    for cf in src.conditional_formatting:
        rng = str(cf.sqref)
        col = rng.split(":")[0].rstrip("0123456789")
        end = rng.split(":")[-1].rstrip("0123456789")
        for rule in cf.rules:
            r: Rule = copy.copy(rule)
            dst.conditional_formatting.add(f"{col}{FIRST}:{end}{last}", r)


def _fill_sheet(ws: Worksheet, doc: dict[str, Any], rows: list[dict[str, Any]], head: dict[str, str]) -> int:
    proto = FIRST + 1  # a clause row of the template keeps the row style
    heading_proto = FIRST
    styles = {
        "clause": [copy.copy(ws.cell(proto, c)._style) for c in range(1, 16)],
        "heading": [copy.copy(ws.cell(heading_proto, c)._style) for c in range(1, 16)],
    }
    for r in range(FIRST, max(ws.max_row, FIRST) + 1):
        for c in range(1, 16):
            ws.cell(r, c).value = None
    ws["A1"] = f"Compliance to: {doc['title']}"
    ws["A2"] = f"Document no.: {doc.get('number') or '[Doc no.]'}   Revision: {doc.get('rev') or '[Rev]'}"
    ws["A3"] = f"Tender no.: {head.get('reference') or '[Tender no.]'}   Project: {head.get('project') or '[Project]'}"
    ws["A4"] = (
        f"Bidder: Yokogawa [entity]   Proposal no.: {head.get('proposal') or '[TLS-YY-NN-NNN]'}   "
        f"Date: {head.get('date') or '[date]'}"
    )
    r = FIRST
    for item in rows:
        kind = "heading" if item["group"] else "clause"
        for c, st in enumerate(styles[kind], start=1):
            ws.cell(r, c)._style = copy.copy(st)
        ws.cell(r, 1).value = item["clause"] or item["path"]
        if item["group"]:
            ws.cell(r, 2).value = item["name"]
            ws.cell(r, 10).value = "Heading"
        else:
            ws.cell(r, 2).value = " ".join((item["text"] or item["name"]).split())
            code = item.get("compliance")
            if code in CODE_COL:
                ws.cell(r, CODE_COL[code]).value = "x"
            ws.cell(r, 10).value = item.get("remark") or None
            ws.cell(r, 11).value = item.get("answeredIn") or "-"
            ws.cell(r, 13).value = item.get("code")
            ws.cell(r, 14).value = item.get("owner")
            if not code:
                ws.cell(r, 15).value = "unanswered: the Check column flags this"
        ws.cell(
            r, 12
        ).value = f'=IF(AND(A{r}="",B{r}=""),"",IF(J{r}="Heading","",IF(COUNTA(C{r}:I{r})=1,"OK","Check")))'
        r += 1
    return r - 1


def build(bundle: dict[str, Any], template: bytes, *, variant: str, head: dict[str, str]) -> bytes:
    wb = openpyxl.load_workbook(io.BytesIO(template))
    src = wb[TEMPLATE_SHEET]
    files = bundle.get("files") or {}
    by_file: dict[str | None, list[dict[str, Any]]] = {}
    for item in bundle["requirements"]:
        by_file.setdefault(item.get("fileId"), []).append(item)
    if not by_file:
        by_file[None] = []
    used = {ws.title.lower() for ws in wb.worksheets if ws.title != TEMPLATE_SHEET}
    sheets: list[tuple[str, int]] = []
    for i, (fid, rows) in enumerate(by_file.items()):
        f = files.get(fid or "", {})
        doc = {"title": f.get("title") or "Tender document", "number": f.get("number"), "rev": f.get("rev")}
        ws = src if i == 0 else wb.copy_worksheet(src)
        ws.title = _sheet_name(f"Compliance - {doc['title']}", used)
        last = max(_fill_sheet(ws, doc, rows, head), FIRST)
        if i > 0:
            _copy_rules(src, ws, last)
        sheets.append((ws.title, last))
    # keep the template's sheet order: Read me, Summary, compliance sheets, Deviation List
    order = [wb["Read me"], wb["Summary"], *[wb[n] for n, _ in sheets], wb["Deviation List"]]
    wb._sheets = order

    # Summary
    sm = wb["Summary"]
    forbids = bundle["rules"].get("deviations_allowed") is False
    sm["B2"] = "No" if forbids else "Yes"
    proto = [copy.copy(sm.cell(5, c)._style) for c in range(1, 11)]
    for r in range(5, sm.max_row + 1):
        for c in range(1, 11):
            sm.cell(r, c).value = None
    for k, (name, last) in enumerate(sheets):
        r = 5 + k
        for c, st in enumerate(proto, start=1):
            sm.cell(r, c)._style = copy.copy(st)
        q = "'" + name.replace("'", "''") + "'"
        sm.cell(r, 1).value = name
        for j, col in enumerate("CDEFGHI"):
            sm.cell(r, 2 + j).value = f'=COUNTIF({q}!{col}{FIRST}:{col}{last},"x")'
        sm.cell(r, 9).value = f'=COUNTIF({q}!L{FIRST}:L{last},"Check")'
        sm.cell(r, 10).value = f'=IF(AND($B$2="No",E{r}+F{r}>0),"REMOVE V/A",IF(I{r}>0,"FILL BLANKS","OK"))'

    # Deviation List
    dl = wb["Deviation List"]
    row_style = [copy.copy(dl.cell(6, c)._style) for c in range(1, 10)]
    dl["A1"] = f"DEVIATION LIST: {head.get('reference') or ''} {head.get('project') or ''}".strip()
    for r in range(6, dl.max_row + 1):
        for c in range(1, 10):
            dl.cell(r, c).value = None
    devs = [i for i in bundle["requirements"] if not i["group"] and i.get("compliance") in ("V", "A")]
    if not devs:
        dl["A6"] = "No deviations." + (" The tender does not allow deviations." if forbids else "")
    for k, item in enumerate(devs):
        r = 6 + k
        for c, st in enumerate(row_style, start=1):
            dl.cell(r, c)._style = copy.copy(st)
        f = files.get(item.get("fileId") or "", {})
        dl.cell(r, 1).value = k + 1
        dl.cell(r, 2).value = f.get("title") or "Tender document"
        dl.cell(r, 3).value = item["clause"] or item["path"]
        dl.cell(r, 4).value = " ".join((item["text"] or item["name"]).split())
        dl.cell(r, 5).value = item.get("remark")
        dl.cell(r, 7).value = item.get("impact")

    if variant == "customer":
        for name, _ in sheets:
            ws = wb[name]
            ws.delete_cols(13, 3)
            ws["M5"] = None
        del wb["Read me"]
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def check(data: bytes) -> dict[str, Any]:
    """Template rules re-checked on the produced workbook (rows without exactly one code, V/A when forbidden)."""
    wb = openpyxl.load_workbook(io.BytesIO(data))
    sm = wb["Summary"]
    forbids = sm["B2"].value == "No"
    bad_rows = 0
    devs = 0
    sheets = 0
    for ws in wb.worksheets:
        if not ws.title.startswith("Compliance"):
            continue
        sheets += 1
        for r in range(FIRST, ws.max_row + 1):
            if ws.cell(r, 1).value in (None, "") and ws.cell(r, 2).value in (None, ""):
                continue
            if ws.cell(r, 10).value == "Heading":
                continue
            ticks = [c for c, col in CODE_COL.items() if ws.cell(r, col).value == "x"]
            if len(ticks) != 1:
                bad_rows += 1
            devs += sum(1 for t in ticks if t in ("V", "A"))
    return {"sheets": sheets, "rowsWithoutOneCode": bad_rows, "deviations": devs, "deviationsForbidden": forbids}
