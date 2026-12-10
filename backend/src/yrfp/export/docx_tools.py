"""Low-level WordprocessingML helpers for template analysis and rendering (python-docx + lxml).

Everything here edits the document **in place** so that what is not touched — styles, numbering, headers and
footers, section breaks, images, themes — is carried over unchanged from the template (template fidelity, BR-042).
"""

from __future__ import annotations

import io
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
# Characters XML 1.0 cannot hold (control characters, lone surrogates, U+FFFE / U+FFFF). PDF text extraction leaves
# them in library passages (e.g. U+FFFE for a soft hyphen); AI chapters and answers can copy them into a document.
_XML_INVALID = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")


def xml_safe(text: str) -> str:
    """Drop characters that cannot be stored in a Word / Excel (XML) document."""
    return _XML_INVALID.sub("", text)


# Placeholder syntaxes found in Yokogawa and customer masters: <<Customer>>, «Customer», {{customer}}, [[Customer]].
PLACEHOLDER_RE = re.compile(
    r"<<\s*[^<>\n]{1,80}?\s*>>|«\s*[^«»\n]{1,80}?\s*»|\{\{\s*[^{}\n]{1,80}?\s*\}\}|\[\[\s*[^\[\]\n]{1,80}?\s*\]\]"
)
_INSTRUCTION_START = re.compile(
    r"^\s*(\[\s*(insert|describe|add|provide|enter|list|state|give|include|explain|outline|summari[sz]e|guidance"
    r"|instruction|note|delete|remove|tbd|to be)\b"
    r"|(instructions?|guidance|guide|note to (the )?(author|writer|bid team)|template note|author note"
    r"|delete this|remove this)\s*[^\w\s])",
    re.IGNORECASE,
)
_INSTRUCTION_STYLE = re.compile(r"instruction|guidance|template ?note|author ?note", re.IGNORECASE)
_HEADING_NAME = re.compile(r"^heading\s*([1-9])$", re.IGNORECASE)
# Elements after which <w:updateFields> may not appear in <w:settings> (schema order, ECMA-376 §17.15.1.78).
_SETTINGS_AFTER_UPDATE_FIELDS = (
    "hdrShapeDefaults", "footnotePr", "endnotePr", "compat", "docVars", "rsids", "mathPr", "attachedSchema",
    "themeFontLang", "clrSchemeMapping", "doNotIncludeSubdocsInStats", "doNotAutoCompressPictures", "forceUpgrade",
    "captions", "readModeInkLockDown", "smartTagType", "schemaLibrary", "shapeDefaults", "doNotEmbedSmartTags",
    "decimalSymbol", "listSeparator",
)  # fmt: skip


def load(data: bytes) -> DocxDocument:
    return Document(io.BytesIO(data))


def save(doc: DocxDocument) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def normalise_token(token: str) -> str:
    """``<< Customer  Name >>`` → ``<<Customer Name>>`` (the key used in the manifest)."""
    token = token.strip()
    for open_, close in (("<<", ">>"), ("«", "»"), ("{{", "}}"), ("[[", "]]")):
        if token.startswith(open_) and token.endswith(close):
            inner = " ".join(token[len(open_) : -len(close)].split())
            return f"{open_}{inner}{close}"
    return " ".join(token.split())


def token_label(token: str) -> str:
    return token.strip("<>«»{}[] ").replace("_", " ").strip()


# ---------------------------------------------------------------------------------------------- reading


def _owner_p(el: Any) -> Any:
    node = el.getparent()
    while node is not None and node.tag != qn("w:p"):
        node = node.getparent()
    return node


def own_texts(p: Any) -> list[Any]:
    """The ``w:t`` elements that belong to paragraph ``p`` itself (not to text boxes nested inside it)."""
    return [t for t in p.iter(qn("w:t")) if _owner_p(t) is p]


def para_text(p: Any) -> str:
    return "".join(t.text or "" for t in own_texts(p))


def paragraph_style_id(p: Any) -> str | None:
    ppr = p.find(qn("w:pPr"))
    if ppr is None:
        return None
    ps = ppr.find(qn("w:pStyle"))
    return ps.get(qn("w:val")) if ps is not None else None


def has_sectpr(p: Any) -> bool:
    ppr = p.find(qn("w:pPr"))
    return ppr is not None and ppr.find(qn("w:sectPr")) is not None


