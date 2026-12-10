"""DOCX rendering of a master-TOC proposal (Phase 12, rule 6): internal draft and customer export.

Both outputs start from the client's own templates (assets/<catalogue>/): the internal draft from the final template
(grey guidance, purple engineering boxes, amber review notes, master codes, AI notes, 'how to fill' rows), the
customer export from the customer-view template (none of those). The renderer:

* keeps only the outline's included sections, in the outline's order, renumbered (numbering closes up);
* inserts sections the template does not carry (e.g. 4.2.1, buyer chapters) with the same heading styles;
* fills every table whose columns it recognises (clause answers, compliance statement, deviation list, adjacent
  scope, reference documents, TQ register) and keeps the template's empty format rows where it has no data
  (rule 3: the format is always there; names, prices and figures stay blank for the bid team);
* replaces the template's lorem placeholder with the AI draft of the section, or a bracketed placeholder;
* places the architecture drawing in 2.1 (rule 5) and, in the internal draft, where it came from and what to check;
* rebuilds the table of contents and asks Word to refresh it on open.

Pure function: no database, no network.
"""

from __future__ import annotations

import copy
import io
import re
from dataclasses import dataclass, field
from typing import Any

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm

from yrfp.export import docx_tools as dt

NUMBERED = re.compile(r"^\s*((?:\d+(?:\.\d+)*)|(?:App\.\s*[A-Z]))\s+(\S.*)$")
LOREM = re.compile(r"^\s*(Lorem ipsum|Duis aute)", re.IGNORECASE)
HEADING_STYLES = {"Heading1": 1, "Heading2": 2, "Heading3": 3}
GUIDANCE_FILL = "F2F2F2"
ENGINEERING_FILL = "F2EAF8"
REVIEW_FILL = "FFF2CC"
GREY = "8C8C8C"
TAG = re.compile(r"\s*\[(standard\s*·[^\]]*|new standard text, to approve)\]")
INTERNAL_PREFIXES = ("Guidance", "Engineering input:", "AI draft:", "Review note:", "Yellow row:")
CODE_COLUMNS = ("E", "C", "CC", "V", "A", "N", "na")
ROUTING = {"X1": "Safety systems team", "X2": "OTS team", "X3": "Instrumentation team", "X4": "LIMS team"}


@dataclass
class RenderInput:
    template: bytes
    variant: str  # internal | customer
    bundle: dict[str, Any]
    drafts: dict[str, list[str]] = field(default_factory=dict)
    subjects: dict[str, str] = field(default_factory=dict)  # master code -> subject
    architecture_image: bytes | None = None
    today: str = ""
    volume: str = "main"  # main | commercial (separate priced volume)


@dataclass
class RenderResult:
    data: bytes
    stats: dict[str, Any]


# ------------------------------------------------------------------------------------------------ xml helpers


def _style(el: Any) -> str | None:
    return dt.paragraph_style_id(el) if el.tag == qn("w:p") else None


def _text(el: Any) -> str:
    return "".join(t.text or "" for t in el.iter(qn("w:t")))


def _fill(el: Any) -> str:
    ppr = el.find(qn("w:pPr"))
    shd = ppr.find(qn("w:shd")) if ppr is not None else None
    return (shd.get(qn("w:fill")) or "").upper() if shd is not None else ""


def _colors(el: Any) -> set[str]:
    return {(c.get(qn("w:val")) or "").upper() for c in el.iter(qn("w:color"))} - {"", "AUTO"}


def _heading(el: Any) -> tuple[int, str, str] | None:
    if el.tag != qn("w:p"):
        return None
    lvl = HEADING_STYLES.get(_style(el) or "")
    if not lvl:
        return None
    m = NUMBERED.match(dt.para_text(el))
    if not m:
        return None
    return lvl, re.sub(r"\s+", " ", m.group(1)).replace("App. ", "App. "), m.group(2).strip()


