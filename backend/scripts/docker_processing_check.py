"""Phase 3 container check: run INSIDE the api container (it has Tesseract, LibreOffice and Pillow).

    docker compose -f infra/docker/compose.yml exec -T -e YRFP_SEED_ADMIN_PASSWORD=... api \
        python - < backend/scripts/docker_processing_check.py

Creates fictional documents, uploads them through the API and verifies: legacy .doc conversion, OCR of an
image-only (scanned) PDF, ZIP unpacking, page storage, the summary flow and (Phase 4) requirement extraction.
Development use only.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import docx
import httpx
from PIL import Image, ImageDraw, ImageFont

BASE = os.environ.get("CHECK_BASE_URL", "http://127.0.0.1:8000")
ORIGIN = os.environ.get("CHECK_ORIGIN", "http://localhost:8080")


def build_documents(tmp: Path) -> dict[str, bytes]:
    d = docx.Document()
    d.add_heading("1 Scope of Supply", level=1)
    d.add_paragraph("The Contractor shall supply a terminal automation system for five loading bays.")
    d.add_heading("2 Standards", level=1)
    d.add_paragraph("The system shall comply with IEC 61508. Bidders shall hold ISO 9001 certification.")
    d.add_paragraph("Submission deadline: 15 January 2027, 12:00.")
    src = tmp / "spec.docx"
    d.save(src)
    for fmt in ("pdf", "doc"):
        subprocess.run(  # noqa: S603 - fixed arguments, test-only script
            ["soffice", "--headless", "--convert-to", fmt, "--outdir", str(tmp), str(src)],  # noqa: S607
            check=True,
            capture_output=True,
            timeout=180,
        )
    img = Image.new("RGB", (1700, 2200), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 64)
    draw.text((150, 300), "TANK FARM LAYOUT", fill="black", font=font)
    draw.text((150, 450), "DRAWING NUMBER 4711", fill="black", font=font)
    scan = io.BytesIO()
    img.save(scan, format="PDF", resolution=200)
    return {
        "Specification.pdf": (tmp / "spec.pdf").read_bytes(),
        "Legacy spec.doc": (tmp / "spec.doc").read_bytes(),
        "Scanned drawing.pdf": scan.getvalue(),
    }


def main() -> int:
    password = os.environ["YRFP_SEED_ADMIN_PASSWORD"]
    c = httpx.Client(base_url=BASE, headers={"Origin": ORIGIN, "X-Requested-With": "yrfp"}, timeout=120)
    assert (
        c.post("/api/v1/auth/login", json={"email": "dev.admin@example.com", "password": password}).status_code == 204
    )
    with tempfile.TemporaryDirectory() as t:
        docs = build_documents(Path(t))
    files = [("files", (name, data, "application/octet-stream")) for name, data in docs.items()]
    data = {"title": "Container check - fictional terminal tender", "proposalTypes": ["DES-TMS"]}
    r = c.post("/api/v1/rfps", data={"data": json.dumps(data)}, files=files)
    assert r.status_code == 201, r.text
    rfp = r.json()["rfp"]
    rid = rfp["id"]
    for _ in range(240):
        s = c.get(f"/api/v1/rfps/{rid}/summary").json()
        job = s["processing"]["latestJob"] or {}
        if s["processing"]["filesPending"] == 0 and job.get("status") not in ("queued", "running"):
            break
        time.sleep(1)
    detail = c.get(f"/api/v1/rfps/{rid}").json()
    checks: list[tuple[str, bool, str]] = []
    by_name = {f["filename"]: f for f in detail["files"]}
    for name, f in by_name.items():
        print(
            f"  {name}: scan={f['scanStatus']} parse={f['parseStatus']} pages={f['pageCount']} "
            f"ocr={f['ocrPages']} flags={f['flags']} explainer={'yes' if f['explainer'] else 'no'}"
        )
    checks.append(("text PDF parsed", by_name["Specification.pdf"]["parseStatus"] == "parsed", ""))
    legacy = by_name["Legacy spec.doc"]
    checks.append(
        (
            "legacy .doc converted and parsed",
            legacy["parseStatus"] == "parsed" and legacy["flags"].get("convertedFrom") == "doc",
            str(legacy["parseError"]),
        )
    )
    scan = by_name["Scanned drawing.pdf"]
    page = c.get(f"/api/v1/rfps/{rid}/files/{scan['id']}/pages/1").json()
    checks.append(
        (
            "scanned PDF read with OCR",
            scan["ocrPages"] == 1 and page["source"] == "ocr" and "TANK FARM" in page["text"].upper(),
            page.get("text", "")[:80],
        )
    )
    s = c.get(f"/api/v1/rfps/{rid}/summary").json()
    # With AI enabled the summary must actually be produced; "none" means AI is switched off on this stack.
    ok = s["status"] == "ready" or (s["status"] == "none" and not s.get("aiEnabled"))
    checks.append(("summary produced", ok, f"status={s['status']} error={s.get('error')}"))
    print(f"  summary: status={s['status']} provider={s['provider']} error={s['error']}")
    # Phase 4: the first upload also extracts requirements; every section must cite a real page of a real file.
    for _ in range(180):
        ex = c.get(f"/api/v1/rfps/{rid}/extraction").json()
        if ex["status"] not in ("pending", "running"):
            break
        time.sleep(1)
    listing = c.get(f"/api/v1/rfps/{rid}/sections").json()
    pages = {f["id"]: f["pageCount"] or 0 for f in detail["files"]}
    cited = all(
        item["citations"] and all(1 <= ct["page"] <= pages.get(ct["fileId"], 0) for ct in item["citations"])
        for item in listing["items"]
    )
    ok = (ex["status"] == "ready" and listing["stats"]["sections"] > 0 and cited) or (
        ex["status"] == "none" and not ex.get("aiEnabled")
    )
    checks.append(
        ("requirements extracted with valid page citations", ok, f"status={ex['status']} error={ex['error']}")
    )
    print(
        f"  extraction: status={ex['status']} model={ex['model']} sections={listing['stats']['sections']} "
        f"requirements={listing['stats']['requirements']} findings={ex['openFindings']}"
    )
    c.post(f"/api/v1/rfps/{rid}/archive")
    for name, ok, detail_text in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {'' if ok else detail_text}")
    failed = [n for n, ok, _ in checks if not ok]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
