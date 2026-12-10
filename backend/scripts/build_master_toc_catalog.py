"""Build the DES-TMS master proposal catalogue (Phase 12) from the client's Master Proposal TOC (final).docx.

Usage (from backend/):
    ..\\.venv\\Scripts\\python scripts\\build_master_toc_catalog.py "<DES TMS - Master Proposal TOC (final).docx>"

Writes ``src/yrfp/outline/catalog/des_tms_v1.json``: every TOC entry (number, title, level, core/conditional, trigger
codes, master codes, owners, content source, evidence), the master-code legend and the primary section that answers
each code. The JSON is committed (D-118) so every server gets it through CI/CD; re-run this script only when the
client issues a new TOC, and bump the catalogue version.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import docx

OUT = Path(__file__).resolve().parents[1] / "src" / "yrfp" / "outline" / "catalog" / "des_tms_v1.json"

OWNER_ROLES = {
    "proposal manager": "proposal_manager",
    "solution engineer": "solution_engineer",
    "project manager": "project_manager",
    "resource manager": "resource_manager",
    "service manager": "service_manager",
    "commercial": "commercial",
    "legal": "legal",
}

# Primary section that answers a tender requirement tagged with each master code. A code may be listed against
# several sections in the TOC (e.g. H1.2 in 1.3, 3.1, 8 and 8.1); the requirement is answered in exactly one.
# None = the clause is answered in the compliance table only (instructions to bidders, site conditions) - it is
# not "unmapped". R codes are response-only and never tag tender text.
PRIMARY: dict[str, str | None] = {
    "A1": None,
    "A1.1": "App. C",
    "A2": "1.4",
    "A3": "6",
    "A3.1": "6.1",
    "A3.2": "6.2",
    "A4": "7",
    "A4.3": "App. D",
    "A5": "6.4",
    "A6": "8",
    "A6.1": "8.4",
    "A6.2": "1.4",
    "A6.3": "8.2",
    "A7": "3.8",
    "B1": "1.1",
    "B1.2": "3.6",
    "B2": "4",
    "B2.2": "4.3",
    "B2.3": "3.4",
    "B3": "2.10",
    "B3.1": "2.9",
    "B3.2": "2.10",
    "B3.3": "2.11",
    "B4": "1.5",
    "B5": "1.6",
    "B6": None,
    "C1": "2.1",
    "C2": "2.7",
    "C3": "4.1",
    "C4": "2.7",
    "C5": "4.2",
    "C6": "2.7",
    "C7": "2.7",
    "C8": "2.7",
    "C9": "2.1",
    **{f"D{i}": f"2.4.{i}" for i in range(1, 17)},
    "D17": "2.3",
    **{f"E{i}": "2.5" for i in range(1, 6)},
    "F1": "2.6",
    "F2": "2.6",
    "F3": "2.6",
    "G1": "2.8",
    "H1": "3",
    "H1.1": "3.1",
    "H1.2": "8.1",
    "H1.3": "3.2",
    "H2": "3.3",
    "H3": "3.3",
    "H4": "4.4",
    "H4.3": "3.6",
    "H5": "4.5",
    "H6": "3.4",
    "H7": "3.5",
    "H8": "3.7",
    "H9": "4.6",
    "H10": "5.1",
    "H10.1": "5.1",
    "H11": "5",
    "H11.1": "5.2",
    "H11.2": "5.4",
    "X1": "9",
    "X2": "9",
    "X3": "9",
    "X4": "9",
    "U1": None,
    "U2": None,
    "U3": None,
    **{f"R{i}": None for i in range(1, 10)},
}

# Extra trigger codes beyond the ones named in 'When included' (client note: data migration is H4.3 too).
EXTRA_TRIGGERS = {"3.6": ["H4.3"], "9": ["X1", "X2", "X3", "X4"]}
# Removal rules the TOC states in words.
REMOVAL = {"2.9": "assumptions_or_deviations_forbidden"}

CODE_RE = re.compile(r"\b([A-HRUX]\d{1,2}(?:\.\d{1,2})?)(?:\s*-\s*([A-HRUX]?\d{1,2}))?\b")


def expand(text: str) -> list[str]:
    out: list[str] = []
    for m in CODE_RE.finditer(text or ""):
        first, last = m.group(1), m.group(2)
        if last and "." not in first:
            letter = first[0]
            hi = int(last.lstrip(letter))
            out.extend(f"{letter}{i}" for i in range(int(first[1:]), hi + 1))
        else:
            out.append(first)
    seen: list[str] = []
    for c in out:
        if c not in seen:
            seen.append(c)
    return seen


def owners(text: str) -> list[str]:
    roles = []
    for part in re.split(r"\s*\+\s*", text.lower()):
        key = OWNER_ROLES.get(part.strip())
        if key and key not in roles:
            roles.append(key)
    return roles or ["proposal_manager"]


def level(number: str) -> int:
    if not number or number.startswith("App"):
        return 1
    return number.count(".") + 1


def main(path: str) -> None:
    d = docx.Document(path)
    toc, _matrix, _tenders, legend = d.tables[:4]
    sections = []
    for row in toc.rows[1:]:
        c = [cell.text.strip() for cell in row.cells]
        number, title = c[0], re.sub(r"\[[a-z]\]$", "", c[1]).strip()
        if not number:
            continue  # cover page row: rendered from the template, always present
        include = c[2].lower()
        triggers: list[str] = []
        if include == "conditional":
            triggers = expand(" ".join(re.findall(r"\(([^)]*)\)", c[3]))) or expand(c[4])
            triggers = [t for t in triggers if not t.startswith(("U", "R"))]
        triggers += [t for t in EXTRA_TRIGGERS.get(number, []) if t not in triggers]
        sections.append(
            {
                "number": number,
                "title": title,
                "level": level(number),
                "include": include,
                "when": c[3],
                "triggers": triggers,
                "codes": expand(c[4]),
                "owners": owners(c[5]),
                "source": c[6],
                "evidence": c[7],
                "removal": REMOVAL.get(number),
                "keywordTrigger": None,
            }
        )
    # 4.2.1 Third-Party Software and Licences: client note on the TOC (BAPCO lists it separately).
    idx = next(i for i, s in enumerate(sections) if s["number"] == "4.2")
    sections.insert(
        idx + 1,
        {
            "number": "4.2.1",
            "title": "Third-Party Software and Licences",
            "level": 3,
            "include": "conditional",
            "when": (
                "Third-party software or licences are part of the offer "
                "(client note on the TOC; BAPCO lists them separately)"
            ),
            "triggers": [],
            "keywordTrigger": {"codes": ["C5", "C3"], "pattern": "third[- ]party"},
            "codes": ["C5"],
            "owners": ["solution_engineer"],
            "source": "Engineering (third-party packages, licence counts) + Standard (package description)",
            "evidence": "client note",
            "removal": None,
        },
    )
    codes = []
    for row in legend.rows[1:]:
        c = [cell.text.strip() for cell in row.cells]
        for i in range(0, 6, 2):
            if c[i]:
                codes.append({"code": c[i], "subject": c[i + 1], "group": c[i][0]})
    known = {s["number"] for s in sections}
    for code in (x["code"] for x in codes):
        if code not in PRIMARY:
            raise SystemExit(f"No primary section for master code {code}")
        target = PRIMARY[code]
        if target is not None and target not in known:
            raise SystemExit(f"Primary section {target} for {code} is not in the TOC")
    groups = {
        "A": "Tender administration & commercial",
        "B": "Project context & scope",
        "C": "System architecture & infrastructure",
        "D": "TMS functional requirements",
        "E": "Interfaces & integration",
        "F": "Cyber security & IT operations",
        "G": "HMI & user interface",
        "H": "Project execution & services",
        "R": "Response-only sections (Yokogawa proposal structure)",
        "X": "Adjacent scope (outside TMS core)",
        "U": "Unmapped & new requirements",
    }
    data = {
        "id": "des-tms",
        "version": 1,
        "name": "DES TMS Master Proposal TOC",
        "proposalType": "DES-TMS",
        "issued": "2026-12-07",
        "groups": groups,
        "codes": codes,
        "primary": {k: v for k, v in PRIMARY.items()},
        "sections": sections,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(sections)} sections, {len(codes)} codes -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