def has_drawing(el: Any) -> bool:
    return any(True for _ in el.iter(qn("w:drawing"))) or any(True for _ in el.iter(qn("w:pict")))


@dataclass
class StyleInfo:
    names: dict[str, str]  # style id -> display name
    levels: dict[str, int]  # paragraph style id -> heading level (1-9)
    ids_by_name: dict[str, str]  # lower-case name -> style id


def style_info(doc: DocxDocument) -> StyleInfo:
    """Heading level per paragraph style: outline level in the style or its ``basedOn`` chain, or "heading N"."""
    root = doc.styles.element
    raw: dict[str, tuple[str, int | None, str | None]] = {}
    for st in root.findall(qn("w:style")):
        if st.get(qn("w:type")) != "paragraph":
            continue
        sid = st.get(qn("w:styleId")) or ""
        name_el = st.find(qn("w:name"))
        name = name_el.get(qn("w:val")) if name_el is not None else sid
        lvl = None
        ppr = st.find(qn("w:pPr"))
        if ppr is not None and ppr.find(qn("w:outlineLvl")) is not None:
            v = int(ppr.find(qn("w:outlineLvl")).get(qn("w:val")) or 9)
            lvl = v + 1 if v < 9 else 0
        based = st.find(qn("w:basedOn"))
        raw[sid] = (name or sid, lvl, based.get(qn("w:val")) if based is not None else None)

    def level(sid: str, depth: int = 0) -> int:
        if sid not in raw or depth > 20:
            return 0
        name, lvl, based = raw[sid]
        if name.lower().startswith("toc") or name.lower() in ("title", "subtitle"):
            return 0
        if lvl is not None:
            return lvl
        m = _HEADING_NAME.match(name)
        if m:
            return int(m.group(1))
        return level(based, depth + 1) if based else 0

    levels = {sid: lv for sid in raw if (lv := level(sid)) > 0}
    names = {sid: v[0] for sid, v in raw.items()}
    return StyleInfo(names=names, levels=levels, ids_by_name={v[0].lower(): sid for sid, v in raw.items()})


def heading_level(p: Any, styles: StyleInfo) -> int:
    ppr = p.find(qn("w:pPr"))
    if ppr is not None and ppr.find(qn("w:outlineLvl")) is not None:
        v = int(ppr.find(qn("w:outlineLvl")).get(qn("w:val")) or 9)
        if v < 9:
            return v + 1
    sid = paragraph_style_id(p)
    return styles.levels.get(sid, 0) if sid else 0


def body_blocks(doc: DocxDocument) -> list[Any]:
    """Top-level body children except the final ``w:sectPr``."""
    return [el for el in doc.element.body if el.tag != qn("w:sectPr")]


def all_story_roots(doc: DocxDocument) -> Iterator[tuple[str, Any]]:
    """Body plus every header and footer part (each once)."""
    yield "body", doc.element.body
    seen: set[str] = set()
    for rel in doc.part.rels.values():
        if rel.is_external:
            continue
        part = rel.target_part
        name = str(part.partname)
        if name in seen or not re.match(r"/word/(header|footer)\d*\.xml$", name):
            continue
        seen.add(name)
        yield name, part.element


def paragraphs(root: Any) -> list[Any]:
    return list(root.iter(qn("w:p")))


@dataclass
class Heading:
    index: int  # position in body_blocks
    level: int
    text: str
    style_id: str | None


@dataclass
class SectionRange:
    heading: Heading
    start: int  # body block index of the heading
    end: int  # exclusive: where this unit's own content ends (next chapter unit)
    subheadings: list[Heading] = field(default_factory=list)
    end_all: int = -1  # exclusive: end including deeper chapter units (for removal); -1 = same as end
    parent: str | None = None  # heading text of the enclosing unit (depth > 1)
    has_children: bool = False


def headings(doc: DocxDocument, styles: StyleInfo) -> list[Heading]:
    out = []
    for i, el in enumerate(body_blocks(doc)):
        if el.tag != qn("w:p"):
            continue
        lvl = heading_level(el, styles)
        text = " ".join(para_text(el).split())
        if lvl and text:
            out.append(Heading(index=i, level=lvl, text=text, style_id=paragraph_style_id(el)))
    return out


