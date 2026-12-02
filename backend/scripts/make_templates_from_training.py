"""Build export templates from the Yokogawa training-pack proposals (D-091) into a git-ignored folder.

    python backend/scripts/make_templates_from_training.py [docs-folder] [output-folder]

Defaults: docs ``../Docs`` (read-only reference), output ``customer-data/templates``. The output is derived from real
Yokogawa documents: keep it out of Git and upload it in Settings → Export Templates (chapter depth 2).
"""

from __future__ import annotations

import sys
from pathlib import Path

from yrfp.export import skeleton

DES = Path("DES/Training Pack DES")
TMS = DES / "TMS - Training/01. BAPCO TMS Project/TLS-20-14-016 BAPCO Sitra Marketing Terminal TMS R3_Unpriced.docx"
BLEND = DES / "Blending - Training/04. Taneco Gasoline Blending/AMB-15-13-018 Gasoline Blending for Taneco R8.pdf"


def main() -> None:
    docs = Path(sys.argv[1] if len(sys.argv) > 1 else "../Docs")
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "customer-data/templates")
    out.mkdir(parents=True, exist_ok=True)

    tms, stats = skeleton.from_docx(
        (docs / TMS).read_bytes(),
        replacements={
            "Terminal Management System for BAPCO Terminal Truck Loading Project": "<<Tender Title>>",
            "BAPCO Sitra Marketing Terminal TMS": "<<Tender Title>>",
            "BAPCO Terminal": "<<Customer>>",
            "BAPCO": "<<Customer>>",
            "TLS-20-14-016": "<<Yokogawa Ref>>",
            "00771551": "<<YODA ID>>",
            "21 Oct 2025": "<<Date>>",
        },
        keep_chapters=["TMS Solution Overview", "Software Warranty & Annual Maintenance Contract"],
    )
    (out / "DES-TMS proposal template (TLS structure).docx").write_bytes(tms)
    print("TMS (TLS-20-14-016 structure):", stats)

    blend, stats2 = skeleton.from_pdf_toc(
        (docs / BLEND).read_bytes(),
        replacements={"TANECO": "<<Customer>>"},
        document_title="Gasoline Blending Automation System Proposal",
    )
    (out / "DES-Blending proposal template (AMB structure).docx").write_bytes(blend)
    print("Blending (AMB-15-13-018 structure):", stats2)


if __name__ == "__main__":
    main()
