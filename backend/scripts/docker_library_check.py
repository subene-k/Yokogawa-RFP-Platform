"""Phase 5 container check: run INSIDE the api container against the running stack.

    docker compose -f infra/docker/compose.yml exec -T -e YRFP_SEED_ADMIN_PASSWORD=... api \
        python - < backend/scripts/docker_library_check.py

Uploads fictional library content (DES-TMS, DES-Blending, RSBM), waits for indexing with the self-hosted bge-m3
embedder, then checks: real 1024-d embeddings, retrieval recall@5 on a fictional Q -> passage set, cross-domain and
proposal-type leakage = 0 in drafting and library matches, and an AI draft that cites only supplied passages (the
AI provider is whatever the stack is configured with; mock in the testing phase). Development use only.
"""

from __future__ import annotations

import json
import os
import time

import httpx

BASE = os.environ.get("CHECK_BASE_URL", "http://127.0.0.1:8000")
ORIGIN = os.environ.get("CHECK_ORIGIN", "http://localhost:8080")
RUN = str(int(time.time()))[-6:]

TOPICS = {
    "SIL2": (
        "DES-TMS",
        "Overfill protection loops on every loading bay are certified to SIL 2 according to IEC 61511.",
    ),
    "Redundancy": (
        "DES-TMS",
        "Terminal servers run in hot standby redundancy with automatic switchover in under one second.",
    ),
    "Training": (
        "DES-TMS",
        "We deliver five days of operator training and three days of maintenance training on site.",
    ),
    "Warranty": ("DES-TMS", "The warranty period is 24 months from site acceptance or 30 months from delivery."),
    "Cyber": ("DES-TMS", "The terminal system is hardened according to IEC 62443 with role-based access control."),
    "Arabic": ("DES-TMS", "Operator screens and reports are available in English and Arabic."),
    "SAP": ("DES-TMS", "The terminal management system exchanges orders and invoices with SAP ERP."),
    "Weighbridge": ("DES-TMS", "Weighbridges are integrated for truck weighing at terminal entry and exit."),
    "Blending": ("DES-BLENDING", "Blend property control on CENTUM VP reduces octane giveaway in gasoline blending."),
    "Ratio": ("DES-BLENDING", "In-line blending uses ratio control of components with on-line analysers."),
}
QUERIES = {
    "SIL2": "What safety integrity level does the overfill protection have?",
    "Redundancy": "Are the servers redundant with fast failover?",
    "Training": "How many days of operator training are included?",
    "Warranty": "How long is the warranty after acceptance?",
    "Cyber": "Which cyber security standard is followed?",
    "Arabic": "Is the HMI available in Arabic?",
    "SAP": "Does the system interface with the ERP for orders?",
    "Weighbridge": "Can trucks be weighed at the gate?",
    "Blending": "How is giveaway reduced in gasoline blending?",
    "Ratio": "How are blend components controlled in line?",
}


