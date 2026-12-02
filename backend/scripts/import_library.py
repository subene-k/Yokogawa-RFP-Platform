"""Bulk-load a local folder into the Content Library through the normal upload API (local dev / pilot loading).

Every file goes through the same path as a browser upload: content-type check, malware scan, duplicate check,
audit, then indexing (bge-m3) and AI tagging in the worker. The folder structure is kept.

Approval: buyer documents (tender specs, drawings, queries) are loaded as *draft* so drafting never presents them as
the company's own content. Only files that match ``--approve-pattern`` (case-insensitive regex on the relative path)
are approved on upload; curators approve the rest in the UI.

Usage (password from the environment, never on the command line):
    YRFP_SEED_ADMIN_PASSWORD=... python scripts/import_library.py <folder> --domain DES --type DES-BLENDING \\
        --library-folder "Training/Blending" [--approve-pattern REGEX] [--base http://127.0.0.1:8080] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

# Operating-system clutter and editor lock files: never content.
JUNK = re.compile(r"^(thumbs\.db|desktop\.ini|\.ds_store|~\$.*|\._.*)$", re.IGNORECASE)
BATCH_FILES = 20
BATCH_BYTES = 40 * 1024 * 1024  # same as the web UI: well inside proxy size and time limits


def collect(root: Path) -> tuple[list[Path], list[str]]:
    files: list[Path] = []
    skipped: list[str] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if JUNK.match(p.name):
            skipped.append(f"{p.relative_to(root).as_posix()}: system file")
            continue
        # A Word copy next to a Markdown file of the same name holds the same text: keep the Markdown only.
        if p.suffix.lower() == ".docx" and p.with_suffix(".md").exists():
            skipped.append(f"{p.relative_to(root).as_posix()}: same content as the .md file")
            continue
        files.append(p)
    return files, skipped


def batches(root: Path, files: list[Path]) -> list[list[Path]]:
    out: list[list[Path]] = []
    cur: list[Path] = []
    size = 0
    for p in files:
        n = p.stat().st_size
        if cur and (len(cur) >= BATCH_FILES or size + n > BATCH_BYTES):
            out.append(cur)
            cur, size = [], 0
        cur.append(p)
        size += n
    if cur:
        out.append(cur)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--domain", required=True)
    ap.add_argument("--type", action="append", default=[], help="proposal type code (repeatable)")
    ap.add_argument("--library-folder", default="")
    ap.add_argument("--approve-pattern", default="")
    ap.add_argument("--notes", default="")
    ap.add_argument("--base", default="http://127.0.0.1:8080")
    ap.add_argument("--email", default=os.environ.get("YRFP_SMOKE_EMAIL", "dev.admin@example.com"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", type=Path)
    args = ap.parse_args()

    root: Path = args.folder.resolve()
    files, skipped = collect(root)
    approve_re = re.compile(args.approve_pattern, re.IGNORECASE) if args.approve_pattern else None

    def approved(p: Path) -> bool:
        return bool(approve_re and approve_re.search(p.relative_to(root).as_posix()))

    groups = {True: [p for p in files if approved(p)], False: [p for p in files if not approved(p)]}
    print(f"{len(files)} files ({len(groups[True])} to approve, {len(groups[False])} as draft), {len(skipped)} skipped")
    if args.dry_run:
        for p in groups[True]:
            print("  approve:", p.relative_to(root).as_posix())
        return 0

    created: list[dict[str, str]] = []
    rejected: list[dict[str, str]] = []
    base = args.base.rstrip("/")
    with httpx.Client(base_url=base, timeout=600, headers={"Origin": base, "X-Requested-With": "yrfp"}) as c:
        password = os.environ["YRFP_SEED_ADMIN_PASSWORD"]
        for _ in range(10):  # the API may be restarting
            try:
                r = c.post("/api/v1/auth/login", json={"email": args.email, "password": password})
            except httpx.HTTPError:
                time.sleep(15)
                continue
            if r.status_code not in (502, 503, 504):
                break
            time.sleep(15)
        if r.status_code != 204:
            print("login failed:", r.status_code)
            return 1
        for approve, group in groups.items():
            for batch in batches(root, group):
                rel = [p.relative_to(root).as_posix() for p in batch]
                meta = {
                    "domain": args.domain,
                    "proposalTypes": args.type,
                    "folder": args.library_folder or None,
                    "notes": args.notes or None,
                    "approve": approve,
                    "relativePaths": rel,
                    "bulk": True,
                }
                res = None
                # A restarted or busy server: wait and retry the batch (files already stored are skipped as duplicates).
                for attempt in range(3):
                    handles = [p.open("rb") for p in batch]
                    try:
                        res = c.post(
                            "/api/v1/library/items",
                            data={"data": json.dumps(meta)},
                            files=[
                                ("files", (p.name, h, "application/octet-stream"))
                                for p, h in zip(batch, handles, strict=True)
                            ],
                        )
                        if res.status_code in (502, 503, 504) and attempt < 2:
                            # Proxy error: the API restarted or the batch took too long. Retrying is safe because
                            # files the server already stored are skipped as duplicates.
                            print(f"  batch got HTTP {res.status_code}, retry {attempt + 1}/3")
                            time.sleep(30)
                            c.post("/api/v1/auth/login", json={"email": args.email, "password": password})
                            continue
                        break
                    except httpx.HTTPError as exc:
                        print(f"  batch failed ({type(exc).__name__}), retry {attempt + 1}/3")
                        time.sleep(30)
                        c.post("/api/v1/auth/login", json={"email": args.email, "password": password})
                    finally:
                        for h in handles:
                            h.close()
                if res is None:
                    rejected += [{"filename": x, "reason": "Server not reachable (batch not sent)."} for x in rel]
                    continue
                if res.status_code != 201:
                    rejected += [{"filename": x, "reason": f"HTTP {res.status_code}: {res.text[:200]}"} for x in rel]
                    continue
                body = res.json()
                created += [{"id": i["id"], "name": i["name"], "folder": i.get("folder") or ""} for i in body["items"]]
                rejected += body["rejected"]
                print(f"  batch of {len(batch)}: +{len(body['items'])} items, {len(body['rejected'])} rejected")
    reasons = Counter(re.sub(r"'\.[^']*'|\.\w+ ", "<type> ", r["reason"])[:80] for r in rejected)
    print(f"created {len(created)} items, rejected {len(rejected)}")
    for reason, n in reasons.most_common():
        print(f"  {n:4d} x {reason}")
    if args.report:
        args.report.write_text(
            json.dumps({"created": created, "rejected": rejected, "skipped": skipped}, indent=1), encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
