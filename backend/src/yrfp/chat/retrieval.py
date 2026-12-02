"""Chat retrieval (Phase 8, AI_WORKFLOW §8). Everything that decides *what may be returned* is SQL:

* **RFP pages** (``P1``...): full text over ``document_pages`` of *this* RFP only, current files (not removed or
  superseded). Pages are not embedded, so this side is full-text ranked (``ts_rank_cd``).
* **Requirements** (``Q1``...): full text over this RFP's live sections (name + requirement text).
* **Library** (``L1``...): the drafting retrieval (hybrid full text + bge-m3 vectors, RRF): approved, indexed,
  current items of the RFP's domains that the user also belongs to, plus SHARED, filtered by proposal types. If the
  embedder is unavailable, library search falls back to full text only.

Never another RFP, never another domain (tests: ``test_chat.py`` leakage cases).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from yrfp.ai.client import AiClient, AiError, AiUnavailable, EmbedRequest
from yrfp.drafting import service as drafting
from yrfp.library import search as lib_search
from yrfp.models import DocumentPage, Rfp, RfpFile, Section

PAGE_K = 4  # D-090: compact context (fewer tokens; local model reads ~26 tokens/s)
REQ_K = 4
LIB_K = 3
EXCERPT = 1200
_TERM = re.compile(r"[^\W_]{3,}", re.UNICODE)


@dataclass
class Source:
    label: str
    kind: str  # rfp | requirement | library
    text: str
    title: str
    file_id: uuid.UUID | None = None
    page: int | None = None
    section_id: uuid.UUID | None = None
    path: str | None = None
    item_id: uuid.UUID | None = None
    extra: dict[str, str] = field(default_factory=dict)

    def citation(self, paragraph: int) -> dict[str, object]:
        c: dict[str, object] = {"label": self.label, "kind": self.kind, "paragraph": paragraph, "title": self.title}
        if self.kind == "rfp":
            c.update(fileId=str(self.file_id), filename=self.title, page=self.page)
        elif self.kind == "requirement":
            c.update(sectionId=str(self.section_id), path=self.path)
        else:
            c.update(itemId=str(self.item_id), page=self.page)
        c["snippet"] = " ".join(self.text.split())[:300]
        return c


def excerpt(text: str, query: str, width: int = EXCERPT) -> str:
    """The part of a long page where the question's words are densest (D-098): every occurrence of a query word
    (stem) is a hit; the window of ``width`` characters with the most distinct words, then most hits, wins. Pages
    can be whole spreadsheet sheets, so only a window is sent."""
    if len(text) <= width:
        return text
    low = text.lower()
    stems = {t.rstrip(":*") for t in stem_query(query).split(" | ") if t}
    hits = sorted((m.start(), st) for st in stems if st for m in re.finditer(re.escape(st), low))
    if not hits:
        return text[:width]
    best, best_score = 0, (-1, -1)
    for k, (pos, _) in enumerate(hits):
        start = max(0, pos - width // 5)
        inside = [st for p2, st in hits[k:] if p2 < start + width]
        score = (len(set(inside)), len(inside))
        if score > best_score:
            best, best_score = start, score
    return text[best : best + width]


_TOC_LINE = re.compile(r"(\.{4,}|…{2,})\s*\d{1,4}\s*$")


def is_toc_page(text: str) -> bool:
    """A page that is mostly a table of contents (lines ending in dot leaders and a page number)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    toc = sum(1 for ln in lines if _TOC_LINE.search(ln))
    return toc >= 5 and toc >= 0.3 * len(lines)


_QUESTION_WORDS = frozenset(
    {"what", "which", "who", "whom", "when", "where", "why", "how", "is", "are", "does", "do", "did", "can", "should",
     "would", "will", "must", "shall", "there", "required", "require", "requirement", "requirements", "tender"}
)  # fmt: skip


