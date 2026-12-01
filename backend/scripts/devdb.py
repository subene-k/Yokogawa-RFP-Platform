"""Start a local PostgreSQL 16 + pgvector for development WITHOUT Docker (uses the `pgserver` wheel).

    python scripts/devdb.py [data_dir]

Prints the connection URL and keeps running until Ctrl+C. Development/test only.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pgserver


def main() -> None:
    data_dir = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / ".devdata" / "pg")
    data_dir.mkdir(parents=True, exist_ok=True)
    srv = pgserver.get_server(str(data_dir), cleanup_mode="stop")
    srv.psql("CREATE EXTENSION IF NOT EXISTS vector;")
    uri = srv.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    print(f"YRFP_DATABASE_URL={uri}", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
