"""Chat answer evaluation (Q-54, AI_WORKFLOW §10): ask a question set per RFP, write a marking sheet.

Runs against a running stack with live AI (costs money: about 10 Sonnet calls per 1 US$). Questions come from a
JSON file kept outside git (``customer-data/``, real tenders). Each set opens a new chat thread on the RFP with the
given title; ``followUp`` questions stay in the same thread, all others start a new thread so that history does not
help. The output workbook has one row per question with the answer, its sources and empty "Mark" / "Comment"
columns for the reviewer (Right / Partly / Wrong).

Usage::

    python backend/scripts/chat_answer_eval.py customer-data/q54/questions.json customer-data/q54/results.xlsx \
        --env infra/docker/.env [--base http://127.0.0.1:8080]

The admin password is read from ``YRFP_SEED_ADMIN_PASSWORD`` in the given env file and never printed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _cell(value: object) -> object:
    return "'" + value if isinstance(value, str) and value.startswith(_FORMULA_START) else value


def _password(env_file: Path) -> str:
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("YRFP_SEED_ADMIN_PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("YRFP_SEED_ADMIN_PASSWORD not found in the env file")


def _sources(answer: dict[str, Any]) -> str:
    out = []
    for c in answer.get("citations") or []:
        where = c.get("fileName") or c.get("title") or ""
        page = f" p{c['page']}" if c.get("page") else ""
        out.append(f"{c.get('label')} {c.get('kind')}: {where}{page}".strip())
    return "\n".join(out)


def _text(answer: dict[str, Any]) -> str:
    paras = answer.get("paragraphs") or []
    if paras:
        flagged = set(answer.get("unsupported") or [])
        return "\n\n".join(("[NO SOURCE] " if i in flagged else "") + p for i, p in enumerate(paras))
    return str(answer.get("content") or "")


def run(questions_file: Path, out_file: Path, env_file: Path, base: str) -> None:
    spec = json.loads(questions_file.read_text(encoding="utf-8"))
    c = httpx.Client(base_url=f"{base}/api/v1", headers={"X-Requested-With": "yrfp"}, timeout=300)
    c.post("/auth/login", json={"email": "dev.admin@example.com", "password": _password(env_file)}).raise_for_status()
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Answers"
    head = ["RFP", "#", "Question", "Expected (engineer's reading)", "Answer", "Status", "Sources", "Model",
            "Seconds", "Mark (Right / Partly / Wrong)", "Comment"]  # fmt: skip
    ws.append(head)
    for col in ws[1]:
        col.font = Font(bold=True)
        col.fill = PatternFill("solid", fgColor="DDEBF7")
    total_cost_hint = 0
    for qset in spec["sets"]:
        items = c.get("/rfps", params={"q": qset["rfpTitle"], "pageSize": 5}).json()["items"]
        rfp = next((x for x in items if x["title"] == qset["rfpTitle"]), None)
        if rfp is None:
            print(f"RFP not found: {qset['rfpTitle']}", file=sys.stderr)
            continue
        thread = None
        for n, item in enumerate(qset["questions"], start=1):
            if thread is None or not item.get("followUp"):
                thread = c.post(f"/rfps/{rfp['id']}/chat/threads", json={"title": f"Q-54 eval {n}"}).json()["id"]
            started = time.monotonic()
            r = c.post(f"/chat/threads/{thread}/messages", json={"question": item["q"]})
            secs = round(time.monotonic() - started, 1)
            if r.status_code >= 400:
                answer: dict[str, Any] = {"status": "error", "content": r.text[:500]}
            else:
                answer = r.json()["answer"]
            total_cost_hint += 1
            row = (qset["rfpTitle"], n, item["q"], item.get("expected", ""), _text(answer), answer.get("status"),
                   _sources(answer), answer.get("model") or "", secs, "", "")  # fmt: skip
            ws.append([_cell(v) for v in row])
            print(f"{qset['rfpTitle'][:30]} #{n}: {answer.get('status')} ({secs}s)", flush=True)
    marks = DataValidation(type="list", formula1='"Right,Partly,Wrong"', allow_blank=True)
    ws.add_data_validation(marks)
    marks.add(f"J2:J{ws.max_row}")
    for letter, width in zip("ABCDEFGHIJK", (28, 4, 40, 45, 80, 10, 40, 18, 8, 14, 30), strict=True):
        ws.column_dimensions[letter].width = width
    for row in ws.iter_rows(min_row=2):
        for col in row:
            col.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "C2"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_file)
    print(f"{total_cost_hint} questions asked; marking sheet written to {out_file}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("questions", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--env", type=Path, required=True)
    p.add_argument("--base", default="http://127.0.0.1:8080")
    a = p.parse_args()
    run(a.questions, a.output, a.env, a.base)


if __name__ == "__main__":
    main()