def top_sections(doc: DocxDocument, styles: StyleInfo, depth: int = 1) -> list[SectionRange]:
    """Manifest units: headings down to ``depth`` levels below the top level (1 = chapters only, 2 = chapters and
    sub-chapters). ``end`` stops at the next unit; ``end_all`` covers the unit's nested units too."""
    hs = headings(doc, styles)
    if not hs:
        return []
    top = min(h.level for h in hs)
    units = [h for h in hs if h.level < top + max(1, depth)]
    n = len(body_blocks(doc))
    out = []
    for k, h in enumerate(units):
        end = units[k + 1].index if k + 1 < len(units) else n
        end_all = next((x.index for x in units[k + 1 :] if x.level <= h.level), n)
        subs = [x for x in hs if h.index < x.index < end]
        parent = next((x.text for x in reversed(units[:k]) if x.level < h.level), None)
        children = any(x.level > h.level for x in units[k + 1 :] if x.index < end_all)
        rng = SectionRange(heading=h, start=h.index, end=end, subheadings=subs, end_all=end_all, parent=parent)
        rng.has_children = children
        out.append(rng)
    return out


def range_text(doc: DocxDocument, rng: SectionRange) -> list[str]:
    """Non-heading paragraph texts of a section (tables flattened)."""
    blocks = body_blocks(doc)[rng.start + 1 : rng.end]
    offsets = [s.index - rng.start - 1 for s in rng.subheadings]
    sub_ids = {id(blocks[k]) for k in offsets if 0 <= k < len(blocks)}
    out = []
    for el in blocks:
        if id(el) in sub_ids:
            continue
        for p in paragraphs(el) if el.tag != qn("w:p") else [el]:
            t = " ".join(para_text(p).split())
            if t:
                out.append(t)
    return out


def is_instruction(p: Any, styles: StyleInfo) -> bool:
    text = para_text(p).strip()
    if not text:
        return False
    sid = paragraph_style_id(p)
    if sid and _INSTRUCTION_STYLE.search(styles.names.get(sid, sid)):
        return True
    # A whole paragraph in square brackets ("[Responses are inserted here.]") is a note to the author.
    return bool(_INSTRUCTION_START.match(text)) or bool(re.fullmatch(r"\[[^\[\]]{10,}\]", text))


def common_body_style(doc: DocxDocument, styles: StyleInfo) -> str | None:
    counts: Counter[str] = Counter()
    for el in body_blocks(doc):
        if el.tag == qn("w:p") and para_text(el).strip() and not heading_level(el, styles):
            sid = paragraph_style_id(el) or ""
            name = styles.names.get(sid, "").lower()
            if not name.startswith("toc") and "list" not in name and "caption" not in name:
                counts[sid] += 1
    if not counts:
        return None
    sid = counts.most_common(1)[0][0]
    return sid or None


def heading_style_ids(doc: DocxDocument, styles: StyleInfo) -> dict[int, str]:
    """Style id actually used for each heading level (most common), falling back to defined styles."""
    used: dict[int, Counter[str]] = {}
    for h in headings(doc, styles):
        if h.style_id:
            used.setdefault(h.level, Counter())[h.style_id] += 1
    out = {lvl: c.most_common(1)[0][0] for lvl, c in used.items()}
    for sid, lvl in styles.levels.items():
        if lvl not in out and _HEADING_NAME.match(styles.names.get(sid, "")):
            out[lvl] = sid
    return out


def placeholder_tokens(doc: DocxDocument) -> Counter[str]:
    counts: Counter[str] = Counter()
    for _, root in all_story_roots(doc):
        for p in paragraphs(root):
            for m in PLACEHOLDER_RE.finditer(para_text(p)):
                counts[normalise_token(m.group(0))] += 1
        for sdt in root.iter(qn("w:sdt")):
            tag = _sdt_tag(sdt)
            if tag:
                counts[f"sdt:{tag}"] += 1
    return counts


def _sdt_tag(sdt: Any) -> str | None:
    pr = sdt.find(qn("w:sdtPr"))
    if pr is None or pr.find(qn("w:docPartObj")) is not None:  # table of contents / building blocks
        return None
    for name in ("w:tag", "w:alias"):
        el = pr.find(qn(name))
        if el is not None and el.get(qn("w:val")):
            return str(el.get(qn("w:val")))[:120]
    return None


# ---------------------------------------------------------------------------------------------- writing


def _set_text(t: Any, value: str) -> None:
    value = xml_safe(value)
    t.text = value
    if value != value.strip() or "  " in value:
        t.set(XML_SPACE, "preserve")


