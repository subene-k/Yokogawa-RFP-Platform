# Yokogawa AI RFP Management Platform

An enterprise, AI-assisted RFP (tender) response platform for Yokogawa's **RSBM** and **DES** business domains. Its functionality is modelled on the Emplay RFP Platform.

**Status:** Phase 2 (Home and RFP management) is delivered. See [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md) and [docs/phase-reports/](docs/phase-reports/).

## Repository layout

| Path | Contents |
|---|---|
| `backend/` | FastAPI API, Celery worker tasks, SQLAlchemy models, Alembic migrations, tests |
| `gateway/` | AI Gateway service: the only component allowed to hold model credentials |
| `embedder/` | Self-hosted embedding service (BAAI bge-m3), called only by the gateway; the model runtime is installed in its Docker image |
| `web/` | React + TypeScript + Vite + Tailwind + TanStack front end |
| `infra/docker/` | Docker Compose stack, Dockerfiles, nginx config |
| `docs/` | Phase 0 discovery and design documents, decision log, phase reports |
| `.github/workflows/` | CI: lint, types, tests, security and licence scans, contract drift |

## Local development (no Docker required)

Prerequisites: Python 3.12 and Node.js 22 or newer.

### 1. One-time setup

Run these from the repository root:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r backend\requirements-dev.lock.txt
.venv\Scripts\python -m pip install --no-deps -e backend -e gateway
npm --prefix web ci
```

### 2. Start a local PostgreSQL 16 with pgvector

This uses an embedded PostgreSQL server; nothing is installed system-wide. Leave the command running and copy the `YRFP_DATABASE_URL` it prints.

```powershell
.venv\Scripts\python backend\scripts\devdb.py
```

### 3. Configure the backend

1. Copy `backend\.env.example` to `backend\.env`.
2. Set `YRFP_DATABASE_URL` to the URL printed in step 2.
3. Set `YRFP_SECRET_KEY` to a random value.
4. Set `YRFP_SEED_ADMIN_PASSWORD` to a password of 12 or more characters.

### 4. Create the schema and the first admin

Run these from `backend\`, with the variables from `backend\.env` loaded into your shell:

```powershell
..\.venv\Scripts\python -m alembic upgrade head
```

```powershell
..\.venv\Scripts\python -m yrfp.seed --admin-email you@example.com --admin-name "Your Name"
```

### 5. Start the API and the web app

In `backend\`:

```powershell
..\.venv\Scripts\python -m uvicorn --factory yrfp.main:create_app --host 127.0.0.1 --port 8000
```

In `web\`:

```powershell
npx vite --host 127.0.0.1 --port 5173
```

Then open http://127.0.0.1:5173.

### Browser end-to-end tests

Prerequisites:
- the stack must be running;
- Playwright drives your installed Google Chrome, so no browser download is needed.

From `web\`, this sets `E2E_ADMIN_PASSWORD` to the dev admin password from `backend\.env` and runs the tests:

```powershell
$env:E2E_ADMIN_PASSWORD = ((Get-Content ..\backend\.env | Select-String '^YRFP_SEED_ADMIN_PASSWORD=') -split '=', 2)[1]; npm run e2e
```

### Smoke test

With the stack running, run this from `backend\`:

```powershell
..\.venv\Scripts\python scripts\smoke_test.py http://127.0.0.1:5173
```

## Docker Compose

1. Copy `infra\docker\.env.example` to `infra\docker\.env` and fill in the values.
2. Start the stack:

```powershell
docker compose -f infra\docker\compose.yml up --build
```

3. Open http://localhost:8080.

The `migrate` service applies migrations and seeds reference data. To create the first admin:

```powershell
docker compose -f infra\docker\compose.yml run --rm api python -m yrfp.seed --admin-email you@example.com
```

### Loading a document folder into the Content Library

```powershell
$env:YRFP_SEED_ADMIN_PASSWORD = "<dev admin password>"
.venv\Scripts\python backend\scripts\import_library.py "D:\path\to\pack" --domain DES --type DES-TMS --library-folder "Training Pack DES/TMS - Training" --approve-pattern "^[^/]+/TLS-" --dry-run
```

Remove `--dry-run` to load. Files go through the normal upload API (scan, duplicate check, audit). Indexing runs in
the `library-bulk-worker` service; `docker compose -f infra\docker\compose.yml stop library-bulk-worker` pauses a long load (browser uploads keep being indexed by `library-worker`).

### Notification e-mail (dev)

The Docker stack includes **Mailpit**, a local test mailbox: every notification e-mail lands at http://127.0.0.1:8025
and nothing leaves the machine. Set `YRFP_SMTP_HOST` (and port / STARTTLS / sender) in `infra/docker/.env` for a real
relay; an empty `YRFP_SMTP_HOST=` keeps notifications in-app only.

### Browser tests and AI mode

The stack can run with live AI (`YRFP_GW_PROVIDER=anthropic`). Browser tests that check the mock provider's fixed answers
are skipped unless `E2E_AI=mock` is set and the gateway runs `YRFP_GW_PROVIDER=mock`, so normal test runs never bill AI.

## Tests and checks

| Area | Commands (from the area's folder) |
|---|---|
| Backend | `pytest` · `ruff check src tests alembic` · `mypy src` · `bandit -r src -ll` |
| Gateway | `pytest` · `ruff check src tests` · `mypy src` |
| Web | `npm run typecheck` · `npm run lint` · `npm test` · `npm run build` |

When you change the API, regenerate the client types:

1. From `backend\`, run `python scripts/export_openapi.py`.
2. From `web\`, run `npm run gen:api`.

## Security rules

- Never commit secrets, `.env` files or customer tender documents. Use fictional data only.
- Local password login is for development and testing only. Staging and production require OIDC single sign-on, and the API refuses to start otherwise.
- All AI calls go through the AI Gateway.
- Permissions are enforced in the backend. Hiding a control in the UI is never the protection.

## Disclaimer

All code and configuration are drafts. The engineering team is responsible for validation, SAST and sandbox testing before any merge to staging or production.
