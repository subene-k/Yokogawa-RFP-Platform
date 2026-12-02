"""PDF rendition of an exported DOCX (worker image: LibreOffice + python3-uno).

Preferred path: ``uno_pdf.py`` under the system Python refreshes the table of contents, then writes the PDF.
Fallback (no ``python3-uno``): ``soffice --convert-to pdf`` — the table of contents then shows the template's old
entries, which is reported. Without LibreOffice (developer laptops) the PDF is "unavailable"; the DOCX is unaffected.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from yrfp.core.config import Settings

SYSTEM_PYTHON = "/usr/bin/python3"
TIMEOUT_SECONDS = 300


@dataclass
class PdfResult:
    data: bytes | None
    status: str  # ready | failed | unavailable
    note: str | None = None


def available(settings: Settings) -> bool:
    return shutil.which(settings.soffice_cmd) is not None


def _uno_ok() -> bool:
    if not Path(SYSTEM_PYTHON).exists():
        return False
    try:
        proc = subprocess.run(  # noqa: S603 - fixed interpreter and arguments
            [SYSTEM_PYTHON, "-I", "-c", "import uno"], capture_output=True, timeout=30, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def to_pdf(docx: bytes, settings: Settings) -> PdfResult:
    exe = shutil.which(settings.soffice_cmd)
    if exe is None:
        return PdfResult(None, "unavailable", "LibreOffice is not installed on this server.")
    with tempfile.TemporaryDirectory(prefix="yrfp-pdf-") as tmp:
        src = Path(tmp) / "export.docx"
        dst = Path(tmp) / "export.pdf"
        profile = Path(tmp) / "profile"
        src.write_bytes(docx)
        note = None
        try:
            if _uno_ok():
                script = Path(__file__).with_name("uno_pdf.py")
                subprocess.run(  # noqa: S603 - fixed interpreter, script and temp paths
                    [SYSTEM_PYTHON, "-I", str(script), exe, str(src), str(dst), profile.as_posix()],
                    capture_output=True,
                    timeout=TIMEOUT_SECONDS,
                    check=False,
                )
            if not dst.exists():
                note = "Table of contents not refreshed in the PDF (open the DOCX in Word to update it)."
                subprocess.run(  # noqa: S603 - fixed executable and arguments
                    [
                        exe,
                        f"-env:UserInstallation=file:///{profile.as_posix().lstrip('/')}",
                        "--headless",
                        "--norestore",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        tmp,
                        str(src),
                    ],
                    capture_output=True,
                    timeout=TIMEOUT_SECONDS,
                    check=False,
                )
        except subprocess.TimeoutExpired:
            return PdfResult(None, "failed", "PDF conversion timed out.")
        if not dst.exists() or dst.stat().st_size == 0:
            return PdfResult(None, "failed", "PDF conversion failed.")
        return PdfResult(dst.read_bytes(), "ready", note)