def replace_in_paragraph(p: Any, values: dict[str, str | None]) -> tuple[int, set[str]]:
    """Replace placeholder tokens in a paragraph, also when Word split a token over several runs.

    The replacement takes the formatting of the run where the token starts. Returns (replaced, unresolved tokens).
    """
    ts = own_texts(p)
    if not ts:
        return 0, set()
    text = "".join(t.text or "" for t in ts)
    matches = list(PLACEHOLDER_RE.finditer(text))
    if not matches:
        return 0, set()
    bounds: list[tuple[int, int]] = []
    pos = 0
    for t in ts:
        bounds.append((pos, pos + len(t.text or "")))
        pos += len(t.text or "")
    replaced, unresolved = 0, set()
    for m in reversed(matches):
        key = normalise_token(m.group(0))
        value = values.get(key)
        if value is None:
            unresolved.add(key)
            continue
        value = " ".join(value.split("\n"))
        s, e = m.start(), m.end()
        first = next(i for i, (a, b) in enumerate(bounds) if a <= s < b)
        last = next(i for i, (a, b) in enumerate(bounds) if a < e <= b)
        if first == last:
            a, _ = bounds[first]
            old = ts[first].text or ""
            _set_text(ts[first], old[: s - a] + value + old[e - a :])
        else:
            a0, _ = bounds[first]
            al, _ = bounds[last]
            _set_text(ts[first], (ts[first].text or "")[: s - a0] + value)
            for i in range(first + 1, last):
                _set_text(ts[i], "")
            _set_text(ts[last], (ts[last].text or "")[e - al :])
        replaced += 1
        # Recompute bounds for earlier matches (only texts at or after `first` changed; earlier offsets are stable).
    return replaced, unresolved


def fill_placeholders(doc: DocxDocument, values: dict[str, str | None]) -> tuple[int, set[str]]:
    total, unresolved = 0, set()
    for _, root in all_story_roots(doc):
        for p in paragraphs(root):
            n, u = replace_in_paragraph(p, values)
            total += n
            unresolved |= u
        for sdt in list(root.iter(qn("w:sdt"))):
            tag = _sdt_tag(sdt)
            if not tag:
                continue
            key = f"sdt:{tag}"
            if key not in values:
                continue
            value = values[key]
            if value is None:
                unresolved.add(key)
                continue
            content = sdt.find(qn("w:sdtContent"))
            texts = list(content.iter(qn("w:t"))) if content is not None else []
            if texts:
                _set_text(texts[0], value)
                for t in texts[1:]:
                    _set_text(t, "")
                pr = sdt.find(qn("w:sdtPr"))
                flag = pr.find(qn("w:showingPlcHdr")) if pr is not None else None
                if flag is not None:
                    pr.remove(flag)
                total += 1
    return total, unresolved


def remove_block(el: Any) -> None:
    """Remove a body block; a paragraph that carries a section break keeps the break (runs are removed)."""
    if el.tag == qn("w:p") and has_sectpr(el):
        for child in list(el):
            if child.tag != qn("w:pPr"):
                el.remove(child)
        return
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def make_paragraph(
    text: str = "",
    style_id: str | None = None,
    *,
    bold: bool = False,
    italic: bool = False,
    page_break_before: bool = False,
    prefix_bold: str | None = None,
) -> Any:
    p = OxmlElement("w:p")
    if style_id or page_break_before:
        ppr = _sub(p, "w:pPr")
        if style_id:
            _sub(ppr, "w:pStyle").set(qn("w:val"), style_id)
        if page_break_before:
            _sub(ppr, "w:pageBreakBefore")
    if prefix_bold:
        _run(p, prefix_bold, bold=True, italic=italic)
    if text or not prefix_bold:
        _run(p, text, bold=bold, italic=italic)
    return p


def _sub(parent: Any, tag: str) -> Any:
    el = OxmlElement(tag)
    parent.append(el)
    return el


def _run(p: Any, text: str, *, bold: bool = False, italic: bool = False) -> None:
    r = _sub(p, "w:r")
    if bold or italic:
        rpr = _sub(r, "w:rPr")
        if bold:
            _sub(rpr, "w:b")
        if italic:
            _sub(rpr, "w:i")
    lines = text.split("\n")
    for k, line in enumerate(lines):
        if k:
            _sub(r, "w:br")
        _set_text(_sub(r, "w:t"), line)


