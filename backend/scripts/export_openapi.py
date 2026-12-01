"""Write the API's OpenAPI schema to backend/openapi.json (consumed by `npm run gen:api` in web/).

CI regenerates it and fails if the committed copy (or the generated TypeScript) differs.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("YRFP_SECRET_KEY", "openapi-export-only")
os.environ.setdefault("YRFP_ENV", "dev")

from yrfp.main import create_app


def main() -> None:
    out = Path(__file__).resolve().parents[1] / "openapi.json"
    out.write_text(json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
