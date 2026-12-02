"""DOCX → PDF with LibreOffice, refreshing the table of contents and fields first.

Run with the **system** Python that has the ``uno`` module (Debian package ``python3-uno``), not the app's virtual
environment::

    /usr/bin/python3 -I uno_pdf.py <soffice> <input.docx> <output.pdf> <profile-dir>

Standalone on purpose (standard library + uno only). Exit code 0 = PDF written.
"""

import contextlib
import os
import subprocess
import sys
import time


def main() -> int:
    soffice, src, dst, profile = sys.argv[1:5]
    import uno
    from com.sun.star.beans import PropertyValue

    pipe = f"yrfp_pdf_{os.getpid()}"
    proc = subprocess.Popen(  # noqa: S603 - fixed executable and arguments
        [
            soffice,
            "-env:UserInstallation=file://" + profile,
            "--headless",
            "--invisible",
            "--norestore",
            "--nologo",
            f"--accept=pipe,name={pipe};urp;",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        ctx = None
        for _ in range(120):
            try:
                ctx = resolver.resolve(f"uno:pipe,name={pipe};urp;StarOffice.ComponentContext")
                break
            except Exception:  # noqa: BLE001 - office still starting
                time.sleep(0.5)
        if ctx is None:
            return 3
        desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)

        def prop(name: str, value: object) -> object:
            p = PropertyValue()
            p.Name, p.Value = name, value
            return p

        doc = desktop.loadComponentFromURL(uno.systemPathToFileUrl(src), "_blank", 0, (prop("Hidden", True),))
        try:
            indexes = doc.getDocumentIndexes()
            for i in range(indexes.getCount()):
                indexes.getByIndex(i).update()
            doc.getTextFields().refresh()
            doc.storeToURL(uno.systemPathToFileUrl(dst), (prop("FilterName", "writer_pdf_Export"),))
        finally:
            doc.close(True)
        with contextlib.suppress(Exception):  # the bridge drops when office exits
            desktop.terminate()
        return 0
    finally:
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
