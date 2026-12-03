"""API response-time check (Phase 11): time the main read endpoints on a running stack, print p50 / p95.

Run after ``seed_volume.py`` (and ``seed_large_tree.py`` for the 2,000-row grid) for production-like volume::

    python backend/scripts/perf_check.py --env infra/docker/.env [--base http://127.0.0.1:8080] [--runs 10]
        [--markdown docs/eval/perf-<date>.md] [--budget-ms 1000]

Each endpoint is called once to warm up, then ``--runs`` times. The exit code is 1 when any p95 exceeds the budget.
The admin password is read from ``YRFP_SEED_ADMIN_PASSWORD`` in the env file and never printed. Dev stack only.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx


def _password(env_file: Path) -> str:
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("YRFP_SEED_ADMIN_PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("YRFP_SEED_ADMIN_PASSWORD not found in the env file")


def _p95(values: list[float]) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, round(0.95 * (len(s) - 1)))]


def run(env_file: Path, base: str, runs: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    c = httpx.Client(base_url=f"{base}/api/v1", headers={"X-Requested-With": "yrfp"}, timeout=120)
    c.post("/auth/login", json={"email": "dev.admin@example.com", "password": _password(env_file)}).raise_for_status()
    big = c.get("/rfps", params={"q": "Perf check - 2000 sections", "pageSize": 1}).json()["items"]
    volume = c.get("/rfps", params={"pageSize": 1}).json()["total"]
    checks: list[tuple[str, str, str, dict[str, Any] | None]] = [
        ("Home counts", "GET", "/home/counts", None),
        ("Home activity", "GET", "/home/activity", None),
        ("RFP list (25)", "GET", "/rfps?pageSize=25", None),
        ("RFP search", "GET", "/rfps?q=fictional&pageSize=25", None),
        ("Assignments", "GET", "/assignments", None),
        ("Notifications", "GET", "/notifications", None),
        ("Usage and Impact (365 d)", "GET", "/analytics/usage?days=365", None),
        ("Usage and Impact (30 d, DES)", "GET", "/analytics/usage?days=30&domain=DES", None),
        ("Win-Loss", "GET", "/analytics/win-loss", None),
        ("AI usage (30 d)", "GET", "/ai/usage?days=30", None),
        ("Audit log (50)", "GET", "/audit?pageSize=50", None),
        ("Library search", "POST", "/library/search", {"query": "redundant controllers SIL 2"}),
    ]
    if big:
        checks.append(("Requirements grid (2,000 rows)", "GET", f"/rfps/{big[0]['id']}/sections", None))
    rows = []
    for name, method, url, body in checks:
        c.request(method, url, json=body)  # warm-up
        times, status = [], 0
        for _ in range(runs):
            t0 = time.perf_counter()
            r = c.request(method, url, json=body)
            times.append((time.perf_counter() - t0) * 1000)
            status = r.status_code
        rows.append(
            {
                "name": name,
                "url": url,
                "status": status,
                "p50": round(statistics.median(times)),
                "p95": round(_p95(times)),
                "max": round(max(times)),
            }
        )
        print(f"{name:34} {status}  p50 {rows[-1]['p50']:5} ms  p95 {rows[-1]['p95']:5} ms", flush=True)
    return rows, {"rfps": volume, "runs": runs, "base": base}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("--env", type=Path, required=True)
    p.add_argument("--base", default="http://127.0.0.1:8080")
    p.add_argument("--runs", type=int, default=10)
    p.add_argument("--budget-ms", type=int, default=1000)
    p.add_argument("--markdown", type=Path)
    a = p.parse_args()
    rows, meta = run(a.env, a.base, a.runs)
    over = [r for r in rows if r["p95"] > a.budget_ms or r["status"] >= 400]
    if a.markdown:
        stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
        lines = [
            f"# API response times - {stamp} UTC",
            "",
            f"Stack `{meta['base']}`, {meta['rfps']} visible RFPs, {meta['runs']} runs per endpoint after one warm-up, "
            f"budget p95 <= {a.budget_ms} ms.",
            "",
            "| Endpoint | Status | p50 ms | p95 ms | max ms |",
            "|---|---|---|---|---|",
            *[f"| {r['name']} | {r['status']} | {r['p50']} | {r['p95']} | {r['max']} |" for r in rows],
            "",
            f"**{'All within budget' if not over else 'Over budget: ' + ', '.join(r['name'] for r in over)}.**",
            "",
        ]
        a.markdown.parent.mkdir(parents=True, exist_ok=True)
        a.markdown.write_text("\n".join(lines), encoding="utf-8")
    sys.exit(1 if over else 0)


if __name__ == "__main__":
    main()