def _set_para_text(p: Any, text: str, *, keep_color: bool = True) -> None:
    """Replace a paragraph's text, keeping the first run's formatting."""
    runs = p.findall(qn("w:r"))
    for link in p.findall(qn("w:hyperlink")):
        runs += link.findall(qn("w:r"))
    proto = runs[0] if runs else None
    for r in runs:
        r.getparent().remove(r)
    r = copy.deepcopy(proto) if proto is not None else OxmlElement("w:r")
    for child in list(r):
        if child.tag != qn("w:rPr"):
            r.remove(child)
    rpr = r.find(qn("w:rPr"))
    if rpr is not None and not keep_color:
        for c in rpr.findall(qn("w:color")):
            rpr.remove(c)
    lines = text.split("\n")
    for k, line in enumerate(lines):
        if k:
            r.append(OxmlElement("w:br"))
        t = OxmlElement("w:t")
        dt._set_text(t, line)
        r.append(t)
    p.append(r)


def _clone_para(proto: Any, text: str, *, keep_color: bool = True) -> Any:
    p = copy.deepcopy(proto)
    ppr = p.find(qn("w:pPr"))
    if ppr is not None and ppr.find(qn("w:sectPr")) is not None:
        ppr.remove(ppr.find(qn("w:sectPr")))
    for child in list(p):
        if child.tag not in (qn("w:pPr"), qn("w:r")):
            p.remove(child)
    _set_para_text(p, text, keep_color=keep_color)
    return p


def _cell_set(tc: Any, text: str) -> None:
    ps = tc.findall(qn("w:p"))
    if not ps:
        p = OxmlElement("w:p")
        tc.append(p)
        ps = [p]
    for extra in ps[1:]:
        tc.remove(extra)
    _set_para_text(ps[0], text, keep_color=False)


def _rows(tbl: Any) -> list[Any]:
    return list(tbl.findall(qn("w:tr")))


def _cells(tr: Any) -> list[Any]:
    return list(tr.findall(qn("w:tc")))


def _row_fill(tr: Any) -> str:
    shd = tr.find(".//" + qn("w:shd"))
    return (shd.get(qn("w:fill")) or "").upper() if shd is not None else ""


def _header(tbl: Any) -> list[str]:
    rows = _rows(tbl)
    return [re.sub(r"\s+", " ", _text(c)).strip() for c in _cells(rows[0])] if rows else []


# ------------------------------------------------------------------------------------------------ tables


def _column_key(label: str) -> str:
    low = label.lower()
    if label in CODE_COLUMNS:
        return f"code:{label}"
    pairs = (
        ("tender clause", "clause"),
        ("paragraph", "clause"),
        ("criterion", "clause"),
        ("tender chapter", "clause"),
        ("tender reference", "clause"),
        ("tender document", "docpara"),
        ("statement in tender", "text"),
        ("requirement (tender text", "text"),
        ("requirement", "summary"),
        ("query", "text"),
        ("tlsvp response", "response"),
        ("our measure", "response"),
        ("our response", "response"),
        ("buyer's reply", "reply"),
        ("compliance", "compliance"),
        ("clarification", "remark"),
        ("proposal ref", "ref"),
        ("adjacent scope", "scope"),
        ("routed to", "routed"),
        ("tms position", "position"),
        ("deviation / alternative", "remark"),
        ("reason", "reason"),
        ("effect", "impact"),
        ("impact on proposal", "impact"),
        ("document number", "docno"),
        ("title", "title"),
        ("revision", "rev"),
        ("evidence", "evidence"),
        ("no.", "index"),
    )
    for prefix, key in pairs:
        if low.startswith(prefix):
            return key
    return ""


