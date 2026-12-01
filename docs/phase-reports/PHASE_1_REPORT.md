# Phase 1 — Foundation: Completion Report

| | |
|---|---|
| Date | 1 December 2026 |
| Branch | `phase/1-foundation` (local; not pushed) |
| Status | **Complete — awaiting approval to freeze** |
| Scope reference | [DEVELOPMENT_ROADMAP.md](../DEVELOPMENT_ROADMAP.md), Phase 1 |

> All code and configuration are unverified structural drafts. The engineering team stays accountable for validation, SAST and sandbox testing before any merge to staging or production.

## 1. Features implemented

| Area | Delivered |
|---|---|
| Project structure | Repository with `backend/` (API and worker), `gateway/` (AI Gateway), `web/` (SPA), `infra/docker/`, `docs/`, and CI |
| Configuration and secrets | `YRFP_*` environment settings. The app refuses unsafe production settings: short secret key, local login, missing OIDC, insecure cookies or wildcard origins. `.env.example` files only; real `.env` files are git-ignored |
| Database | PostgreSQL 16 + pgvector. Alembic baseline `0001`: tenants, tenant settings, business domains (RSBM, DES), app roles, permissions, role-permission matrix, users, domain memberships, sessions, audit events (append-only trigger) and jobs |
| Authentication | OIDC (authorisation code + PKCE, state/nonce, ID token checked against JWKS; only pre-provisioned users). Local email/password login for dev/test only (argon2id, rate-limited, uniform error message) |
| Sessions and CSRF | Server-side sessions (hashed opaque token, idle and absolute expiry, revoked on logout or deactivation), HttpOnly SameSite=Lax cookie, anti-forgery header and Origin allow-list |
| User management foundation | Users (list with search and pagination, create, edit, activate/deactivate), app roles, business-domain membership. Optimistic concurrency (`If-Match`). Rules: no self role change or self deactivation; the last active Admin is protected |
| Role and permission framework | Emplay's 4 roles × 8 permissions with the live default values, plus 6 Yokogawa permissions. Matrix editable in the UI. Admin lock-out guard. `require_permission` and `Principal.domain_filter()` enforce access in the backend. Out-of-domain resources return 404 |
| Business domains | RSBM/DES seeded. Users see only their own domains. Admins see all, to manage memberships |
| Tenant settings | Brand, responding company (Yokogawa), accent and sidebar colours (applied live), email identity, sign-in domains, invite-only, notifications, feature flags (all off). Validated, versioned and audited |
| Audit | Append-only `audit_events` (DB trigger blocks UPDATE, DELETE and TRUNCATE). Records logins, failed logins, user, permission and settings changes, and jobs. Secrets redacted. Admin audit API |
| Jobs and worker | `jobs` table plus Celery app. A diagnostic job proves the API → queue → worker → DB path. If the queue is unavailable the job is marked failed (never silently dropped) |
| AI Gateway skeleton | Separate service with service-token authentication, a request contract, size limits, `disabled` provider (default: nothing leaves the network) and `mock` (dev/test only), content-free logging |
| Logging and errors | Structured logs with request IDs (no bodies or content). RFC 9457 problem+json errors. Security headers (CSP, nosniff, frame-deny, no-store) |
| API contract | OpenAPI is exported and TypeScript types are generated (`npm run gen:api`). CI fails if they drift |
| Web app | Emplay-style shell: navy/teal sidebar with the exact Emplay navigation, collapsible, filtered by permission; header with domain badges and account menu; sign-in page (SSO button and dev login); Home showing the user's real access; **Manage Users** (table, add/edit modal, status switch, permissions matrix); **Tenant Settings**. Modules for later phases show a "Scheduled for Phase N" page with no fake data. 403 and 404 pages |
| Design system | Button, Input, Select, Field (accessible label, hint and error), Card, PageHeader, Badge, Avatar, Modal (Radix), Switch, Toast, DataTable (TanStack Table, server pagination), Spinner and PageLoader, EmptyState, ErrorState, InlineError |
| Docker Compose | Postgres, Redis, migrate+seed, API, worker, gateway, nginx web. Non-root images, no host DB port. **Written but not executed** (no Docker on this machine) |
| CI | GitHub Actions: gitleaks; backend ruff, format, mypy (strict), bandit, pip-audit, licence gate, pytest with coverage, OpenAPI drift; gateway checks; web audit, type drift, typecheck, lint, tests and build |