def main() -> int:
    c = httpx.Client(base_url=BASE, headers={"Origin": ORIGIN, "X-Requested-With": "yrfp"}, timeout=120)
    pw = os.environ["YRFP_SEED_ADMIN_PASSWORD"]
    assert c.post("/api/v1/auth/login", json={"email": "dev.admin@example.com", "password": pw}).status_code == 204
    checks: list[tuple[str, bool, str]] = []
    ids: dict[str, str] = {}
    for name, (ptype, body) in TOPICS.items():
        files = [("files", (f"{name}-{RUN}.txt", f"{name} {RUN}\n\n{body}".encode(), "text/plain"))]
        meta = {"domain": "DES", "proposalTypes": [ptype], "approve": True, "folder": f"Container check {RUN}"}
        r = c.post("/api/v1/library/items", data={"data": json.dumps(meta)}, files=files)
        assert r.status_code == 201, r.text
        ids[name] = r.json()["items"][0]["id"]
    rsbm = c.post(
        "/api/v1/library/items",
        data={"data": json.dumps({"domain": "RSBM", "approve": True, "folder": f"Container check {RUN}"})},
        files=[
            (
                "files",
                (
                    f"RSBM-{RUN}.txt",
                    f"RSBM {RUN}\n\nOverfill protection is certified to SIL 3 on the DCS.".encode(),
                    "text/plain",
                ),
            )
        ],
    )
    assert rsbm.status_code == 201, rsbm.text
    rsbm_id = rsbm.json()["items"][0]["id"]
    deadline = time.time() + 600
    details: dict[str, dict] = {}
    while time.time() < deadline:
        details = {n: c.get(f"/api/v1/library/items/{i}").json() for n, i in {**ids, "RSBM": rsbm_id}.items()}
        if all(d["indexStatus"] in ("indexed", "failed") for d in details.values()):
            break
        time.sleep(2)
    models = {d["embeddingModel"] for d in details.values()}
    checks.append(
        (
            "all items indexed",
            all(d["indexStatus"] == "indexed" for d in details.values()),
            str({n: (d["indexStatus"], d["indexError"]) for n, d in details.items()}),
        )
    )
    checks.append(("embedded with self-hosted bge-m3", models == {"bge-m3"}, str(models)))
    print(f"  embedding models: {models}")

    # Retrieval recall@5 (search scoped to this run's items by including the run tag is not possible; the
    # query is natural language, so other library content may compete - that is the realistic case).
    found = 0
    for name, q in QUERIES.items():
        hits = c.post("/api/v1/library/search", json={"query": q, "k": 5, "approvedOnly": True}).json()
        top = [h["itemId"] for h in hits[:5]]
        found += ids[name] in top
    recall = found / len(QUERIES)
    print(f"  retrieval recall@5 = {recall:.2f} ({found}/{len(QUERIES)})")
    checks.append(("retrieval recall@5 >= 0.8 (bge-m3, fictional set)", recall >= 0.8, f"{recall:.2f}"))

    # Drafting on a DES-TMS RFP: only DES-TMS (or untyped DES / shared) content may be supplied.
    rfp = c.post(
        "/api/v1/rfps",
        data={"data": json.dumps({"title": f"Container check {RUN} - fictional TMS", "proposalTypes": ["DES-TMS"]})},
    ).json()["rfp"]
    sec = c.post(
        f"/api/v1/rfps/{rfp['id']}/sections",
        json={"name": "Overfill protection", "requirementText": "The overfill protection shall be SIL rated."},
    ).json()
    matches = c.get(f"/api/v1/sections/{sec['id']}/library-matches", params={"k": 5}).json()
    leaked = [m for m in matches if m["itemId"] in (rsbm_id, ids["Blending"], ids["Ratio"])]
    checks.append(("library matches: no RSBM or Blending content for a TMS RFP", not leaked, str(leaked)))
    checks.append(
        (
            "library matches: SIL 2 passage found",
            any(m["itemId"] == ids["SIL2"] for m in matches),
            str([m["itemName"] for m in matches]),
        )
    )
    d = c.post(f"/api/v1/sections/{sec['id']}/draft").json()
    for _ in range(120):
        d = c.get(f"/api/v1/sections/{sec['id']}").json()
        if d["section"]["status"] not in ("queued", "generating"):
            break
        time.sleep(1)
    cur = next((r for r in d["responses"] if r["isCurrent"]), None)
    cited = {x["itemId"] for x in (cur or {}).get("citations", [])}
    checks.append(("AI draft saved with citations", bool(cur and cited), str(d["section"].get("draftError"))))
    checks.append(
        ("draft cites no RSBM / Blending content", not cited & {rsbm_id, ids["Blending"], ids["Ratio"]}, str(cited))
    )
    print(
        f"  draft: status={d['section']['status']} citations={len(cited)} unsupported={(cur or {}).get('unsupported')}"
    )

    c.post(f"/api/v1/rfps/{rfp['id']}/archive")
    for i in [*ids.values(), rsbm_id]:
        c.post(f"/api/v1/library/items/{i}/archive")
    for name, ok, detail_text in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {'' if ok else detail_text}")
    failed = [n for n, ok, _ in checks if not ok]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


raise SystemExit(main())
