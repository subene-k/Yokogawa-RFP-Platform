"""Architecture drawings reused from past proposals (Phase 12, rule 5; Q-63).

Word files in the library carry their figures in ``word/media``. ``extract`` stores each figure once as a
``LibraryAsset`` with the heading it sits under, its caption and (where Tesseract is installed) the text OCR reads in
it. Figures under an architecture heading, or with an architecture caption, are kind 'architecture'.

For a tender the platform proposes the drawing from the closest past proposal (same proposal type first, then the
most overlapping tender wording, then the newest). Text in the drawing that names another customer or site is
flagged: the customer export stays blocked until engineering has replaced the drawing or marked it reviewed (no
automatic masking: a white box over a label can hide a wrong design as easily as a name).
"""

from __future__ import annotations

import hashlib
import io
import posixpath
import re
import uuid
import zipfile
from typing import Any

import structlog
from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from yrfp.core.config import Settings
from yrfp.files.storage import Storage, new_key
from yrfp.ingestion import tools
from yrfp.models import LibraryAsset, LibraryItem, Rfp
from yrfp.models.library import LibraryItemProposalType

log = structlog.get_logger()

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}
ARCH = re.compile(r"architect|topolog|system (configuration|overview)|network (diagram|configuration)", re.IGNORECASE)
MAX_MEDIA = 8 * 1024 * 1024
MAX_ASSETS = 60
# Words that are common in TMS drawings and are not names.
GENERIC = {
    "TMS",
    "TLSVP",
    "DCS",
    "SIS",
    "PLC",
    "SCADA",
    "HMI",
    "LAN",
    "WAN",
    "DMZ",
    "ERP",
    "SAP",
    "LIMS",
    "OTS",
    "UPS",
    "OPC",
    "UA",
    "DA",
    "TCP",
    "IP",
    "MODBUS",
    "RTU",
    "PC",
    "PCS",
    "ESD",
    "FW",
    "SW",
    "HW",
    "KVM",
    "NTP",
    "GPS",
    "CCTV",
    "RFID",
    "ANPR",
    "BOL",
    "BAY",
    "GATE",
    "TANK",
    "SERVER",
    "CLIENT",
    "SWITCH",
    "FIREWALL",
    "ROUTER",
    "BACKUP",
    "PRIMARY",
    "STANDBY",
    "REDUNDANT",
    "CONTROL",
    "ROOM",
    "FIELD",
    "OFFICE",
    "SITE",
    "LEVEL",
    "NETWORK",
    "AND",
    "THE",
    "FOR",
    "WITH",
    "YOKOGAWA",
    "CENTUM",
    "PRM",
    "VNET",
    "VNETIP",
    "SQL",
    "WEB",
    "APP",
    "DB",
    "VM",
    "MCC",
    "LCP",
    "IO",
    "I/O",
    "AD",
    "DC",
    "DNS",
    "DHCP",
    "AV",
    "WSUS",
    "EPO",
    "PI",
    "OSI",
    "MES",
    "MOV",
    "ESDV",
}
ACRONYM = re.compile(r"\b[A-Z][A-Z0-9&]{2,7}\b")


def _rels(z: zipfile.ZipFile) -> dict[str, str]:
    try:
        root = etree.fromstring(z.read("word/_rels/document.xml.rels"))
    except KeyError:
        return {}
    out = {}
    for rel in root.findall(f"{{{PR}}}Relationship"):
        if rel.get("TargetMode") == "External":
            continue
        out[rel.get("Id") or ""] = posixpath.normpath(posixpath.join("word", rel.get("Target") or ""))
    return out


def _ptext(p: Any) -> str:
    return "".join(t.text or "" for t in p.iter(f"{{{W}}}t")).strip()


def _style(p: Any) -> str:
    ps = p.find(f"{{{W}}}pPr/{{{W}}}pStyle")
    return (ps.get(f"{{{W}}}val") or "") if ps is not None else ""


