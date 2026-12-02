"""Write the three fictional sample export templates (Q-23 default) to a folder, for upload in Settings → Export
Templates. Usage: ``python backend/scripts/make_sample_templates.py [output-folder]`` (default
``samples/export-templates``)."""

from __future__ import annotations

import sys
from pathlib import Path

from yrfp.export.samples import SAMPLES


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "samples/export-templates")
    out.mkdir(parents=True, exist_ok=True)
    for name, build in SAMPLES.items():
        (out / name).write_bytes(build())
        print(f"wrote {out / name}")


if __name__ == "__main__":
    main()
