"""External tools: Tesseract OCR and LibreOffice conversion (installed in the Docker worker image).

Both run as separate processes with timeouts, on copies of the file in a private temporary directory. When a
tool is not installed (e.g. a developer laptop) the pipeline records why a file or page could not be processed
instead of failing silently.
"""

from __future__ import annotations

import shutil
import subprocess  # nosec B404 - fixed argument lists, no shell
import tempfile
from pathlib import Path

from yrfp.core.config import Settings


def tool_available(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def ocr_png(png: bytes, settings: Settings) -> str:
    """OCR one page image with Tesseract (English + OSD defaults)."""
    exe = shutil.which(settings.tesseract_cmd)
    if exe is None:
        raise FileNotFoundError("tesseract")
    with tempfile.TemporaryDirectory(prefix="yrfp-ocr-") as tmp:
        src = Path(tmp) / "page.png"
        src.write_bytes(png)
        proc = subprocess.run(  # noqa: S603 - fixed executable path and arguments
            [exe, str(src), "stdout", "--psm", "3"],
            capture_output=True,
            timeout=settings.conversion_timeout_seconds,
            check=False,
        )
    if proc.returncode != 0:
        raise RuntimeError("tesseract failed")
    return proc.stdout.decode("utf-8", "replace")


def convert_legacy(data: bytes, source_ext: str, target_ext: str, settings: Settings) -> bytes:
    """Convert .doc -> .docx or .xls -> .xlsx with headless LibreOffice."""
    exe = shutil.which(settings.soffice_cmd)
    if exe is None:
        raise FileNotFoundError("soffice")
    with tempfile.TemporaryDirectory(prefix="yrfp-conv-") as tmp:
        src = Path(tmp) / f"input.{source_ext}"
        src.write_bytes(data)
        profile = Path(tmp) / "profile"
        proc = subprocess.run(  # noqa: S603 - fixed executable path and arguments
            [
                exe,
                f"-env:UserInstallation=file:///{profile.as_posix().lstrip('/')}",
                "--headless",
                "--norestore",
                "--convert-to",
                target_ext,
                "--outdir",
                tmp,
                str(src),
            ],
            capture_output=True,
            timeout=settings.conversion_timeout_seconds,
            check=False,
        )
        out = Path(tmp) / f"input.{target_ext}"
        if proc.returncode != 0 or not out.exists():
            raise RuntimeError("conversion failed")
        return out.read_bytes()
