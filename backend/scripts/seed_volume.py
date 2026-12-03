"""Dev-only: seed a production-like VOLUME of fictional records for performance checks (Phase 11), or archive it.

Run INSIDE the api container (uses the app's database settings)::

    docker compose -f infra/docker/compose.yml exec -T api python - < backend/scripts/seed_volume.py
    docker compose -f infra/docker/compose.yml exec -T -e SEED_VOLUME_REMOVE=1 api python - < (same script)

Creates ``SEED_VOLUME_RFPS`` (default 300) RFPs titled "Perf volume NNN (fictional)" spread over the last 12 months and
both business domains, each with 60 requirement rows (50 answerable, 10 informational), one answer per answerable
row,
submit / approve review actions for most of them, six AI call records and, for 40 % of them, a recorded outcome.
That is about 18,000 sections, 15,000 answers, 25,000 review actions and 1,800 AI calls. No audit events are written.
Removal ARCHIVES these RFPs (matched by the title prefix); their review actions and AI call records are
append-only by design and stay in the database. Never run against staging or production.
"""

from __future__ import annotations

import os
import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from yrfp.core.config import get_settings
from yrfp.core.db import session_factory
from yrfp.models import (
    AiCall,
    BusinessDomain,
    ProposalType,
    ReviewAction,
    Rfp,
    RfpProposalType,
    Section,
    SectionResponse,
    User,
)

PREFIX = "Perf volume "
N_RFPS = int(os.environ.get("SEED_VOLUME_RFPS", "300"))
LEAVES = 60
REASONS = ["price", "technical_fit", "delivery_time", "relationship_incumbent", "other"]


def remove(db) -> None:  # type: ignore[no-untyped-def]
    """Archive the seeded RFPs (the normal, reversible path).

    Review actions and AI call records are append-only by design (database triggers, like the audit log), so the
    seeded rows cannot be deleted and this script does not try to switch that protection off.
    """
    admin = db.execute(select(User).where(User.email == "dev.admin@example.com")).scalar_one()
    rows = list(db.execute(select(Rfp).where(Rfp.title.like(f"{PREFIX}%"), Rfp.archived_at.is_(None))).scalars())
    now = datetime.now(UTC)
    for r in rows:
        r.archived_at, r.archived_by = now, admin.id
    db.commit()
    print(f"archived {len(rows)} RFPs")


def seed(db) -> None:  # type: ignore[no-untyped-def]
    if get_settings().env not in ("dev", "test"):
        raise SystemExit("seed_volume is for dev / test only")
    rnd = random.Random(11)  # noqa: S311 - fictional test data, not security relevant
    admin = db.execute(select(User).where(User.email == "dev.admin@example.com")).scalar_one()
    tenant = admin.tenant_id
    domains = {
        d.code: d for d in db.execute(select(BusinessDomain).where(BusinessDomain.tenant_id == tenant)).scalars()
    }
    types = {t.code: t for t in db.execute(select(ProposalType).where(ProposalType.tenant_id == tenant)).scalars()}
    pairs = [("DES", "DES-TMS"), ("DES", "DES-BLENDING"), ("RSBM", "RSBM")]
    now = datetime.now(UTC)
    for n in range(1, N_RFPS + 1):
        code, ptype = pairs[n % len(pairs)]
        created = now - timedelta(days=rnd.randint(0, 364), hours=rnd.randint(0, 23))
        outcome = rnd.choice(["won", "lost", "no_decision"]) if n % 5 < 2 else None
        rfp = Rfp(
            tenant_id=tenant,
            business_domain_id=domains[code].id,
            title=f"{PREFIX}{n:03d} (fictional)",
            customer=f"Fictional Customer {n % 40}",
            status="submitted" if outcome else rnd.choice(["extracted", "in_progress", "in_review", "approved"]),
            owner_user_id=admin.id,
            created_by=admin.id,
            created_at=created,
            updated_at=created,
            outcome=outcome,
            outcome_at=created + timedelta(days=30) if outcome else None,
            outcome_reason_code=rnd.choice(REASONS) if outcome == "lost" else None,
            outcome_competitor=f"Fictional Rival {n % 7}" if outcome == "lost" else None,
            submitted_at=created + timedelta(days=20) if outcome else None,
        )
        db.add(rfp)
        db.flush()
        db.add(RfpProposalType(rfp_id=rfp.id, proposal_type_id=types[ptype].id, added_by=admin.id))
        for i in range(1, LEAVES + 1):
            info = i % 6 == 0
            s = Section(
                tenant_id=tenant,
                rfp_id=rfp.id,
                path=str(i),
                number=str(i),
                depth=0,
                ordinal=i,
                node_kind="leaf",
                node_role="informational" if info else "requirement",
                name=f"Fictional clause {i}",
                requirement_text=f"The Contractor shall meet fictional requirement {i} of tender {n}.",
                required_level="mandatory" if i % 2 else "good_to_have",
                status="acknowledged" if info else "pending",
                confidence=80,
                source="manual",
                created_by=admin.id,
                created_at=created,
            )
            db.add(s)
            if info:
                continue
            db.flush()
            t = created + timedelta(hours=rnd.randint(1, 240))
            resp = SectionResponse(
                section_id=s.id,
                version_no=1,
                body_text=f"Fictional answer to requirement {i}.",
                origin=rnd.choice(["human", "human", "ai_draft", "library_seed"]),
                is_current=True,
                created_by=admin.id,
                created_at=t,
            )
            db.add(resp)
            db.flush()
            if rnd.random() < 0.85:
                db.add(
                    ReviewAction(section_id=s.id, response_id=resp.id, action="submit", actor_id=admin.id, created_at=t)
                )
                done = t + timedelta(hours=rnd.randint(1, 72))
                db.add(
                    ReviewAction(
                        section_id=s.id, response_id=resp.id, action="approve", actor_id=admin.id, created_at=done
                    )
                )
                s.status = "approved"
            else:
                s.status = "drafted"
        for k in range(6):
            db.add(
                AiCall(
                    tenant_id=tenant,
                    rfp_id=rfp.id,
                    user_id=admin.id,
                    business_domain_id=domains[code].id,
                    skill=[
                        "rfp-summary",
                        "extract-rfp-requirements",
                        "chat",
                        "chat",
                        "file-explainer",
                        "assess-compliance",
                    ][k],
                    tier="heavy" if k in (0, 1, 5) else "standard",
                    provider="anthropic" if k in (0, 1, 5) else "local",
                    model="claude-opus-5-5" if k in (0, 1, 5) else "local/qwen3:4b",
                    status="ok",
                    input_tokens=rnd.randint(1000, 40000),
                    output_tokens=rnd.randint(200, 6000),
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    cost_usd=round(rnd.uniform(0.01, 0.9), 4) if k in (0, 1, 5) else 0,
                    latency_ms=rnd.randint(500, 60000),
                    redactions=0,
                    injection_flags=0,
                    created_at=created + timedelta(minutes=k),
                )
            )
        db.commit()
        if n % 50 == 0:
            print(f"{n} RFPs", flush=True)
    print(f"seeded {N_RFPS} RFPs")


def main() -> None:
    db = session_factory()()
    try:
        remove(db) if os.environ.get("SEED_VOLUME_REMOVE") else seed(db)
    finally:
        db.close()


main()
