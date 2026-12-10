"""Render a proposal into its Word template (AI_WORKFLOW §9 step 3). Pure function: bytes in, bytes out.

Order of work: strip instruction paragraphs listed in the manifest → remove excluded chapters → fill placeholders
(body, headers, footers, tagged content controls) → insert synthesised text (paragraphs, lists and Markdown tables)
under its chapter heading → insert the response chapter (one heading per requirement, with the template's own heading /
body / list / table styles) at the chapter marked "responses", or append it at the end, unless the template switches
it off → remove review comments → ask Word to refresh the table of contents on opening. Nothing else in the package
is changed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from docx.oxml.ns import qn

from yrfp.export import docx_tools as dt

_BULLET = re.compile("^\\s*[-*\N{BULLET}\N{BLACK SMALL SQUARE}\N{EN DASH}]\\s+(.*)$")
_MD_BOLD = re.compile(r"\*\*(.+?)\*\*")
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
MAX_TABLE_COLUMNS = 8


class RenderError(ValueError):
    pass


@dataclass
class ManifestSection:
    ordinal: int
    heading_text: str
    fill_mode: str
    is_excluded: bool


@dataclass
class RequirementItem:
    path: str
    number: str | None
    name: str
    depth: int
    is_group: bool
    requirement_text: str = ""
    response: str | None = None
    code_label: str | None = None
    remark: str | None = None


@dataclass
class RenderInput:
    template: bytes
    sections: list[ManifestSection]
    placeholders: dict[str, str | None]
    boilerplate: list[str]
    styles: dict[str, Any]
    requirements: list[RequirementItem]
    synthesised: dict[int, list[str]] = field(default_factory=dict)
    chapter_title: str = "Response to Customer Requirements"
    include_responses: bool = True  # False = no requirement-by-requirement chapter at all
    include_requirement_text: bool = True
    include_compliance: bool = False
    update_fields: bool = True
    depth: int = 1  # manifest depth the template was analysed with
    title: str | None = None
    author: str | None = None


@dataclass
class RenderResult:
    data: bytes
    stats: dict[str, Any]


def _norm(text: str) -> str:
    return " ".join(text.split())


def _heading_style(styles: dict[str, Any], level: int) -> str | None:
    return (styles.get("headings") or {}).get(str(level))


def _table_rows(lines: list[str]) -> list[list[str]]:
    """Markdown table lines → rows of cell text (rule lines dropped, rows padded to one width)."""
    rows = []
    for line in lines:
        if _TABLE_RULE.match(line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows.append(cells[:MAX_TABLE_COLUMNS])
    width = max((len(r) for r in rows), default=0)
    return [r + [""] * (width - len(r)) for r in rows]


def _text_paragraphs(text: str, styles: dict[str, Any]) -> list[Any]:
    """Answer / chapter text → paragraphs; "- item" lines become list paragraphs in the template's list style and
    Markdown tables ("| a | b |" lines, header first) become tables in the template's table style."""
    body = styles.get("body")
    bullet = styles.get("bullet")
    numbered = bool(styles.get("bulletNumbered"))
    out: list[Any] = []
    table: list[str] = []

    def flush_table() -> None:
        rows = _table_rows(table)
        table.clear()
        if len(rows) >= 2 and len(rows[0]) >= 2:
            out.append(dt.make_table(rows, styles.get("table")))
            out.append(dt.make_paragraph("", body))  # Word needs a paragraph after a table
        else:  # a lone "| ... |" line is kept as text
            out.extend(dt.make_paragraph(" | ".join(c for c in r if c), body) for r in rows)

    for raw in text.replace("\r\n", "\n").split("\n"):
        line = _MD_BOLD.sub(r"\1", raw).rstrip()
        if _TABLE_ROW.match(line):
            table.append(line)
            continue
        if table:
            flush_table()
        if not line.strip():
            continue
        m = _BULLET.match(line)
        if m and bullet:
            out.append(dt.make_paragraph(m.group(1) if numbered else f"• {m.group(1)}", bullet))
        else:
            out.append(dt.make_paragraph(line.strip(), body))
    if table:
        flush_table()
    return out


def _heading(text: str, level: int, styles: dict[str, Any], *, page_break: bool = False) -> Any:
    sid = _heading_style(styles, level)
    if sid:
        return dt.make_paragraph(text, sid, page_break_before=page_break)
    return dt.make_paragraph(text, styles.get("body"), bold=True, page_break_before=page_break)


