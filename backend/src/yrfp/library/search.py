"""Hybrid library search: full-text (Postgres ``simple`` config, works for any language) + vector (bge-m3 cosine),
fused with reciprocal-rank fusion, at most two passages per item.

Every filter that decides *what may be returned* (tenant, domains + SHARED, approval, archived/superseded, proposal
types) is applied in SQL. Python only re-orders rows SQL already allowed (D-004, USER_ROLES_PERMISSIONS §5).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from yrfp.models.library import vector_literal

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
    where = [
        "i.tenant_id = :tenant",
        "i.archived_at IS NULL",
        "i.superseded_by_id IS NULL",
        "i.index_status = 'indexed'",
        "(c.business_domain_id = ANY(:domains) OR c.is_shared)",
    ]
    params: dict[str, object] = {"tenant": tenant_id, "domains": list(domain_ids), "n": CANDIDATES}
    if approved_only:
        where.append("i.approval = 'approved'")
    if proposal_type_ids is not None:
        # Items without a proposal type apply to the whole domain; typed items only to RFPs of those types (D-034).
        where.append(
            "(NOT EXISTS (SELECT 1 FROM library_item_proposal_types t WHERE t.item_id = i.id)"
            " OR EXISTS (SELECT 1 FROM library_item_proposal_types t WHERE t.item_id = i.id"
            " AND t.proposal_type_id = ANY(:types)))"
        )
        params["types"] = list(proposal_type_ids)
    if exclude_item_ids:
        where.append("NOT (i.id = ANY(:exclude))")
        params["exclude"] = list(exclude_item_ids)
    # Only constant SQL fragments are joined here; every value is a bound parameter.
    allowed = "SELECT c.id FROM library_chunks c JOIN library_items i ON i.id = c.item_id WHERE " + " AND ".join(where)  # noqa: S608
    ranks: dict[uuid.UUID, float] = {}
    tsq = ts_query(query)
    if tsq:
        rows = db.execute(
            text(
                "SELECT c.id FROM library_chunks c, to_tsquery('simple', :tsq) q "  # noqa: S608 - fixed SQL, bound values
                f"WHERE c.id IN ({allowed}) AND c.tsv @@ q ORDER BY ts_rank_cd(c.tsv, q) DESC LIMIT :n"
            ),
            {**params, "tsq": tsq},
        ).scalars()
        for rank, cid in enumerate(rows, start=1):
            ranks[cid] = ranks.get(cid, 0.0) + 1.0 / (RRF_K + rank)
    if query_vector is not None:
        rows = db.execute(
            text(
                "SELECT c.id FROM library_chunks c "  # noqa: S608 - fixed SQL, bound values
                f"WHERE c.id IN ({allowed}) AND c.embedding IS NOT NULL "
                "ORDER BY c.embedding <=> CAST(:qv AS vector) LIMIT :n"
            ),
            {**params, "qv": vector_literal(query_vector)},
        ).scalars()
        for rank, cid in enumerate(rows, start=1):
            ranks[cid] = ranks.get(cid, 0.0) + 1.0 / (RRF_K + rank)
    if not ranks:
        return []
    rows2 = db.execute(
        text(
            "SELECT c.id, c.item_id, i.name, c.page_from, c.page_to, c.heading, c.text, c.business_domain_id, "
            "c.is_shared FROM library_chunks c JOIN library_items i ON i.id = c.item_id WHERE c.id = ANY(:ids)"
        ),
        {"ids": list(ranks)},
    ).all()
    hits = sorted(
        (Hit(r[0], r[1], r[2], r[3], r[4], r[5], r[6], ranks[r[0]], r[7], r[8]) for r in rows2),
        key=lambda h: -h.score,
    )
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