def make_table(rows: list[list[str]], style_id: str | None, header: bool = True) -> Any:
    tbl = OxmlElement("w:tbl")
    tpr = _sub(tbl, "w:tblPr")  # children in schema order: tblStyle, tblW, tblBorders
    if style_id:
        _sub(tpr, "w:tblStyle").set(qn("w:val"), style_id)
    w = _sub(tpr, "w:tblW")
    w.set(qn("w:w"), "5000")
    w.set(qn("w:type"), "pct")
    if not style_id:
        borders = _sub(tpr, "w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            b = _sub(borders, f"w:{side}")
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), "4")
            b.set(qn("w:color"), "808080")
    grid = _sub(tbl, "w:tblGrid")
    for _ in rows[0] if rows else []:
        _sub(grid, "w:gridCol")
    for i, row in enumerate(rows):
        tr = _sub(tbl, "w:tr")
        if i == 0 and header:
            trpr = _sub(tr, "w:trPr")
            _sub(trpr, "w:tblHeader")
        for cell in row:
            tc = _sub(tr, "w:tc")
            tc.append(make_paragraph(cell, None, bold=(i == 0 and header)))
    return tbl


def insert_after(anchor: Any, elements: Iterable[Any]) -> Any:
    """Insert elements after ``anchor`` in order; returns the last inserted element (or the anchor)."""
    last = anchor
    for el in elements:
        last.addnext(el)
        last = el
    return last


def append_to_body(doc: DocxDocument, elements: Iterable[Any]) -> None:
    body = doc.element.body
    sect = body.find(qn("w:sectPr"))
    for el in elements:
        if sect is not None:
            sect.addprevious(el)
        else:
            body.append(el)


def strip_comments(doc: DocxDocument) -> int:
    """Remove review comments (anchors and the comments part content): they are internal notes."""
    removed = 0
    for _, root in all_story_roots(doc):
        for tag in ("w:commentRangeStart", "w:commentRangeEnd"):
            for el in list(root.iter(qn(tag))):
                el.getparent().remove(el)
        for ref in list(root.iter(qn("w:commentReference"))):
            run = ref.getparent()
            if run is not None and run.getparent() is not None:
                run.getparent().remove(run)
                removed += 1
    for rel in doc.part.rels.values():
        if rel.is_external or not str(rel.target_part.partname).startswith("/word/comments"):
            continue
        part = rel.target_part
        element = getattr(part, "element", None)
        if element is None:
            element = getattr(part, "_element", None)
        if element is not None:
            for child in list(element):
                element.remove(child)
        else:
            root = etree.fromstring(part.blob)
            for child in list(root):
                root.remove(child)
            part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    return removed


def set_update_fields(doc: DocxDocument) -> None:
    """Ask Word to refresh the table of contents and other fields when the document is opened."""
    settings = doc.settings.element
    existing = settings.find(qn("w:updateFields"))
    if existing is not None:
        existing.set(qn("w:val"), "true")
        return
    el = OxmlElement("w:updateFields")
    el.set(qn("w:val"), "true")
    for child in settings:
        local = etree.QName(child).localname
        if local in _SETTINGS_AFTER_UPDATE_FIELDS:
            child.addprevious(el)
            return
    settings.append(el)


def outline(data: bytes, limit: int = 400) -> list[dict[str, Any]]:
    """A light preview: headings and paragraph texts of the body in order (tables as one line per row)."""
    doc = load(data)
    styles = style_info(doc)
    out: list[dict[str, Any]] = []
    for el in body_blocks(doc):
        if len(out) >= limit:
            break
        if el.tag == qn("w:p"):
            text = " ".join(para_text(el).split())
            if not text:
                continue
            lvl = heading_level(el, styles)
            sid = paragraph_style_id(el)
            name = styles.names.get(sid or "", "") if sid else ""
            if name.lower().startswith("toc"):
                continue
            out.append({"type": "heading" if lvl else "p", "level": lvl or None, "text": text[:1000]})
        elif el.tag == qn("w:tbl"):
            rows = []
            for tr in el.findall(qn("w:tr"))[:30]:
                cells = [
                    " ".join(para_text(p).strip() for p in tc.iter(qn("w:p"))).strip() for tc in tr.findall(qn("w:tc"))
                ]
                rows.append([c[:300] for c in cells])
            out.append({"type": "table", "level": None, "rows": rows})
    return out