def stem_query(query: str) -> str:
    """OR query of word stems with prefix matching, so "spare" finds "spares" and "modules" finds "module" (the page
    index uses the 'simple' configuration, without stemming)."""
    terms: list[str] = []
    for t in lib_search.ts_query(query).split(" | "):
        t = t.strip()
        if len(t) < 3 or t in _QUESTION_WORDS:
            continue
        for suffix in ("ies", "es", "s", "ing", "ed"):
            if len(t) > 4 + len(suffix) and t.endswith(suffix):
                t = t[: -len(suffix)]
                break
        terms.append(f"{t}:*" if len(t) >= 4 else t)
    return " | ".join(dict.fromkeys(terms))


def rfp_pages(db: Session, rfp_id: uuid.UUID, query: str, k: int = PAGE_K) -> list[Source]:
    tsq = stem_query(query)
    if not tsq:
        return []
    q = func.to_tsquery("simple", tsq)
    rows = db.execute(
        select(DocumentPage.file_id, DocumentPage.page_no, DocumentPage.label, DocumentPage.text, RfpFile.filename)
        .join(RfpFile, RfpFile.id == DocumentPage.file_id)
        .where(
            DocumentPage.rfp_id == rfp_id,
            RfpFile.rfp_id == rfp_id,
            RfpFile.removed_at.is_(None),
            RfpFile.superseded_at.is_(None),
            DocumentPage.tsv.op("@@")(q),
        )
        .order_by(func.ts_rank_cd(DocumentPage.tsv, q).desc(), DocumentPage.page_no)
        .limit(k * 4)
    ).all()
    # Table-of-contents pages list every heading and so match almost any question; real content comes first.
    rows = sorted(rows, key=lambda r: is_toc_page(r[3]))[:k]
    return [
        Source(
            label=f"P{i}",
            kind="rfp",
            text=excerpt(text, query),
            title=filename,
            file_id=file_id,
            page=page_no,
            extra={"pageLabel": label or ""},
        )
        for i, (file_id, page_no, label, text, filename) in enumerate(rows, start=1)
    ]


def requirements(db: Session, rfp_id: uuid.UUID, query: str, k: int = REQ_K) -> list[Source]:
    tsq = lib_search.ts_query(query)
    if not tsq:
        return []
    q = func.to_tsquery("simple", tsq)
    doc = func.to_tsvector("simple", Section.name + " " + func.coalesce(Section.requirement_text, ""))
    rows = db.execute(
        select(Section)
        .where(Section.rfp_id == rfp_id, Section.deleted_at.is_(None), Section.node_kind == "leaf", doc.op("@@")(q))
        .order_by(func.ts_rank_cd(doc, q).desc(), Section.ordinal)
        .limit(k)
    ).scalars()
    out: list[Source] = []
    for i, s in enumerate(rows, start=1):
        level = {"mandatory": "Mandatory", "good_to_have": "Good to have"}.get(s.required_level or "", "Not stated")
        out.append(
            Source(
                label=f"Q{i}",
                kind="requirement",
                text=f"{s.requirement_text or s.name}\n(Required level: {level}; status: {s.status or 'pending'})",
                title=f"{s.path} {s.name}".strip(),
                section_id=s.id,
                path=s.path,
            )
        )
    return out


def library(
    db: Session,
    ai: AiClient,
    *,
    rfp: Rfp,
    principal_domains: frozenset[uuid.UUID],
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    query: str,
    k: int = LIB_K,
) -> list[Source]:
    domains, types = drafting.retrieval_scope(db, principal_domains, rfp)
    if not domains:
        return []
    vec: list[float] | None
    try:
        vec = ai.embed(
            db,
            EmbedRequest(texts=[query[:4000]], purpose="query", tenant_id=tenant_id, user_id=user_id, rfp_id=rfp.id),
        ).vectors[0]
    except (AiError, AiUnavailable):
        vec = None  # full-text only
    hits = lib_search.search(
        db,
        tenant_id=tenant_id,
        domain_ids=domains,
        query=query,
        query_vector=vec,
        k=k,
        approved_only=True,
        proposal_type_ids=types,
    )
    return [
        Source(
            label=f"L{i}",
            kind="library",
            text=h.text,
            title=h.item_name,
            item_id=h.item_id,
            page=h.page_from,
        )
        for i, h in enumerate(hits, start=1)
    ]