def response_chapter(inp: RenderInput, level: int, *, with_title: bool, page_break: bool) -> tuple[list[Any], int]:
    """Elements of the response chapter and the number of requirements written."""
    styles = inp.styles
    els: list[Any] = []
    if with_title:
        els.append(_heading(inp.chapter_title, level, styles, page_break=page_break))
    count = 0
    for r in inp.requirements:
        lvl = min(level + 1 + r.depth, level + 4)
        title = " ".join(x for x in (r.number or r.path, r.name) if x).strip()
        if r.is_group:
            els.append(_heading(title, lvl, styles))
            continue
        count += 1
        els.append(_heading(title, lvl, styles))
        if inp.include_requirement_text and r.requirement_text.strip():
            els.append(dt.make_paragraph(_norm(r.requirement_text), styles.get("body"), italic=True,
                                         prefix_bold="Requirement: "))  # fmt: skip
        if inp.include_compliance and r.code_label:
            label = r.code_label + (f" — {r.remark}" if r.remark else "")
            els.append(dt.make_paragraph(label, styles.get("body"), prefix_bold="Compliance: "))
        if r.response and r.response.strip():
            els.extend(_text_paragraphs(r.response, styles))
        else:
            els.append(dt.make_paragraph("[No response provided]", styles.get("body"), italic=True))
    if inp.include_compliance:
        rows = [["Ref.", "Requirement", "Compliance", "Remark"]]
        for r in inp.requirements:
            if not r.is_group:
                rows.append([r.number or r.path, r.name, r.code_label or "", r.remark or ""])
        if len(rows) > 1:
            els.append(_heading("Compliance summary", min(level + 1, level + 4), styles))
            els.append(dt.make_table(rows, styles.get("table")))
            els.append(dt.make_paragraph("", styles.get("body")))  # Word needs a paragraph after a table
    return els, count


def _strip_boilerplate(doc: Any, texts: set[str]) -> int:
    if not texts:
        return 0
    removed = 0
    for p in list(doc.element.body.iter(qn("w:p"))):
        if _norm(dt.para_text(p))[:500] not in texts:
            continue
        parent = p.getparent()
        if parent is None:
            continue
        if parent.tag == qn("w:tc") and len(parent.findall(qn("w:p"))) == 1:
            for child in list(p):
                if child.tag != qn("w:pPr"):
                    p.remove(child)
        elif parent.tag == qn("w:body"):
            dt.remove_block(p)
        else:
            parent.remove(p)
        removed += 1
    return removed


def render(inp: RenderInput) -> RenderResult:
    doc = dt.load(inp.template)
    styles_info = dt.style_info(doc)
    ranges = dt.top_sections(doc, styles_info, inp.depth)
    by_ordinal = {s.ordinal: s for s in inp.sections}
    for k, rng in enumerate(ranges, start=1):
        sec = by_ordinal.get(k)
        if sec is not None and _norm(sec.heading_text)[:500] != _norm(rng.heading.text)[:500]:
            raise RenderError(
                f"The template no longer matches its manifest (chapter {k}: {rng.heading.text!r}). Analyse it again."
            )
    blocks = dt.body_blocks(doc)
    # Element references before anything moves: heading element and block list per chapter.
    chapter_els = {k: (blocks[r.start], blocks[r.start : r.end_all]) for k, r in enumerate(ranges, start=1)}
    levels = {k: r.heading.level for k, r in enumerate(ranges, start=1)}

    # Strip before filling placeholders: instruction texts are matched as they are written in the template.
    stripped = _strip_boilerplate(doc, {_norm(t)[:500] for t in inp.boilerplate})

    excluded = 0
    for k, sec in by_ordinal.items():
        if sec.is_excluded and k in chapter_els:
            for el in chapter_els[k][1]:
                if el.getparent() is not None:
                    dt.remove_block(el)
            excluded += 1

    filled, unresolved = dt.fill_placeholders(doc, inp.placeholders)

    synthesised = 0
    for k, paras in inp.synthesised.items():
        sec = by_ordinal.get(k)
        if sec is None or sec.is_excluded or k not in chapter_els or not paras:
            continue
        heading_el = chapter_els[k][0]
        if heading_el.getparent() is None:  # inside an excluded parent chapter
            continue
        new = []
        for text in paras:
            new.extend(_text_paragraphs(text, inp.styles))
        dt.insert_after(heading_el, new)
        synthesised += 1

    target = next(
        (s for s in inp.sections if s.fill_mode == "responses" and not s.is_excluded and s.ordinal in chapter_els),
        None,
    )
    if not inp.include_responses:
        count, placement = 0, "not included"
    elif target is not None:
        level = levels[target.ordinal]
        els, count = response_chapter(inp, level, with_title=False, page_break=False)
        dt.insert_after(chapter_els[target.ordinal][0], els)
        placement = f"chapter {target.ordinal}: {target.heading_text}"
    else:
        level = int(inp.styles.get("topLevel") or 1)
        els, count = response_chapter(inp, level, with_title=True, page_break=True)
        dt.append_to_body(doc, els)
        placement = "appended at the end"

    comments = dt.strip_comments(doc)
    if inp.update_fields:
        dt.set_update_fields(doc)
    core = doc.core_properties
    if inp.title:
        core.title = inp.title[:250]
    if inp.author:
        core.last_modified_by = inp.author[:250]
    core.modified = datetime.now().astimezone()
    core.comments = ""
    data = dt.save(doc)
    stats = {
        "placeholdersFilled": filled,
        "unresolvedPlaceholders": sorted(unresolved),
        "boilerplateStripped": stripped,
        "commentsRemoved": comments,
        "sectionsExcluded": excluded,
        "sectionsSynthesised": synthesised,
        "requirements": count,
        "responseChapter": placement,
    }
    return RenderResult(data=data, stats=stats)