## 2. Files created

All files are new; the repository was empty apart from the Phase 0 docs.

- **Root:** `README.md`, `.gitignore`, `.github/workflows/ci.yml`
- **`backend/`:**
  - `pyproject.toml`, `requirements.txt` (runtime lock), `requirements-dev.lock.txt`, `.env.example`, `alembic.ini`, `openapi.json`
  - `alembic/env.py`, `alembic/script.py.mako`, `alembic/versions/0001_baseline.py`
  - `src/yrfp/`:
    - `main.py`, `seed.py`
    - `core/`: config, db, errors, logging, middleware, schemas, security
    - `models/`: tenancy, iam, audit, jobs
    - `auth/`: deps, principal, sessions, oidc, ratelimit, router
    - `iam/`: catalog, schemas, service, router
    - `domains/router.py`, `settings/router.py`, `audit/` (service, router), `jobs/` (service, router), `health/router.py`, `worker/` (celery_app, tasks)
  - `scripts/devdb.py`, `scripts/export_openapi.py`, `scripts/smoke_test.py`
  - `tests/`: conftest, test_auth, test_oidc, test_rbac, test_users, test_domains_settings_audit, test_platform
- **`gateway/`:** `pyproject.toml`, `src/yrfp_gateway/app.py`, `tests/test_gateway.py`
- **`web/`:**
  - `package.json`, `package-lock.json`, `vite.config.ts`, `tsconfig*.json`, `eslint.config.js`, `index.html`
  - `src/`:
    - `main.tsx`, `router.tsx`, `index.css`
    - `api/`: client, types, schema.d.ts
    - `auth/AuthProvider.tsx`, `lib/cn.ts`
    - `layout/`: navigation, Sidebar, Header, AppShell
    - `components/ui/*` (11 components)
    - `pages/`: LoginPage, HomePage, StatusPages, `admin/` (ManageUsersPage, UserFormModal, PermissionsMatrix, TenantSettingsPage, users.api)
    - `test/*` (3 test files and setup)
- **`infra/docker/`:** `compose.yml`, `api.Dockerfile`, `gateway.Dockerfile`, `web.Dockerfile`, `nginx.conf`, `.env.example`
- **`docs/`:** `DECISIONS.md`, `phase-reports/PHASE_1_REPORT.md`

## 3. Files modified

- `docs/DATABASE_DESIGN.md`: replaced `citext` with a functional `lower(email)` unique index (decision D-009).

## 4. Database changes

Migration `0001_baseline` creates 11 tables, the `vector` extension, and the `audit_events_append_only()` function with UPDATE, DELETE and TRUNCATE triggers. Seed data (idempotent; never overwrites edits to the matrix):
- tenant `yokogawa` and its tenant settings;
- domains RSBM and DES;
- 4 roles, 14 permissions and the default matrix.

## 5. API (all under `/api/v1`)

- **Public:** `GET /health/live`, `GET /health/ready`, `GET /auth/config`, `POST /auth/login` (dev/test only), `POST /auth/logout`, `GET /auth/oidc/login`, `GET /auth/oidc/callback`.
- **Authenticated:**
  - `GET /auth/me`, `GET /domains`, `GET /settings/tenant`, `GET /jobs/{id}`
  - `PATCH /settings/tenant` *(manage_settings)*
  - `POST /system/diagnostic-job` *(manage_settings)*
  - `GET /audit` *(view_audit)*
  - `GET|POST /users`, `GET|PATCH /users/{id}`, `PUT /users/{id}/domains`, `GET /roles`, `GET|PUT /permissions` *(manage_users)*

## 6. Tests executed and results (1 Dec 2026, this workstation)

