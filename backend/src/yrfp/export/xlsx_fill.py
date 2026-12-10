"""Fill the customer's own Excel questionnaire / compliance sheet in place (BR-043, Q-24 default).

Requirements extracted from an Excel file point at a sheet (page = n-th **visible** sheet, as parsed). For each such
sheet the response column is found by its header ("Response", "Bidder's reply", "Vendor comments", …); when there is
none, a "Response" column is added after the last used column. The compliance column ("Compliance", "Comply (Y/N)",
"Deviation") gets the compliance code when one is set. Each requirement is matched to its row by clause number
and/or text overlap. Hidden sheets (often left over from other customers) are removed. Everything else — other
columns, formatting, formulas, sign-off blocks — is kept as openpyxl preserves it; images and charts are not kept by
openpyxl, so the export warns when the workbook has them.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any

from yrfp.export.docx_tools import xml_safe

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_RESPONSE_HDR = re.compile(
    r"\b(response|reply|answer|bidder|tenderer|vendor|supplier|contractor|offered|proposed|remarks?|comments?)\b",
    re.I,
)
_COMPLIANCE_HDR = re.compile(r"complian|comply|conform|deviation|\by/n\b|yes/no|accept", re.I)
_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"the", "and", "shall", "be", "of", "to", "a", "in", "for", "with", "is", "are", "or", "on", "by", "all"}


@dataclass
class QuestionItem:
    section_id: str
    number: str | None
    name: str
    requirement_text: str
    sheet_index: int | None  # 1-based among visible sheets (the parser's page number)
    response: str | None
    code: str | None


@dataclass
class FillResult:
    data: bytes
    stats: dict[str, Any] = field(default_factory=dict)


def safe(value: str) -> str:
    value = xml_safe(value)
    return "'" + value if value.startswith(_FORMULA_START) else value


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1}


def _plain(text: str) -> str:
    lines = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.replace("**", "").rstrip()
        if line.strip():
            lines.append(line)
    return "\n".join(lines)


def _header(ws: Any) -> tuple[int, int | None, int | None]:
    """(header row, response column, compliance column) — header = first row in the top 30 with a recognised label."""
    for r in range(1, min(ws.max_row, 30) + 1):
        resp = comp = None
        for c in range(1, ws.max_column + 1):
            v = ws.cell(row=r, column=c).value
            if not isinstance(v, str) or len(v) > 80:
                continue
            if comp is None and _COMPLIANCE_HDR.search(v):
                comp = c
            elif resp is None and _RESPONSE_HDR.search(v):
                resp = c
        if resp or comp:
            return r, resp, comp
    return 0, None, None


def _match_row(ws: Any, start: int, item: QuestionItem, used: set[int]) -> int | None:
    want = _tokens(item.requirement_text or item.name)
    number = (item.number or "").strip().lower().rstrip(".")
    best, best_score = None, 0.0
    for r in range(start, ws.max_row + 1):
        if r in used:
            continue
        cells = [ws.cell(row=r, column=c).value for c in range(1, min(ws.max_column, 40) + 1)]
        texts = [str(v) for v in cells if v is not None]
        if not texts:
            continue
        score = 0.0
        if number and any(t.strip().lower().rstrip(".") == number for t in texts[:4]):
            score += 0.6
        if want:
            have = _tokens(" ".join(texts))
            score += len(want & have) / len(want)
        if score > best_score:
            best, best_score = r, score
    return best if best_score >= 0.6 else None


def fill(data: bytes, items: list[QuestionItem]) -> FillResult:
    from openpyxl import load_workbook
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        has_drawings = any(n.startswith("xl/drawings/") for n in zf.namelist())
    wb = load_workbook(io.BytesIO(data), keep_links=False)
    visible = [ws for ws in wb.worksheets if ws.sheet_state == "visible"]
    hidden = [ws.title for ws in wb.worksheets if ws.sheet_state != "visible"]
    by_sheet: dict[int, list[QuestionItem]] = {}
    unplaced: list[QuestionItem] = []
    for it in items:
        if it.sheet_index and 1 <= it.sheet_index <= len(visible):
            by_sheet.setdefault(it.sheet_index, []).append(it)
        else:
            unplaced.append(it)
    filled = codes = 0
    unmatched: list[dict[str, str]] = []
    columns: dict[str, str] = {}
    for idx, its in by_sheet.items():
        ws = visible[idx - 1]
        hdr, resp_col, comp_col = _header(ws)
        if resp_col is None:
            resp_col = ws.max_column + 1
            ref = ws.cell(row=max(hdr, 1), column=resp_col)
            ref.value = "Response"
            left = ws.cell(row=max(hdr, 1), column=resp_col - 1) if resp_col > 1 else None
            if left is not None and left.has_style:
                ref._style = left._style
            ws.column_dimensions[get_column_letter(resp_col)].width = 60
        columns[ws.title] = get_column_letter(resp_col)
        used: set[int] = set()
        for it in its:
            row = _match_row(ws, max(hdr, 0) + 1, it, used)
            if row is None:
                unmatched.append({"sectionId": it.section_id, "ref": it.number or "", "name": it.name})
                continue
            used.add(row)
            if it.response and it.response.strip():
                cell = ws.cell(row=row, column=resp_col)
                cell.value = safe(_plain(it.response))
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                filled += 1
            if comp_col is not None and it.code:
                ws.cell(row=row, column=comp_col).value = safe(it.code)
                codes += 1
    for title in hidden:
        del wb[title]
    if wb.worksheets and all(ws.sheet_state != "visible" for ws in wb.worksheets):
        wb.worksheets[0].sheet_state = "visible"
    buf = io.BytesIO()
    wb.save(buf)
    warnings = []
    if has_drawings:
        warnings.append("The workbook has images or charts; they are not kept in the filled copy. Check the output.")
    if hidden:
        warnings.append(f"Hidden sheets removed: {', '.join(hidden)}. Formulas that referred to them may show errors.")
    for it in unplaced:
        unmatched.append({"sectionId": it.section_id, "ref": it.number or "", "name": it.name})
    return FillResult(
        data=buf.getvalue(),
        stats={
            "responsesFilled": filled,
            "codesFilled": codes,
            "unmatched": unmatched[:200],
            "unmatchedCount": len(unmatched),
            "hiddenSheetsRemoved": hidden,
            "responseColumns": columns,
            "warnings": warnings,
        },
    )
