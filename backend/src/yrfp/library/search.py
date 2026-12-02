"""Hybrid library search: full-text (Postgres ``simple`` config, works for any language) + vector (bge-m3 cosine),
fused with reciprocal-rank fusion, at most two passages per item.

Every filter that decides *what may be returned* (tenant, domains + SHARED, approval, archived/superseded, proposal
types) is applied in SQL. Python only re-orders rows SQL already allowed (D-004, USER_ROLES_PERMISSIONS §5).
"""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Float, case, exists, func, literal, or_, select
from sqlalchemy.orm import Session

from yrfp.models import LibraryChunk, LibraryItem, LibraryItemProposalType
from yrfp.models.library import EMBED_DIM, Vector

RRF_K = 60
CANDIDATES = 50
_TERM = re.compile(r"[^\W_]{2,}", re.UNICODE)
_STOP = frozenset(
    {"the", "and", "for", "with", "shall", "must", "will", "should", "may", "that", "this", "are", "all", "any", "be"}
    | {"contractor", "bidder", "supplier", "system", "provide", "supply", "from", "into", "each", "such", "other"}
)


@dataclass
class Hit:
    chunk_id: uuid.UUID
    item_id: uuid.UUID
    item_name: str
    page_from: int | None
    page_to: int | None
    heading: str | None
    text: str
    score: float
    business_domain_id: uuid.UUID
    is_shared: bool


def ts_query(query: str) -> str:
    """OR-query of the distinctive words (an AND query is too strict for long requirement texts)."""
    terms = [t.lower() for t in _TERM.findall(query) if t.lower() not in _STOP][:30]
    return " | ".join(dict.fromkeys(terms))


def allowed_chunks(
    *,
    tenant_id: uuid.UUID,
    domain_ids: list[uuid.UUID],
    approved_only: bool,
    proposal_type_ids: list[uuid.UUID] | None,
    exclude_item_ids: list[uuid.UUID] | None = None,
) -> Any:
    """SELECT of the chunk ids the caller may get back (the security filter, entirely in SQL)."""
    conds: list[Any] = [
        LibraryItem.tenant_id == tenant_id,
        LibraryItem.archived_at.is_(None),
        LibraryItem.superseded_by_id.is_(None),
        LibraryItem.index_status == "indexed",
        or_(LibraryChunk.business_domain_id.in_(domain_ids), LibraryChunk.is_shared.is_(True)),
    ]
    if approved_only:
        conds.append(LibraryItem.approval == "approved")
    if proposal_type_ids is not None:
        # Items without a proposal type apply to the whole domain; typed items only to RFPs of those types (D-034).
        typed = select(LibraryItemProposalType.item_id).where(LibraryItemProposalType.item_id == LibraryItem.id)
        matching = typed.where(LibraryItemProposalType.proposal_type_id.in_(proposal_type_ids))
        conds.append(or_(~exists(typed), exists(matching)))
    if exclude_item_ids:
        conds.append(LibraryItem.id.not_in(exclude_item_ids))
    return select(LibraryChunk.id).join(LibraryItem, LibraryItem.id == LibraryChunk.item_id).where(*conds)


def search(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    domain_ids: list[uuid.UUID],
    query: str,
    query_vector: list[float] | None,
    k: int = 5,
    approved_only: bool = True,
    proposal_type_ids: list[uuid.UUID] | None = None,
    exclude_item_ids: list[uuid.UUID] | None = None,
    per_item: int = 2,
) -> list[Hit]:
    if not domain_ids:
        return []
    allowed = allowed_chunks(
        tenant_id=tenant_id,
        domain_ids=domain_ids,
        approved_only=approved_only,
        proposal_type_ids=proposal_type_ids,
        exclude_item_ids=exclude_item_ids,
    )
    ranks: dict[uuid.UUID, float] = {}
    tsq = ts_query(query)
    if tsq:
        q = func.to_tsquery("simple", tsq)
        # D-096: rank by the query words a passage contains, each weighted by its rarity among the passages the
        # caller may see (inverse document frequency), then by frequency. ts_rank_cd alone favours long manual pages
        # that repeat common words ("level", "safety") over the passage that matches the distinctive words.
        terms = [t for t in tsq.split(" | ") if t][:30]
        total = db.execute(select(func.count()).where(LibraryChunk.id.in_(allowed))).scalar_one() or 0
        coverage: Any = literal(0.0)
        for t in terms:
            tq = func.to_tsquery("simple", t)
            df = db.execute(
                select(func.count()).where(LibraryChunk.id.in_(allowed), LibraryChunk.tsv.op("@@")(tq))
            ).scalar_one()
            if df:
                weight = math.log((total + 1) / (df + 0.5))
                coverage = coverage + case((LibraryChunk.tsv.op("@@")(tq), weight), else_=0.0)
        stmt = (
            select(LibraryChunk.id)
            .where(LibraryChunk.id.in_(allowed), LibraryChunk.tsv.op("@@")(q))
            .order_by(coverage.desc(), func.ts_rank_cd(LibraryChunk.tsv, q).desc())
            .limit(CANDIDATES)
        )
        for rank, cid in enumerate(db.execute(stmt).scalars(), start=1):
            ranks[cid] = ranks.get(cid, 0.0) + 1.0 / (RRF_K + rank)
    if query_vector is not None:
        distance = LibraryChunk.embedding.op("<=>", return_type=Float)(literal(query_vector, Vector(EMBED_DIM)))
        stmt = (
            select(LibraryChunk.id)
            .where(LibraryChunk.id.in_(allowed), LibraryChunk.embedding.is_not(None))
            .order_by(distance)
            .limit(CANDIDATES)
        )
        for rank, cid in enumerate(db.execute(stmt).scalars(), start=1):
            ranks[cid] = ranks.get(cid, 0.0) + 1.0 / (RRF_K + rank)
    if not ranks:
        return []
    rows = db.execute(
        select(
            LibraryChunk.id,
            LibraryChunk.item_id,
            LibraryItem.name,
            LibraryChunk.page_from,
            LibraryChunk.page_to,
            LibraryChunk.heading,
            LibraryChunk.text,
            LibraryChunk.business_domain_id,
            LibraryChunk.is_shared,
        )
        .join(LibraryItem, LibraryItem.id == LibraryChunk.item_id)
        .where(LibraryChunk.id.in_(list(ranks)))
    ).all()
    hits = sorted((Hit(*r[:7], ranks[r[0]], r[7], r[8]) for r in rows), key=lambda h: -h.score)
    out: list[Hit] = []
    per: dict[uuid.UUID, int] = {}
    for h in hits:
        if per.get(h.item_id, 0) >= per_item:
            continue
        per[h.item_id] = per.get(h.item_id, 0) + 1
        out.append(h)
        if len(out) >= k:
            break
    return out