| Suite | Result |
|---|---|
| Backend pytest: 63 tests against real PostgreSQL 16 + pgvector; schema built by running the Alembic migration | **63 passed**, statement coverage **94%** |
| Backend static checks: ruff lint and format, mypy `--strict`, bandit (medium and high) | **All clean** |
| Backend dependencies: pip-audit on runtime lock; licence scan | **No known vulnerabilities**. Only copyleft licence: LGPL-3.0 `psycopg` (dynamic use; acceptable) |
| Gateway pytest, ruff, mypy | **10 passed**, clean |
| Web: Vitest (API client, navigation and permission filtering, design-system accessibility), `tsc`, ESLint, production build | **17 passed**, clean, build OK |
| Web dependency audit | **0 vulnerabilities** (Vitest upgraded to 5.1 to remove dev-tool advisories) |
| End-to-end smoke test (`scripts/smoke_test.py`) against the running stack through the Vite proxy | **17/17 checks passed** |

Highlights of what the tests prove:
- every non-public endpoint returns 401 without a session (enumerated from OpenAPI);
- non-admins get 403 on user management;
- permission changes take effect on existing sessions;
- the Admin lock-out and last-Admin guards hold;
- deactivating a user revokes their sessions;
- idle and absolute expiry, logout replay protection and the login rate limit all work;
- CSRF rejects a missing header and a foreign origin;
- OIDC rejects a state mismatch, nonce mismatch, foreign-signed token or unprovisioned user;
- the audit log rejects UPDATE, DELETE and TRUNCATE;
- domain filtering works in SQL;
- production configuration validation holds.

## 7. Known issues and gaps

1. **Docker Compose and Dockerfiles were not executed.** Docker is not installed on this workstation. They need a first run on a Docker host.
2. **CI has not run.** The repository has no remote yet, so the workflow is untested on GitHub.
3. **The UI was not visually checked in the browser pane.** The pane was hidden during this session. UI behaviour is covered by unit tests and the HTTP smoke test. Please do the manual check in §8.
4. **OIDC is tested only against a fake IdP.** It needs a test tenant of Entra ID or Okta (Q-02).
5. The login rate limiter is in-process: one API instance only (D-001).
6. Playwright browser e2e tests start in Phase 2, per the roadmap.
7. MinIO, ClamAV, the converter and Mailpit are not in Compose yet. They are added in the phases that use them.
8. Notification emails, Send-feedback and the "My RFPs" home view are not in Phase 1 scope.
9. The TestClient emits a Starlette deprecation warning recommending `httpx2`. It does not affect behaviour; track it with the next dependency refresh.

## 8. Manual testing instructions

1. Start the stack as described in `README.md` → *Local development*.
   - Dev data lives in `.devdata/`.
   - Credentials live in `backend/.env` (git-ignored).
2. Open http://127.0.0.1:5173 and sign in with the seeded admin email and the password from `backend/.env`.
3. Check the sidebar order: Home, RFPs, Content Library, Assignments, Dashboard (Usage and Impact, Win-Loss Analysis), RFP Settings (Export Templates, RFP Eval Instructions, Manage Users, Tenant Settings, Tag Vocabulary). Collapse and expand it.
4. **RFP Settings → Manage Users:**
   1. Add a Team Member with the DES domain only.
   2. Edit them.
   3. Toggle their status.
   4. Search for them.
   5. In the Permissions matrix, confirm that the Admin "Manage Users" switch is locked.
5. **Tenant Settings:**
   1. Change the accent or sidebar colour and save. The shell recolours.
   2. Enter an invalid colour and check the error message.
6. Sign out. Sign in as the new user; this needs a password, which is only possible in dev via the API.
   - Dashboard and RFP Settings are hidden.
   - Opening `/settings/users` directly shows "no access", and the API returns 403.
7. Open RFPs, Content Library and the other later-phase modules. Each shows "Scheduled for Phase N".

## 9. Regression testing

Phase 1 is the first implementation phase, so there are no earlier modules to regress against. The Phase 0 documents were changed only as listed in §3. The full suites above are the regression baseline for Phase 2.

## 10. Approval requested

Please review and approve so Phase 1 can be **frozen**. Phase 2 (Home and RFP Management) will not start until you approve.