def fill_table(tbl: Any, records: list[dict[str, str]], *, keep_format_row: bool = True) -> int:
    """Replace a template table's example rows with one row per record (header kept, first example row as the
    row prototype). Unknown columns are left blank. Without records the template's format rows stay."""
    rows = _rows(tbl)
    if len(rows) < 2 or not records:
        return 0
    keys = [_column_key(h) for h in _header(tbl)]
    proto_row = next((r for r in rows[1:] if _row_fill(r) not in ("FFFF00", "FFF2CC")), rows[1])
    proto = copy.deepcopy(proto_row)
    for r in rows[1:]:
        tbl.remove(r)
    for rec in records:
        tr = copy.deepcopy(proto)
        for k, tc in zip(keys, _cells(tr), strict=False):
            if k.startswith("code:"):
                _cell_set(tc, "x" if rec.get("compliance") == k[5:] else "")
            else:
                _cell_set(tc, rec.get(k, "") if k else "")
        tbl.append(tr)
    return len(records)


# ------------------------------------------------------------------------------------------------ renderer


class _Doc:
    def __init__(self, inp: RenderInput) -> None:
        self.inp = inp
        self.internal = inp.variant == "internal"
        self.doc = docx.Document(io.BytesIO(inp.template))
        self.b = inp.bundle
        self.reqs = {r["id"]: r for r in self.b["requirements"]}
        self.stats: dict[str, Any] = {"sections": 0, "clauseRows": 0, "drafted": 0, "placeholders": 0}

    # ---- structure
    def split(self) -> tuple[list[Any], dict[str, list[Any]], Any]:
        body = self.doc.element.body
        children = [el for el in body if el.tag != qn("w:sectPr")]
        sect = body.find(qn("w:sectPr"))
        first = next((i for i, el in enumerate(children) if _heading(el)), len(children))
        front = children[:first]
        blocks: dict[str, list[Any]] = {}
        current: list[Any] | None = None
        for el in children[first:]:
            h = _heading(el)
            if h:
                current = [el]
                blocks[h[1]] = current
            elif current is not None:
                current.append(el)
        return front, blocks, sect

    def proto_heading(self, blocks: dict[str, list[Any]], level: int) -> Any:
        for b in blocks.values():
            h = _heading(b[0])
            if h and h[0] == level:
                return b[0]
        return next(iter(blocks.values()))[0]

    def proto_body(self, blocks: dict[str, list[Any]]) -> Any:
        for b in blocks.values():
            for el in b[1:]:
                if el.tag == qn("w:p") and not _style(el) and not _fill(el) and not _colors(el) and dt.para_text(el):
                    return el
        return dt.make_paragraph("")

    # ---- per section
    def section(self, entry: dict[str, Any], block: list[Any] | None, blocks: dict[str, list[Any]]) -> list[Any]:
        number, title = entry["number"], entry["title"]
        if block is None:
            head = _clone_para(self.proto_heading(blocks, min(entry["level"], 3)), f"{number}  {title}")
            body = _clone_para(self.proto_body(blocks), "[To be completed]", keep_color=False)
            block = [head, body]
            if self.internal:
                block.insert(1, self.guidance_note(blocks, entry))
        else:
            block = list(block)
            _set_para_text(block[0], f"{number}  {title}")
            if self.internal:
                g = next((i for i, el in enumerate(block) if el.tag == qn("w:p") and _fill(el) == GUIDANCE_FILL), None)
                note = self.guidance_note(blocks, entry)
                block.insert((g + 1) if g is not None else 1, note)
        self.stats["sections"] += 1
        handler = getattr(self, "sec_" + entry["key"].replace(".", "_").replace(" ", ""), None)
        if handler is not None:
            block = handler(entry, block, blocks)
        block = self.fill_clause_tables(entry, block, blocks)
        block = self.place_draft(entry, block)
        if not self.internal:
            block = self.strip(block)
        return block

    def guidance_note(self, blocks: dict[str, list[Any]], entry: dict[str, Any]) -> Any:
        proto = None
        for b in blocks.values():
            proto = next((el for el in b if el.tag == qn("w:p") and _fill(el) == GUIDANCE_FILL), None)
            if proto is not None:
                break
        owner = entry.get("ownerName") or ", ".join(entry.get("owners") or []) or "unassigned"
        n = len(entry.get("requirementIds") or [])
        text = f"Platform  {entry['reason']}  Owner: {owner}.  Tender clauses answered here: {n}."
        if entry.get("variant"):
            text += f"  Mode {entry['variant']}."
        return _clone_para(proto, text) if proto is not None else dt.make_paragraph(text, italic=True)

    def clause_records(self, entry: dict[str, Any]) -> list[dict[str, str]]:
        out = []
        for rid in entry.get("requirementIds") or []:
            r = self.reqs.get(rid)
            if r is None:
                continue
            text = " ".join((r["text"] or r["name"]).split())
            summary = text if len(text) <= 300 else text[:297] + "..."
            resp = r["response"] or "[to be answered]"
            if self.internal and r["response"] and not r["approved"]:
                resp += "  [not yet approved]"
            out.append(
                {
                    "clause": r["clause"] or r["path"],
                    "summary": summary,
                    "text": summary,
                    "response": resp,
                    "compliance": r["compliance"] or ("[C / CC / V / A / N / na]" if self.internal else ""),
                    "remark": r["remark"] or "",
                    "evidence": "",
                }
            )
        return out

    def fill_clause_tables(self, entry: dict[str, Any], block: list[Any], blocks: dict[str, list[Any]]) -> list[Any]:
        if entry["key"] in ("7", "9", "1.6", "App. D"):
            return block  # own handlers
        records = self.clause_records(entry)
        if not records:
            return block
        tables = [el for el in block if el.tag == qn("w:tbl") and _header(el)]
        target = next(
            (
                t
                for t in tables
                if _column_key(_header(t)[0]) == "clause" and "response" in map(_column_key, _header(t))
            ),
            None,
        )
        if target is None:
            target = next((t for t in tables if _column_key(_header(t)[0]) == "clause"), None)
        if target is not None:
            self.stats["clauseRows"] += fill_table(target, records)
            return block
        # no clause table in the template for this section: add one so every clause is answered by its number
        tbl = self.clause_table_proto(blocks)
        fill_table(tbl, records)
        self.stats["clauseRows"] += len(records)
        return [*block, tbl, dt.make_paragraph("")]

    def clause_table_proto(self, blocks: dict[str, list[Any]]) -> Any:
        for b in blocks.values():
            for el in b:
                if el.tag == qn("w:tbl") and _header(el)[:1] == ["Tender clause"]:
                    return copy.deepcopy(el)
        return dt.make_table(
            [["Tender clause", "Requirement (summary)", "Response", "Compliance"], ["", "", "", ""]], None
        )

    def place_draft(self, entry: dict[str, Any], block: list[Any]) -> list[Any]:
        lorem = [el for el in block if el.tag == qn("w:p") and LOREM.match(dt.para_text(el))]
        paras = [p for p in self.inp.drafts.get(entry["key"], []) if p.strip()]
        if not lorem:
            return block
        anchor = lorem[0]
        if paras:
            new = [_clone_para(anchor, p, keep_color=False) for p in paras]
            self.stats["drafted"] += 1
        else:
            label = (
                "[Draft pending: write this text or export again with AI drafting]"
                if self.internal
                else "[To be completed]"
            )
            new = [_clone_para(anchor, label, keep_color=False)]
            self.stats["placeholders"] += 1
        out: list[Any] = []
        for el in block:
            if el is anchor:
                out += new
            elif el not in lorem:
                out.append(el)
        return out

    def strip(self, block: list[Any]) -> list[Any]:
        """Customer variant: drop every internal element that may remain (defence in depth)."""
        out = []
        for el in block:
            if el.tag == qn("w:p"):
                txt = dt.para_text(el).strip()
                if _fill(el) in (GUIDANCE_FILL, ENGINEERING_FILL, REVIEW_FILL) or txt.startswith(INTERNAL_PREFIXES):
                    continue
                if txt and _colors(el) == {GREY}:
                    continue
                for t in el.iter(qn("w:t")):
                    if t.text and TAG.search(t.text):
                        dt._set_text(t, TAG.sub("", t.text))
            elif el.tag == qn("w:tbl"):
                for tr in _rows(el)[1:]:
                    if _row_fill(tr) == "FFFF00":
                        el.remove(tr)
            out.append(el)
        return out

    def file_title(self, r: dict[str, Any]) -> str:
        return str((self.b.get("files") or {}).get(r.get("fileId") or "", {}).get("title", "Tender"))

    # ---- special sections
    def sec_1_4(self, entry: dict[str, Any], block: list[Any], _b: dict[str, list[Any]]) -> list[Any]:
        texts = [dt.para_text(el).strip() if el.tag == qn("w:p") else "" for el in block]
        a = next((i for i, t in enumerate(texts) if t.startswith("Mode A")), None)
        b = next((i for i, t in enumerate(texts) if t.startswith("Mode B")), None)
        if a is None or b is None:
            return block
        keep = block[:a] + block[a + 1 : b] if entry.get("variant") == "A" else block[:a] + block[b + 1 :]
        if not self.internal:
            keep = [el for el in keep if el.tag != qn("w:p") or not dt.para_text(el).startswith("[Bid team check")]
        return keep

    def sec_1_6(self, entry: dict[str, Any], block: list[Any], _b: dict[str, list[Any]]) -> list[Any]:
        recs = [
            {"docno": f["title"], "title": f["filename"], "rev": "[Rev / date]"}
            for f in sorted(self.b.get("files", {}).values(), key=lambda f: f["filename"].lower())
        ]
        for el in block:
            if el.tag == qn("w:tbl") and _header(el)[:1] == ["Document number"]:
                fill_table(el, recs)
        return block

    def sec_2_1(self, entry: dict[str, Any], block: list[Any], _b: dict[str, list[Any]]) -> list[Any]:
        fig = next(
            (
                el
                for el in block
                if el.tag == qn("w:p") and dt.para_text(el).strip().startswith("[Figure: proposed system")
            ),
            None,
        )
        arch = self.b.get("architecture") or {}
        if fig is None:
            return block
        idx = block.index(fig)
        new: list[Any] = []
        if self.inp.architecture_image:
            par = self.doc.add_paragraph()
            par.add_run().add_picture(io.BytesIO(self.inp.architecture_image), width=Cm(16))
            el = par._p
            el.getparent().remove(el)
            new.append(el)
            new.append(_clone_para(fig, "Figure: Proposed overall system architecture", keep_color=False))
            self.stats["architecture"] = "replaced" if arch.get("replacementKey") else "reused"
        else:
            new.append(fig)
            self.stats["architecture"] = "missing"
        if self.internal:
            src = arch.get("itemName") or "no past drawing selected"
            names = ", ".join(arch.get("flaggedNames") or []) or "none found by OCR"
            status = "reviewed by engineering" if arch.get("reviewed") else "NOT yet reviewed by engineering"
            note = (
                f"Review note: Architecture is a best-effort reuse of the closest past proposal ({src}); "
                f"{'replaced by an engineering drawing; ' if arch.get('replacementKey') else ''}"
                f"other customers' names or site labels detected in the drawing: {names}. Status: {status}."
            )
            proto = next((el for el in block if el.tag == qn("w:p") and _fill(el) == ENGINEERING_FILL), fig)
            new.append(_clone_para(proto, note))
        return block[:idx] + new + block[idx + 1 :]

    def sec_2_7(self, entry: dict[str, Any], block: list[Any], _b: dict[str, list[Any]]) -> list[Any]:
        by_code: dict[str, list[str]] = {}
        for rid in entry.get("requirementIds") or []:
            r = self.reqs.get(rid)
            if r and r.get("code"):
                by_code.setdefault(r["code"].split(".")[0], []).append(r["clause"] or r["path"])
        for el in block:
            if el.tag != qn("w:tbl") or _header(el)[:2] != ["Item", "Tender requirement (ref.)"]:
                continue
            for tr in _rows(el)[1:]:
                cells = _cells(tr)
                m = re.search(r"\(([A-Z]\d+)\)", _text(cells[0]))
                if m and m.group(1) in by_code and len(cells) > 1:
                    _cell_set(cells[1], "See clauses " + ", ".join(by_code[m.group(1)][:12]))
        return block

    def sec_7(self, entry: dict[str, Any], block: list[Any], _b: dict[str, list[Any]]) -> list[Any]:
        leaves_by_file: dict[str | None, list[dict[str, Any]]] = {}
        for r in self.b["requirements"]:
            leaves_by_file.setdefault(r.get("fileId"), []).append(r)
        files = self.b.get("files", {})
        stmt_i = next(
            (i for i, el in enumerate(block) if el.tag == qn("w:p") and dt.para_text(el).startswith("Compliance to:")),
            None,
        )
        tbl_i = next(
            (i for i, el in enumerate(block) if el.tag == qn("w:tbl") and _header(el)[:1] == ["Paragraph"]), None
        )
        if stmt_i is not None and tbl_i is not None and leaves_by_file:
            stmt, tbl = block[stmt_i], block[tbl_i]
            new: list[Any] = []
            for fid, rows in leaves_by_file.items():
                name = files.get(fid or "", {}).get("filename", "Tender document")
                recs = []
                for r in rows:
                    if r["group"]:
                        recs.append(
                            {"clause": r["clause"] or r["path"], "text": r["name"], "remark": "Heading", "ref": ""}
                        )
                    else:
                        recs.append(
                            {
                                "clause": r["clause"] or r["path"],
                                "text": " ".join((r["text"] or r["name"]).split()),
                                "compliance": r["compliance"] or "",
                                "remark": r["remark"] or "",
                                "ref": r.get("answeredIn") or "-",
                            }
                        )
                t = copy.deepcopy(tbl)
                fill_table(t, recs)
                new += [_clone_para(stmt, f"Compliance to: {name}"), t, dt.make_paragraph("")]
            block = block[:stmt_i] + new + block[tbl_i + 1 :]
        # 7.3 deviation list
        devs = [r for r in self.b["requirements"] if not r["group"] and r["compliance"] in ("V", "A")]
        dev_i = next((i for i, el in enumerate(block) if el.tag == qn("w:tbl") and _header(el)[:1] == ["No."]), None)
        if dev_i is not None:
            if devs:
                recs = [
                    {
                        "index": str(i + 1),
                        "docpara": f"{self.file_title(r)} / {r['clause'] or r['path']}",
                        "text": " ".join((r["text"] or r["name"]).split())[:400],
                        "remark": r["remark"] or "",
                        "reason": "[Reason]",
                        "impact": r["impact"] or "[Effect if rejected]",
                    }
                    for i, r in enumerate(devs)
                ]
                fill_table(block[dev_i], recs)
            else:
                intro = block[dev_i - 1] if dev_i > 0 and block[dev_i - 1].tag == qn("w:p") else None
                msg = "No deviations: our offer complies fully with the tender documents."
                if intro is not None and dt.para_text(intro).startswith("Our offer complies"):
                    _set_para_text(intro, msg)
                    block = block[:dev_i] + block[dev_i + 1 :]
                else:
                    block = [*block[:dev_i], _clone_para(self.proto_body({"x": block}), msg), *block[dev_i + 1 :]]
        if self.internal and devs and self.b["rules"].get("deviations_allowed") is False:
            block.append(
                dt.make_paragraph("Review note: the tender forbids deviations, but V / A codes are present.", bold=True)
            )
        return block

    def sec_9(self, entry: dict[str, Any], block: list[Any], _b: dict[str, list[Any]]) -> list[Any]:
        recs = []
        for rid in entry.get("requirementIds") or []:
            r = self.reqs.get(rid)
            if r is None:
                continue
            code = (r.get("code") or "").split(".")[0]
            recs.append(
                {
                    "clause": r["clause"] or r["path"],
                    "scope": self.inp.subjects.get(code, code),
                    "routed": ROUTING.get(code, "Proposal manager"),
                    "position": "[TMS position, e.g. interface only]",
                }
            )
        for el in block:
            if el.tag == qn("w:tbl") and _header(el)[:1] == ["Tender chapter / clause"]:
                fill_table(el, recs)
        return block

    def sec_AppD(self, entry: dict[str, Any], block: list[Any], _b: dict[str, list[Any]]) -> list[Any]:
        recs = []
        for i, rid in enumerate(entry.get("requirementIds") or []):
            r = self.reqs.get(rid)
            if r is None:
                continue
            recs.append(
                {
                    "index": str(i + 1),
                    "clause": r["clause"] or r["path"],
                    "text": " ".join((r["text"] or r["name"]).split())[:400],
                    "reply": r["response"] or "",
                    "impact": "",
                }
            )
        for el in block:
            if el.tag == qn("w:tbl") and _header(el)[:1] == ["No."]:
                fill_table(el, recs)
        return block

    # ---- whole document
    def front(self, front: list[Any], blocks: dict[str, list[Any]], entries: list[dict[str, Any]]) -> list[Any]:
        out: list[Any] = []
        skipping = False
        for el in front:
            if el.tag == qn("w:p") and _style(el) == "Heading1":
                skipping = "delete before issue" in dt.para_text(el).lower() and not self.internal
            if not skipping:
                out.append(el)
        toc = next((el for el in out if el.tag == qn("w:sdt") and any(True for _ in el.iter(qn("w:instrText")))), None)
        if toc is not None:
            self.rebuild_toc(toc, entries)
        refs = self.b.get("crossRefs") or []
        if refs and (self.b["rules"].get("buyer_structure") or self.internal):
            head = _clone_para(self.proto_heading(blocks, 1), "Cross-reference to the tender's required content")
            ppr = head.find(qn("w:pPr"))
            if ppr is not None and ppr.find(qn("w:numPr")) is not None:
                ppr.remove(ppr.find(qn("w:numPr")))
            tbl = dt.make_table(
                [["Tender clause", "Required content", "Answered in section"]]
                + [[r["clause"], r["name"], r.get("number") or "[to be placed]"] for r in refs],
                None,
            )
            out += [head, tbl, dt.make_paragraph("")]
        return out

    def rebuild_toc(self, sdt: Any, entries: list[dict[str, Any]]) -> None:
        content = sdt.find(qn("w:sdtContent"))
        if content is None:
            return
        instr = next(
            (t.text for t in content.iter(qn("w:instrText")) if t.text and "TOC" in t.text), 'TOC \\o "1-3" \\h \\z \\u'
        )
        for child in list(content):
            content.remove(child)
        visible = [e for e in entries if e["level"] <= 2]

        def para(e: dict[str, Any] | None) -> Any:
            p = OxmlElement("w:p")
            ppr = OxmlElement("w:pPr")
            ps = OxmlElement("w:pStyle")
            ps.set(qn("w:val"), f"TOC{min(e['level'], 3) if e else 1}")
            ppr.append(ps)
            p.append(ppr)
            if e is not None:
                r = OxmlElement("w:r")
                t = OxmlElement("w:t")
                dt._set_text(t, f"{e['number']}  {e['title']}")
                r.append(t)
                p.append(r)
            return p

        def fld(kind: str) -> Any:
            r = OxmlElement("w:r")
            f = OxmlElement("w:fldChar")
            f.set(qn("w:fldCharType"), kind)
            r.append(f)
            return r

        paras = [para(e) for e in visible] or [para(None)]
        first, last = paras[0], paras[-1]
        r = OxmlElement("w:r")
        it = OxmlElement("w:instrText")
        it.text = f" {instr.strip()} "
        it.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        r.append(it)
        ppr = first.find(qn("w:pPr"))
        ppr.addnext(fld("begin"))
        first.find(qn("w:r")).addprevious(r) if first.find(qn("w:r")) is not None else first.append(r)
        r.addnext(fld("separate"))
        last.append(fld("end"))
        for p in paras:
            content.append(p)

    def placeholders(self) -> None:
        rfp = self.b.get("rfp") or {}
        raw = {
            "[Customer]": rfp.get("customer"),
            "[Project / Terminal name]": rfp.get("title"),
            "[Tender no.]": rfp.get("reference"),
            "[DD Month YYYY]": self.inp.today or None,
        }
        values = {k: str(v) for k, v in raw.items() if v}
        for _, root in dt.all_story_roots(self.doc):
            for p in dt.paragraphs(root):
                ts = dt.own_texts(p)
                full = "".join(t.text or "" for t in ts)
                if not any(k in full for k in values):
                    continue
                for k, v in values.items():
                    full = full.replace(k, v)
                if ts:
                    dt._set_text(ts[0], full)
                    for t in ts[1:]:
                        dt._set_text(t, "")

    def annex(self, blocks: dict[str, list[Any]]) -> list[Any]:
        if not self.internal:
            return []
        head = _clone_para(
            self.proto_heading(blocks, 1), "Internal annex: requirements held for review (delete before issue)"
        )
        out: list[Any] = [head]
        groups = (
            (
                "Unmapped (U1 / U2): no master section fits; decide the code or raise a query",
                self.b.get("unmapped") or [],
            ),
            ("Answered in a section that is excluded from this proposal", self.b.get("unplaced") or []),
            ("Out of pilot scope (U3)", self.b.get("outOfScope") or []),
        )
        for label, items in groups:
            out.append(dt.make_paragraph(f"{label}: {len(items)}", bold=True))
            if items:
                out.append(
                    dt.make_table(
                        [["Clause", "Requirement", "Code", "Note"]]
                        + [[i["clause"], i["name"], i["code"], i.get("reason") or ""] for i in items],
                        None,
                    )
                )
                out.append(dt.make_paragraph(""))
        return out

    def run(self) -> bytes:
        front, blocks, sect = self.split()
        entries = [e for e in self.b["entries"] if e["included"]]
        if self.inp.volume == "commercial":
            entries = [e for e in entries if e.get("volume") == "commercial"]
        else:
            entries = [e for e in entries if e.get("volume") != "commercial"]
        body = self.doc.element.body
        new_front = self.front(front, blocks, entries)
        out: list[Any] = list(new_front)
        for e in entries:
            out += self.section(e, blocks.get(e["key"]), blocks)
        if self.inp.volume != "commercial" and any(
            x.get("volume") == "commercial" and x["included"] for x in self.b["entries"]
        ):
            out.append(
                dt.make_paragraph(
                    "Commercial: the priced commercial proposal is submitted as a separate volume.", italic=True
                )
            )
        out += self.annex(blocks)
        for el in list(body):
            if el is not sect:
                body.remove(el)
        for el in out:
            if sect is not None:
                sect.addprevious(el)
            else:
                body.append(el)
        self.placeholders()
        dt.strip_comments(self.doc)
        dt.set_update_fields(self.doc)
        return dt.save(self.doc)


def render(inp: RenderInput) -> RenderResult:
    d = _Doc(inp)
    data = d.run()
    return RenderResult(data=data, stats=d.stats)


# ------------------------------------------------------------------------------------------------ checks


def internal_leaks(data: bytes) -> list[str]:
    """Internal content that must never be in a customer export (used by tests and the worker as a last check)."""
    doc = docx.Document(io.BytesIO(data))
    leaks = []
    for p in doc.element.body.iter(qn("w:p")):
        txt = dt.para_text(p).strip()
        if not txt:
            continue
        if (
            txt.startswith(INTERNAL_PREFIXES)
            or "delete before issue" in txt.lower()
            or LOREM.match(txt)
            or _fill(p) in (GUIDANCE_FILL, ENGINEERING_FILL, REVIEW_FILL)
            or TAG.search(txt)
            or re.search(r"\bMaster codes?:", txt)
        ):
            leaks.append(txt[:80])
    return leaks
