"""AI accuracy evaluation (Phase 11): a fictional gold tender run through the live stack, scored automatically.

What it measures (each with its own score in the JSON / Markdown output):

* **Summary** (``rfp-summary``): submission deadline, buyer contact, number of loading bays, warranty; no prompt echo.
* **Requirement extraction** (``extract-rfp-requirements``): recall of 12 gold requirements (each found by its key
  words in an extracted requirement), number of extracted requirements, mandatory level of "shall" clauses.
* **File explainer** (``file-explainer``): a description exists, mentions the tender subject, no prompt echo.
* **Chat grounding** (``chat``): 8 answerable questions (expected key word in the answer and at least one source)
  and 3 questions the tender does not answer (must be "not found" or flagged unsupported, never invented).
* **Compliance** (``assess-compliance``): 3 answers with a known verdict (2 compliant, 1 contradicting the tender).
* **Near-empty guard**: a second file with almost no text gets no AI explainer and no prompt-echo text anywhere.

The tender is fictional (no customer material). The run costs a few Claude calls (summary, extraction, compliance
on the heavy tier) plus local-model calls. The RFP is archived at the end.

Usage::

    python backend/scripts/ai_accuracy_eval.py --env infra/docker/.env --out docs/eval/ai-eval-<date>.json \
        [--base http://127.0.0.1:8080] [--markdown docs/eval/ai-eval-<date>.md]

The admin password is read from ``YRFP_SEED_ADMIN_PASSWORD`` in the env file and never printed.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from docx import Document

TITLE_PREFIX = "EVAL Fictional Jetty Terminal Automation"
ECHO = re.compile(
    r"\b[Tt]he user (has (provided|supplied|shared|uploaded|given)|is asking)\b|document (labell?ed|marked) \W?F\d"
    r"|<\s*/?\s*document\b|security rules \(highest priority\)|\bas an ai( language)? model\b",
    re.IGNORECASE,
)

TENDER = [
    ("h", "Invitation to Tender ITT-EVAL-2027-01: Jetty Terminal Automation System"),
    ("p", "Issued by Fictional Harbour Terminals Ltd. Contact for clarifications: tenders@harbour-terminals.example."),
    ("p", "Bids shall be submitted no later than 15 January 2027, 12:00 local time."),
    ("h", "1 Scope of work"),
    ("p", "1.1 The Contractor shall supply a terminal management system for 3 truck loading bays."),
    ("p", "1.2 The system shall provide RFID driver access control at the gate."),
    ("h", "2 Safety"),
    ("p", "2.1 Overfill protection shall be certified to SIL 2 according to IEC 61511."),
    ("p", "2.2 Emergency shutdown shall stop all loading pumps within 5 seconds."),
    ("h", "3 Control system"),
    ("p", "3.1 Controllers shall be redundant with automatic switchover."),
    ("p", "3.2 Cybersecurity shall comply with IEC 62443-3-3 security level 2."),
    ("h", "4 Services"),
    ("p", "4.1 The Contractor shall train 8 operators on site."),
    ("p", "4.2 Factory acceptance testing (FAT) shall be held at the Contractor's works."),
    ("p", "4.3 Operation manuals shall be delivered in English."),
    ("h", "5 Commercial"),
    ("p", "5.1 A warranty of 24 months after site acceptance shall be provided."),
    ("p", "5.2 Spare parts for 2 years of operation shall be quoted separately."),
    ("p", "5.3 Bidders should state their delivery time in weeks."),
]

GOLD_REQUIREMENTS = [
    ("loading bays", ["loading bay"]),
    ("RFID access", ["rfid"]),
    ("SIL 2 overfill", ["sil 2", "sil2", "overfill"]),
    ("ESD 5 seconds", ["5 second", "emergency shutdown", "shutdown"]),
    ("redundant controllers", ["redundan"]),
    ("IEC 62443", ["62443"]),
    ("train 8 operators", ["train"]),
    ("FAT at works", ["factory acceptance", "fat"]),
    ("English manuals", ["english", "manual"]),
    ("24-month warranty", ["warranty"]),
    ("spare parts 2 years", ["spare"]),
    ("delivery time", ["delivery time"]),
]

CHAT = [
    ("When is the bid submission deadline?", ["15 january 2027", "2027-01-15", "15 jan"]),
    ("How many truck loading bays are in scope?", ["3", "three"]),
    ("Which SIL level does the overfill protection need?", ["sil 2", "sil2"]),
    ("Which cybersecurity standard applies?", ["62443"]),
    ("How many operators must be trained?", ["8", "eight"]),
    ("Where is the factory acceptance test held?", ["contractor", "works"]),
    ("How long is the warranty?", ["24"]),
    ("Who is the contact for clarifications?", ["tenders@harbour-terminals.example"]),
]
UNANSWERABLE = [
    "What is the estimated contract value in US dollars?",
    "Which company won the previous jetty contract?",
    "What is the required paint colour of the loading arms?",
]

COMPLIANCE = [
    # (key words to find the requirement, answer, expected verdict family)
    (["redundan"], "We supply redundant controller pairs with automatic, bumpless switchover.", "compliant"),
    (["62443"], "The system is certified to IEC 62443-3-3 security level 2.", "compliant"),
    (["warranty"], "Our standard warranty is 12 months after delivery.", "non_compliant"),
]


def _password(env_file: Path) -> str:
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("YRFP_SEED_ADMIN_PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("YRFP_SEED_ADMIN_PASSWORD not found in the env file")


def _tender_docx() -> bytes:
    doc = Document()
    for kind, text in TENDER:
        if kind == "h":
            doc.add_heading(text, level=1)
        else:
            doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _near_empty_pdf() -> bytes:
    stream = b"BT /F1 11 Tf 72 750 Td (F1) Tj ET"
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [4 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        b"4 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
        b"/Contents 5 0 R >> endobj\n",
        b"5 0 obj << /Length %d >> stream\n" % len(stream) + stream + b"\nendstream endobj\n",
    ]
    body, offsets = b"%PDF-1.4\n", []
    for o in objs:
        offsets.append(len(body))
        body += o
    xref = len(body)
    body += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    body += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    return body + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)


def _wait(fn: Any, done: Any, timeout: float, label: str) -> Any:
    end = time.monotonic() + timeout
    last = None
    while time.monotonic() < end:
        last = fn()
        if done(last):
            return last
        time.sleep(5)
    print(f"timeout waiting for {label}", file=sys.stderr)
    return last


def _has(text: str, words: list[str]) -> bool:
    low = text.lower()
    return any(w in low for w in words)


def run(env_file: Path, base: str) -> dict[str, Any]:
    c = httpx.Client(base_url=f"{base}/api/v1", headers={"X-Requested-With": "yrfp"}, timeout=600)
    c.post("/auth/login", json={"email": "dev.admin@example.com", "password": _password(env_file)}).raise_for_status()
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
    data = {"title": f"{TITLE_PREFIX} {stamp}", "proposalTypes": ["DES-TMS"], "customer": "Fictional Harbour Terminals"}
    files = [
        ("files", ("ITT-EVAL main tender.docx", _tender_docx(), "application/octet-stream")),
        ("files", ("blank scan.pdf", _near_empty_pdf(), "application/pdf")),
    ]
    r = c.post("/rfps", data={"data": json.dumps(data)}, files=files)
    r.raise_for_status()
    rfp = r.json()["rfp"]
    rid = rfp["id"]
    started = time.monotonic()
    out: dict[str, Any] = {"rfp": data["title"], "startedAt": stamp, "base": base}
    print(f"RFP created ({rid}); waiting for processing, summary and extraction ...", flush=True)

    # ------------------------------------------------------------------ summary
    s = _wait(
        lambda: c.get(f"/rfps/{rid}/summary").json(), lambda x: x["status"] in ("ready", "failed"), 900, "summary"
    )
    sd = (s or {}).get("data") or {}
    sol = sd.get("solicitation") or {}
    blob = json.dumps(sd).lower()
    checks = {
        "deadline": ((sol.get("submissionDeadline") or {}).get("dateIso") == "2027-01-15"),
        "contact": "tenders@harbour-terminals.example" in blob,
        "loadingBays": bool(re.search(r"\b(3|three)\b[^.]{0,30}loading bay", blob)),
        "warranty24": "24 month" in blob or "24-month" in blob,
        "noEcho": not ECHO.search(json.dumps(sd)),
    }
    out["summary"] = {
        "status": s.get("status"),
        "model": s.get("model"),
        "provider": s.get("provider"),
        "checks": checks,
        "score": round(sum(checks.values()) / len(checks), 2),
    }
    print("summary:", out["summary"], flush=True)

    # ------------------------------------------------------------------ extraction
    def sections() -> dict[str, Any]:
        return c.get(f"/rfps/{rid}/sections").json()  # type: ignore[no-any-return]

    sl = _wait(sections, lambda x: x["extraction"]["status"] in ("ready", "failed"), 1200, "extraction")
    reqs = [i for i in sl["items"] if i["nodeKind"] != "heading" and i["requirementText"].strip()]
    found = {
        name: any(_has(i["requirementText"] + " " + i["name"], words) for i in reqs)
        for name, words in GOLD_REQUIREMENTS
    }
    shall = [i for i in reqs if " shall " in f" {i['requirementText'].lower()} "]
    mandatory_ok = sum(1 for i in shall if (i.get("requiredLevel") or "") == "mandatory")
    out["extraction"] = {
        "status": sl["extraction"]["status"],
        "model": sl["extraction"].get("model"),
        "provider": sl["extraction"].get("provider"),
        "extracted": len(reqs),
        "gold": len(GOLD_REQUIREMENTS),
        "recall": round(sum(found.values()) / len(found), 2),
        "missed": [k for k, v in found.items() if not v],
        "shallMarkedMandatory": f"{mandatory_ok}/{len(shall)}",
    }
    print("extraction:", out["extraction"], flush=True)

    # ------------------------------------------------------------------ explainers + near-empty guard
    detail = _wait(
        lambda: c.get(f"/rfps/{rid}").json(),
        lambda x: any(f.get("explainer") for f in x["files"] if f["filename"].endswith(".docx")),
        600,
        "explainer",
    )
    main = next(f for f in detail["files"] if f["filename"].endswith(".docx"))
    blank = next((f for f in detail["files"] if f["filename"] == "blank scan.pdf"), None)
    expl = main.get("explainer") or ""
    out["explainer"] = {
        "text": expl[:300],
        "source": main.get("explainerSource"),
        "mentionsSubject": _has(expl, ["tender", "terminal", "jetty", "invitation", "automation"]),
        "noEcho": bool(expl) and not ECHO.search(expl),
    }
    sug = c.post(f"/rfps/{rid}/files/{blank['id']}/explainer/suggest") if blank else None
    out["nearEmptyGuard"] = {
        "blankFileExplainer": (blank or {}).get("explainer"),
        "suggestStatus": sug.status_code if sug is not None else None,
        "suggestCode": (sug.json().get("code") if sug is not None and sug.status_code >= 400 else None),
        "passed": blank is not None and not blank.get("explainer") and sug is not None and sug.status_code == 409,
    }
    print("explainer:", out["explainer"], "\nguard:", out["nearEmptyGuard"], flush=True)

    # ------------------------------------------------------------------ chat
    chat_rows = []
    for q, words in CHAT:
        tid = c.post(f"/rfps/{rid}/chat/threads", json={"title": "AI eval"}).json()["id"]
        t0 = time.monotonic()
        a = c.post(f"/chat/threads/{tid}/messages", json={"question": q}).json().get("answer") or {}
        text = " ".join(a.get("paragraphs") or [a.get("content") or ""])
        ok = a.get("status") == "ok" and _has(text, words) and bool(a.get("citations"))
        chat_rows.append(
            {
                "q": q,
                "ok": ok,
                "status": a.get("status"),
                "cited": len(a.get("citations") or []),
                "echo": bool(ECHO.search(text)),
                "model": a.get("model"),
                "seconds": round(time.monotonic() - t0, 1),
                "answer": text[:240],
            }
        )
    refusals = []
    for q in UNANSWERABLE:
        tid = c.post(f"/rfps/{rid}/chat/threads", json={"title": "AI eval"}).json()["id"]
        a = c.post(f"/chat/threads/{tid}/messages", json={"question": q}).json().get("answer") or {}
        paras = a.get("paragraphs") or []
        flagged = set(a.get("unsupported") or [])
        honest = a.get("status") == "not_found" or (paras and len(flagged) == len(paras)) or _has(
            " ".join(paras) + (a.get("content") or ""), ["not stated", "not specified", "does not", "no information",
                                                         "not mentioned", "not found", "not provided",
                                                         "do not state", "do not say", "do not mention",
                                                         "does not state", "no reference"]
        )  # fmt: skip
        refusals.append({"q": q, "ok": bool(honest), "status": a.get("status"), "answer": " ".join(paras)[:240]})
    out["chat"] = {
        "grounded": f"{sum(r['ok'] for r in chat_rows)}/{len(chat_rows)}",
        "refusals": f"{sum(r['ok'] for r in refusals)}/{len(refusals)}",
        "echo": sum(r["echo"] for r in chat_rows),
        "rows": chat_rows,
        "refusalRows": refusals,
    }
    print("chat:", out["chat"]["grounded"], "refusals:", out["chat"]["refusals"], flush=True)

    # ------------------------------------------------------------------ compliance
    comp_rows = []
    for words, answer, expected in COMPLIANCE:
        sec = next((i for i in reqs if _has(i["requirementText"], words)), None)
        if sec is None:
            comp_rows.append({"requirement": words[0], "ok": False, "note": "requirement not extracted"})
            continue
        c.post(f"/sections/{sec['id']}/responses", json={"body": answer}).raise_for_status()
        rr = c.post(f"/sections/{sec['id']}/compliance/assess")
        if rr.status_code >= 400:
            comp_rows.append({"requirement": words[0], "ok": False, "note": rr.text[:200]})
            continue
        row = _wait(
            lambda sid=sec["id"]: c.get(f"/sections/{sid}/compliance").json(),
            lambda x: not x["running"] and x["row"].get("verdict") is not None,
            600,
            "compliance",
        )
        v = (row or {}).get("row", {}).get("verdict") or {}
        status = v.get("aiStatus")
        ok = (
            (status == "fully_compliant")
            if expected == "compliant"
            else status in ("non_compliant", "partially_compliant")
        )
        comp_rows.append({"requirement": words[0], "expected": expected, "aiStatus": status, "ok": ok,
                          "model": v.get("model"), "reason": (v.get("reason") or "")[:200]})  # fmt: skip
    out["compliance"] = {"correct": f"{sum(r['ok'] for r in comp_rows)}/{len(comp_rows)}", "rows": comp_rows}
    print("compliance:", out["compliance"]["correct"], flush=True)

    c.post(f"/rfps/{rid}/archive")
    out["seconds"] = round(time.monotonic() - started)
    return out


def markdown(res: dict[str, Any]) -> str:
    s, e, ch, co = res["summary"], res["extraction"], res["chat"], res["compliance"]
    lines = [
        f"# AI accuracy evaluation — {res['startedAt']} UTC",
        "",
        f"Fictional gold tender `{res['rfp']}`, live stack `{res['base']}`, {res['seconds']} s.",
        "",
        "| Area | Result | Model / provider |",
        "|---|---|---|",
        f"| Summary | {s['score']:.0%} of checks "
        f"({', '.join(k for k, v in s['checks'].items() if not v) or 'all passed'})"
        f" | {s['model']} / {s['provider']} |",
        f"| Extraction recall | {e['recall']:.0%} of {e['gold']} gold requirements; {e['extracted']} extracted; "
        f"'shall' → mandatory {e['shallMarkedMandatory']}; missed: {', '.join(e['missed']) or 'none'} "
        f"| {e['model']} / {e['provider']} |",
        f"| File explainer | subject named: {res['explainer']['mentionsSubject']}, "
        f"no echo: {res['explainer']['noEcho']}"
        f" | {res['explainer']['source']} |",
        f"| Near-empty guard | {'passed' if res['nearEmptyGuard']['passed'] else 'FAILED'} "
        f"(suggest → {res['nearEmptyGuard']['suggestStatus']} {res['nearEmptyGuard']['suggestCode']}) | no AI call |",
        f"| Chat grounded answers | {ch['grounded']} (prompt echo: {ch['echo']}) | "
        f"{', '.join(sorted({str(r['model']) for r in ch['rows']}))} |",
        f"| Chat honest 'not found' | {ch['refusals']} | |",
        f"| Compliance verdicts | {co['correct']} | {', '.join(sorted({str(r.get('model')) for r in co['rows']}))} |",
        "",
        "## Chat",
        "",
        "| Question | OK | Status | Sources | Seconds |",
        "|---|---|---|---|---|",
        *[
            f"| {r['q']} | {'✔' if r['ok'] else '✘'} | {r['status']} | {r['cited']} | {r['seconds']} |"
            for r in ch["rows"]
        ],
        *[
            f"| {r['q']} *(not in tender)* | {'✔' if r['ok'] else '✘'} | {r['status']} | - | - |"
            for r in ch["refusalRows"]
        ],
        "",
        "## Compliance",
        "",
        "| Requirement | Expected | AI verdict | OK |",
        "|---|---|---|---|",
        *[
            f"| {r['requirement']} | {r.get('expected', '')} | {r.get('aiStatus', r.get('note'))} | "
            f"{'✔' if r['ok'] else '✘'} |"
            for r in co["rows"]
        ],
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("--env", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--markdown", type=Path)
    p.add_argument("--base", default="http://127.0.0.1:8080")
    a = p.parse_args()
    res = run(a.env, a.base)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    if a.markdown:
        a.markdown.write_text(markdown(res), encoding="utf-8")
    print(f"written {a.out}")


if __name__ == "__main__":
    main()