def figures(data: bytes) -> list[dict[str, Any]]:
    """Figures of a DOCX in document order: media name, bytes, heading above, caption next to it."""
    out: list[dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        rels = _rels(z)
        root = etree.fromstring(z.read("word/document.xml"))
        body = root.find(f"{{{W}}}body")
        if body is None:
            return []
        paras = list(body.iter(f"{{{W}}}p"))
        heading: str | None = None
        seen: set[str] = set()
        for i, p in enumerate(paras):
            if _style(p).lower().startswith("heading"):
                heading = _ptext(p) or heading
            for blip in p.iter(f"{{{A}}}blip"):
                target = rels.get(blip.get(f"{{{R}}}embed") or "")
                ext = posixpath.splitext(target or "")[1].lower()
                if not target or ext not in IMAGE_TYPES or target in seen:
                    continue
                seen.add(target)
                try:
                    info = z.getinfo(target)
                except KeyError:
                    continue
                if info.file_size > MAX_MEDIA:
                    continue
                caption = None
                for q in paras[max(0, i - 1) : i + 3]:
                    t = _ptext(q)
                    if q is not p and (_style(q).lower() == "caption" or t.lower().startswith(("figure", "fig."))):
                        caption = t[:300]
                        break
                out.append(
                    {
                        "media": target,
                        "data": z.read(target),
                        "contentType": IMAGE_TYPES[ext],
                        "heading": (heading or "")[:300] or None,
                        "caption": caption,
                    }
                )
                if len(out) >= MAX_ASSETS:
                    return out
    return out


def _size(data: bytes) -> tuple[int | None, int | None]:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            return im.width, im.height
    except Exception:  # noqa: BLE001 - size is informative only
        return None, None


def _ocr(data: bytes, content_type: str, settings: Settings) -> str | None:
    if not (settings.ocr_enabled and tools.tool_available(settings.tesseract_cmd)):
        return None
    try:
        png = data
        if content_type != "image/png":
            from PIL import Image

            with Image.open(io.BytesIO(data)) as im:
                buf = io.BytesIO()
                im.convert("RGB").save(buf, "PNG")
                png = buf.getvalue()
        return tools.ocr_png(png, settings)[:20000]
    except Exception as exc:  # noqa: BLE001 - OCR is best effort
        log.warning("figure_ocr_failed", error=str(exc)[:200])
        return None


def extract(db: Session, storage: Storage, settings: Settings, item: LibraryItem) -> int:
    """Store the item's figures as LibraryAsset rows (idempotent). Returns the number of new assets."""
    if (item.file_type or "").lower() != "docx" or not item.storage_key:
        return 0
    known = set(db.execute(select(LibraryAsset.media_name).where(LibraryAsset.library_item_id == item.id)).scalars())
    try:
        with storage.open(item.storage_key) as fh:
            data = fh.read()
        figs = figures(data)
    except (OSError, zipfile.BadZipFile, etree.XMLSyntaxError, KeyError) as exc:
        log.warning("figure_extract_failed", item=str(item.id), error=str(exc)[:200])
        return 0
    added = 0
    for f in figs:
        if f["media"] in known:
            continue
        key = new_key(f"library/{item.id}/figures")
        storage.put(key, io.BytesIO(f["data"]))
        width, height = _size(f["data"])
        is_arch = bool(ARCH.search(f["heading"] or "") or ARCH.search(f["caption"] or ""))
        db.add(
            LibraryAsset(
                library_item_id=item.id,
                media_name=f["media"],
                content_type=f["contentType"],
                storage_key=key,
                size_bytes=len(f["data"]),
                sha256=hashlib.sha256(f["data"]).hexdigest(),
                width=width,
                height=height,
                caption=f["caption"],
                heading=f["heading"],
                kind="architecture" if is_arch else "figure",
                ocr_text=_ocr(f["data"], f["contentType"], settings) if is_arch else None,
            )
        )
        added += 1
    db.flush()
    return added


def flag_names(ocr_text: str | None, *, current_customer: str | None, known_customers: list[str]) -> list[str]:
    """Labels in a drawing that look like another customer's or site's name."""
    if not ocr_text:
        return []
    found: list[str] = []
    low = ocr_text.lower()
    mine = (current_customer or "").lower().strip()
    for name in known_customers:
        n = name.strip()
        if len(n) >= 3 and n.lower() != mine and n.lower() in low and n not in found:
            found.append(n)
    for m in ACRONYM.findall(ocr_text):
        if m.upper() in GENERIC or (mine and m.lower() in mine) or any(m in f for f in found):
            continue
        if m not in found:
            found.append(m)
    return found[:20]


def candidates(
    db: Session, storage: Storage, settings: Settings, rfp: Rfp, visible: Any, type_ids: list[uuid.UUID], limit: int = 8
) -> list[tuple[LibraryAsset, LibraryItem, float]]:
    """Architecture figures from visible library proposals, best first. Extracts figures on first use (backfill)."""
    items = list(
        db.execute(
            select(LibraryItem)
            .where(visible, LibraryItem.archived_at.is_(None), LibraryItem.file_type == "docx")
            .order_by(LibraryItem.created_at.desc())
            .limit(200)
        ).scalars()
    )
    typed = set()
    if type_ids and items:
        typed = set(
            db.execute(
                select(LibraryItemProposalType.item_id).where(
                    LibraryItemProposalType.item_id.in_([i.id for i in items]),
                    LibraryItemProposalType.proposal_type_id.in_(type_ids),
                )
            ).scalars()
        )
    for it in items[:40]:
        if it.id in typed or not type_ids:
            extract(db, storage, settings, it)
    db.commit()
    if not items:
        return []
    assets = list(
        db.execute(
            select(LibraryAsset).where(
                LibraryAsset.library_item_id.in_([i.id for i in items]), LibraryAsset.kind == "architecture"
            )
        ).scalars()
    )
    by_id = {i.id: i for i in items}
    order = {i.id: n for n, i in enumerate(items)}
    words = set(re.findall(r"[a-z]{4,}", f"{rfp.title} {rfp.customer or ''}".lower()))
    scored = []
    for a in assets:
        it = by_id[a.library_item_id]
        score = (2.0 if it.id in typed else 0.0) + (1.0 if it.approval == "approved" else 0.0)
        score += 0.2 * len(words & set(re.findall(r"[a-z]{4,}", f"{it.name} {a.caption or ''}".lower())))
        score += max(0.0, 1.0 - order[it.id] / 50)
        scored.append((a, it, round(score, 3)))
    scored.sort(key=lambda x: -x[2])
    return scored[:limit]
