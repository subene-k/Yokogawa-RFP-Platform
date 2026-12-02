"""End-to-end smoke test against a RUNNING stack (default: through the Vite dev proxy).

    python backend/scripts/smoke_test.py [base_url]

Signs in with the local dev admin (email from YRFP_SMOKE_EMAIL, password from YRFP_SEED_ADMIN_PASSWORD),
then exercises the Phase 1 flows exactly as the browser does: CSRF header, cookies, users, domains,
permissions, tenant settings, audit and the diagnostic job. Creates one clearly-named test user.
Development use only - never point this at staging or production.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import time

import httpx


def _tiny_pdf(text: str) -> bytes:
    """A small but valid one-page PDF, so the smoke-test RFP is processed like a real tender."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
    objs = [
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        "2 0 obj << /Type /Pages /Kids [4 0 R] /Count 1 >> endobj\n",
        "3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        "4 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
        "/Contents 5 0 R >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n{stream}\nendstream endobj\n",
    ]
    body = "%PDF-1.4\n"
    offsets = []
    for o in objs:
        offsets.append(len(body))
        body += o
    xref = len(body)
    body += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    body += f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return body.encode("latin-1")


def main() -> int:
    base = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5173").rstrip("/")
    email = os.environ.get("YRFP_SMOKE_EMAIL", "dev.admin@example.com")
    password = os.environ["YRFP_SEED_ADMIN_PASSWORD"]
    origin = base
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, ok, detail))

    with httpx.Client(base_url=base, timeout=20, headers={"Origin": origin}) as c:
        index = c.get("/")
        check("web index served", index.status_code == 200 and '<div id="root">' in index.text)
        check("api ready via proxy", c.get("/api/v1/health/ready").json().get("database") == "ok")
        check("unauthenticated /me is 401", c.get("/api/v1/auth/me").status_code == 401)
        check(
            "login without CSRF header rejected",
            c.post("/api/v1/auth/login", json={"email": email, "password": password}).status_code == 403,
        )

        c.headers["X-Requested-With"] = "yrfp"
        r = c.post("/api/v1/auth/login", json={"email": email, "password": password})
        check("login", r.status_code == 204, str(r.status_code))
        me = c.get("/api/v1/auth/me").json()
        check(
            "me: admin with RSBM+DES",
            me.get("role") == "admin" and {d["code"] for d in me["domains"]} == {"RSBM", "DES"},
        )

        check("domains listed", {d["code"] for d in c.get("/api/v1/domains").json()} == {"RSBM", "DES"})
        matrix = c.get("/api/v1/permissions").json()
        check(
            "permission matrix has 4 roles",
            [r["key"] for r in matrix["roles"]] == ["admin", "manager", "team_member", "approver"],
        )

        tag = secrets.token_hex(3)
        new = c.post(
            "/api/v1/users",
            json={
                "email": f"smoke.{tag}@example.com",
                "displayName": f"Smoke Test {tag}",
                "role": "team_member",
                "domainCodes": ["DES"],
            },
        )
        check("create user", new.status_code == 201, new.text[:200])
        if new.status_code == 201:
            uid = new.json()["id"]
            upd = c.patch(f"/api/v1/users/{uid}", json={"role": "manager"}, headers={"If-Match": "1"})
            check("update user with If-Match", upd.status_code == 200 and upd.json()["role"] == "manager")
            dom = c.put(f"/api/v1/users/{uid}/domains", json={"domainCodes": ["RSBM", "DES"]})
            check("set user domains", dom.status_code == 200 and len(dom.json()["domains"]) == 2)
            off = c.patch(f"/api/v1/users/{uid}", json={"isActive": False})
            check("deactivate user", off.status_code == 200 and off.json()["isActive"] is False)

        s = c.get("/api/v1/settings/tenant").json()
        upd = c.patch(
            "/api/v1/settings/tenant",
            json={"respondingCompany": s["respondingCompany"]},
            headers={"If-Match": str(s["version"])},
        )
        check("tenant settings read/update", upd.status_code == 200)

        # Phase 2: RFP management
        pdf = _tiny_pdf("Fictional smoke-test tender specification.")
        before = c.get("/api/v1/home/counts").json()
        types = {t["code"] for t in c.get("/api/v1/proposal-types").json()}
        check("proposal types listed", {"DES-BLENDING", "DES-TMS", "RSBM"} <= types, str(sorted(types)))
        body = {"title": f"Smoke RFP {tag}", "proposalTypes": ["DES-TMS"], "customer": "Fictional"}
        created = c.post(
            "/api/v1/rfps",
            data={"data": json.dumps(body)},
            files=[("files", ("spec.pdf", pdf, "application/pdf"))],
        )
        check("create RFP with main document", created.status_code == 201, created.text[:200])
        if created.status_code == 201:
            rfp = created.json()["rfp"]
            fid = rfp["files"][0]["id"]
            scan = rfp["files"][0]["scanStatus"]
            check(
                f"main document stored (scan: {scan})",
                rfp["files"][0]["role"] == "main" and scan in ("clean", "skipped"),
            )
            dl = c.get(f"/api/v1/rfps/{rfp['id']}/files/{fid}/download")
            check("download main document", dl.status_code == 200 and dl.content == pdf)
            after = c.get("/api/v1/home/counts").json()
            check("home 'new' tile increments", after["new"] == before["new"] + 1)
            found = c.get("/api/v1/rfps", params={"q": f"Smoke RFP {tag}"}).json()
            check("RFP list search", found["total"] == 1)
            arch = c.post(f"/api/v1/rfps/{rfp['id']}/archive")
            check("archive RFP", arch.status_code == 200 and arch.json()["archivedAt"] is not None)

        job = c.post("/api/v1/system/diagnostic-job").json()
        status = "queued"
        deadline = time.monotonic() + 30  # a real Celery worker runs the job asynchronously
        while status in ("queued", "running") and time.monotonic() < deadline:
            status = c.get(f"/api/v1/jobs/{job['id']}").json()["status"]
            if status in ("queued", "running"):
                time.sleep(0.5)
        check("diagnostic job via worker task", status == "succeeded", status)
        audit = c.get("/api/v1/audit", params={"pageSize": 5}).json()
        check("audit log populated", audit["total"] > 0)

        check("logout", c.post("/api/v1/auth/logout").status_code == 204)
        check("session revoked after logout", c.get("/api/v1/auth/me").status_code == 401)

    width = max(len(n) for n, _, _ in checks)
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name.ljust(width)}  {'' if ok else detail}")
    failed = [n for n, ok, _ in checks if not ok]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
