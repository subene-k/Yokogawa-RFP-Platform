"""Dev-only: create a fictional RFP with a large requirement tree, for grid performance checks.

Run INSIDE the api container (uses the app's database settings):

    docker compose -f infra/docker/compose.yml exec -T api python - < backend/scripts/seed_large_tree.py

Creates "Perf check - 2000 sections" owned by the dev admin: 100 groups x 19 leaves (2,000 sections). Prints the RFP id.
"""

from __future__ import annotations

from sqlalchemy import select

from yrfp.core.db import session_factory
from yrfp.models import BusinessDomain, ProposalType, Rfp, RfpProposalType, Section, SectionAssignee, User

GROUPS, LEAVES = 100, 19


def main() -> None:
    db = session_factory()()
    admin = db.execute(select(User).where(User.email == "dev.admin@example.com")).scalar_one()
    des = db.execute(
        select(BusinessDomain).where(BusinessDomain.tenant_id == admin.tenant_id, BusinessDomain.code == "DES")
    ).scalar_one()
    tms = db.execute(
        select(ProposalType).where(ProposalType.tenant_id == admin.tenant_id, ProposalType.code == "DES-TMS")
    ).scalar_one()
    rfp = Rfp(
        tenant_id=admin.tenant_id,
        business_domain_id=des.id,
        title="Perf check - 2000 sections (fictional)",
        status="extracted",
        owner_user_id=admin.id,
        created_by=admin.id,
    )
    db.add(rfp)
    db.flush()
    db.add(RfpProposalType(rfp_id=rfp.id, proposal_type_id=tms.id, added_by=admin.id))
    for g in range(1, GROUPS + 1):
        group = Section(
            tenant_id=rfp.tenant_id,
            rfp_id=rfp.id,
            path=str(g),
            number=str(g),
            depth=0,
            ordinal=g,
            node_kind="group",
            node_role="requirement",
            name=f"Fictional chapter {g}",
            source="manual",
            created_by=admin.id,
        )
        db.add(group)
        db.flush()
        for n in range(1, LEAVES + 1):
            leaf = Section(
                tenant_id=rfp.tenant_id,
                rfp_id=rfp.id,
                parent_id=group.id,
                path=f"{g}.{n}",
                number=f"{g}.{n}",
                depth=1,
                ordinal=n,
                node_kind="leaf",
                node_role="requirement" if n % 5 else "informational",
                name=f"Fictional clause {g}.{n}",
                requirement_text=f"The Contractor shall meet fictional requirement {g}.{n}.",
                required_level="mandatory" if n % 2 else "good_to_have",
                status="pending" if n % 5 else "acknowledged",
                confidence=80,
                source="manual",
                created_by=admin.id,
            )
            db.add(leaf)
            db.flush()
            if n % 5:
                db.add(SectionAssignee(section_id=leaf.id, user_id=admin.id, role="owner"))
    db.commit()
    print(rfp.id)


main()
