"""Worker side of a master-TOC export (Phase 12): DOCX (+ separate commercial volume), compliance XLSX, PDF."""

from __future__ import annotations

import hashlib
import io
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from yrfp.ai.client import AiClient
from yrfp.core.config import Settings
from yrfp.export import pdf as pdfconv
from yrfp.files.storage import Storage, new_key
from yrfp.models import LibraryAsset, Rfp
from yrfp.models.export import Export
from yrfp.outline import catalog as catalogs
from yrfp.outline import draft as drafting
from yrfp.outline import render, workbook


def _architecture(db: Session, storage: Storage, arch: dict[str, Any]) -> bytes | None:
    key = arch.get("replacementKey")
    if not key and arch.get("assetId"):
        asset = db.get(LibraryAsset, uuid.UUID(arch["assetId"]))
        key = asset.storage_key if asset is not None else None
    if not key:
        return None
    try:
        with storage.open(key) as fh:
            data: bytes = fh.read()
            return data
    except (FileNotFoundError, OSError):
        return None


def _put(storage: Storage, rfp: Rfp, data: bytes) -> str:
    key = new_key(f"exports/{rfp.id}")
    storage.put(key, io.BytesIO(data))
    return key


def run(db: Session, settings: Settings, storage: Storage, ai: AiClient, rfp: Rfp, exp: Export) -> None:
    b: dict[str, Any] = exp.snapshot
    cat = catalogs.load(b["catalog"]["id"])
    variant = exp.options.get("variant", "internal")
    drafts: dict[str, list[str]] = {k: list(v.get("paragraphs") or []) for k, v in (b.get("drafts") or {}).items() if v}
    draft_stats: dict[str, Any] = {"calls": 0, "cached": len(drafts), "failed": 0, "guarded": 0}
    if exp.options.get("generate"):
        drafts, draft_stats = drafting.ensure(db, ai, rfp, cat, b, exp.created_by)
    image = _architecture(db, storage, b.get("architecture") or {})
    today = datetime.now(UTC).strftime("%d %B %Y").lstrip("0")
    template = cat.asset("proposal_template.docx" if variant == "internal" else "customer_template.docx")

    def doc(volume: str) -> render.RenderResult:
        return render.render(
            render.RenderInput(
                template=template,
                variant=variant,
                bundle=b,
                drafts=drafts,
                subjects=dict(cat.codes),
                architecture_image=image,
                today=today,
                volume=volume,
            )
        )

    main = doc("main")
    if variant == "customer":
        leaks = render.internal_leaks(main.data)
        if leaks:
            raise ValueError("Internal content would leak into the customer export: " + "; ".join(leaks[:3]))
    exp.docx_key = _put(storage, rfp, main.data)
    exp.output_sha256 = hashlib.sha256(main.data).hexdigest()
    stats: dict[str, Any] = dict(main.stats)
    stats["mode"] = "master_toc"
    stats["variant"] = variant
    stats["drafting"] = draft_stats
    if b["rules"].get("separate_commercial") and any(
        e["included"] and e.get("volume") == "commercial" for e in b["entries"]
    ):
        com = doc("commercial")
        stats["commercialKey"] = _put(storage, rfp, com.data)

    rfp_info = b.get("rfp") or {}
    xlsx = workbook.build(
        b,
        cat.asset("compliance_template.xlsx"),
        variant=variant,
        head={"reference": rfp_info.get("reference") or "", "project": rfp_info.get("title") or "", "date": today},
    )
    exp.xlsx_key = _put(storage, rfp, xlsx)
    stats["workbook"] = workbook.check(xlsx)
    leaves = [r for r in b["requirements"] if not r["group"]]
    stats["unapprovedIncluded"] = sum(1 for r in leaves if r.get("response") and not r.get("approved"))
    stats["unanswered"] = sum(1 for r in leaves if not r.get("response"))
    exp.stats = stats
    db.commit()
    if exp.options.get("includePdf"):
        res = pdfconv.to_pdf(main.data, settings)
        if res.data:
            exp.pdf_key = _put(storage, rfp, res.data)
        exp.pdf_status = res.status
        if res.note:
            exp.stats = {**exp.stats, "pdfNote": res.note}
