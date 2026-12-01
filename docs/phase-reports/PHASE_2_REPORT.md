# Phase 2 — Home and RFP Management: Completion Report

| | |
|---|---|
| Date | 1 December 2026 |
| Branch | `phase/2-rfp-management` (local; not pushed). Phase 1 is frozen on `main`, tag `phase-1-frozen`. |
| Status | **Complete — awaiting approval to freeze** |
| Scope reference | [DEVELOPMENT_ROADMAP.md](../DEVELOPMENT_ROADMAP.md), Phase 2 |

> All code and configuration are unverified structural drafts. The engineering team stays accountable for validation, SAST and sandbox testing before any merge to staging or production.

## 1. Features implemented

| Area | Delivered |
|---|---|
| **Home dashboard** | Emplay's four tiles (New, In Progress, Ready to Export, Due this week) plus total and overdue, computed in SQL over the RFPs the user may see (archived excluded). Quick actions are filtered by permission. Recent activity shows the last 15 RFPs, each with domain and status badge. |
| **RFP list** | Columns: title (with reference), customer, domain, status and outcome, due date with an overdue/"due in N days" badge, owner, file count, created. Search covers title, customer and reference. Filters: status, domain, "My RFPs", archived. Sorts: newest/oldest, deadline, recently updated, title. Server-side pagination. Empty and error states. |
| **New RFP** | Title, **business domain** (only the user's own domains), customer/issuer, vertical, reference number, tender type, submission deadline, owner (users in that domain) and brief. Multi-file drag and drop with a "main document" selector. The response lists any rejected files and the reason for each. |
| **RFP detail** | Header with title, customer, vertical, reference, due date, domain and status badges, owner and audit line. Actions depend on what the user can do: Edit, Mark as submitted, Reopen, Record outcome, Archive/Restore. Emplay's seven tabs: **Summary** (RFP information, brief, team) and **Assets** work now. Requirements, Compliance, Export, Chat and Settings show their planned phase. |
| **Edit RFP** | Every field except the domain, which cannot be changed (D-019). Owner change. Optimistic concurrency (`If-Match`) and an audit trail showing the field-level changes. |
| **Team** | The owner plus contributors and reviewers, limited to users in the RFP's domain. The owner cannot be removed, only replaced. Every change is audited. |
| **Assets (tender files)** | Main document, locked. Tender files, each with a role (tender file, knowledge-base or reference only), an "extract requirements" flag, a "superseded" flag and remove (soft). Add files. Download (always as an attachment). Scan status shown on every file. |
| **Upload security** | Content-based type detection: extension and magic bytes must agree. Allow-listed formats only. Executables and macro-enabled Office files rejected. Size limit. Sanitised display names. Opaque storage keys. ClamAV scanning, fail-closed, and required in production. |
| **Status and outcome** | Deterministic state machine: the system moves statuses except "mark as submitted" and "reopen", which users do. An outcome (won, lost, no decision, with reason) can be recorded once submitted. |
| **Access control** | Visibility and management rules (D-020), enforced in SQL. Other domains and other teams' RFPs return 404. Two new permissions, `view_all_rfps` and `manage_rfps`, appear in the matrix. |
| **Phase 1 fixes found by the new browser tests** | (1) A sign-in redirect loop: the login page redirected twice. (2) A sign-out redirect loop with a growing `redirect=` value. (3) The sidebar's "Main navigation" label was on the wrong element. (4) Width classes on selects were overridden; `cn()` now resolves this with `tailwind-merge`. All four are fixed and covered by tests. |

## 2. Files created

- **Backend:**
  - `src/yrfp/models/rfp.py`
  - `src/yrfp/files/` (storage, validation, scanner)
  - `src/yrfp/rfps/` (access, files, schemas, service, status, router)
  - `src/yrfp/home/router.py`
  - `alembic/versions/0002_rfp_management.py`
  - `tests/factories.py`, `tests/test_rfps.py`, `tests/test_rfp_files.py`
- **Web:**
  - `src/lib/rfp.ts`
  - `src/components/rfp/` (RfpBadges, FileDropzone)
  - `src/pages/rfps/` (rfps.api, RfpListPage, NewRfpModal, RfpDetailPage, EditRfpModal, AssetsTab)
  - `src/test/rfp.test.tsx`
  - `playwright.config.ts`, `e2e/rfp-management.spec.ts`, `e2e/phase1-regression.spec.ts`
- **Docs:** `docs/phase-reports/PHASE_2_REPORT.md`

## 3. Files modified (dependency check done before each change)

| File | Change | Impact on frozen Phase 1 |
|---|---|---|
| `core/config.py` | Storage, upload and ClamAV settings. **Production now requires `virus_scan=clamav`.** | Phase 1 config test baseline updated to include `virus_scan` (the only Phase 1 test changed) |
| `iam/catalog.py` | +2 permissions | Seed adds them without overwriting matrix edits |
| `models/__init__.py`, `main.py` | Register the new models and routers | None |
| `pyproject.toml`, `requirements*.txt` | + `python-multipart` (Apache-2.0) | None |
| `tests/conftest.py` | Truncate the RFP tables; per-test temporary storage | None |
| `scripts/smoke_test.py` | +6 RFP checks | None |
| `web/src/pages/HomePage.tsx` | Phase 1 placeholder replaced by the real dashboard | Intended |
| `web/src/pages/LoginPage.tsx`, `layout/AppShell.tsx`, `layout/Sidebar.tsx`, `lib/cn.ts` | The Phase 1 defect fixes in §1 | Regression tested in a browser |
| `web/src/router.tsx`, `layout/navigation.ts` | RFP routes; RFPs is no longer "pending" | None |
| `web/src/api/client.ts`, `api/types.ts`, `api/schema.d.ts`, `backend/openapi.json` | `apiUpload`, RFP types, regenerated contract | Additive only |
| `web/package.json`, `vite.config.ts` | + `tailwind-merge` (MIT), `@playwright/test` (Apache-2.0); Vitest include pattern | None |
| `infra/docker/*` | ClamAV service, shared file-storage volume | Compose still not executed |
| `.gitignore`, `docs/DECISIONS.md` (D-013 to D-020), `README.md` | Documentation | None |

## 4. Database changes

Migration **`0002_rfp_management`** is additive only:
- `rfps`: domain FK, status, outcome and tender-type check constraints, scope and updated indexes.
- `rfp_members`: one owner per RFP, enforced by a partial unique index.
- `rfp_files`: one active main document per RFP, enforced by a partial unique index; unique storage key; scan-status check.

Seed adds the `view_all_rfps` and `manage_rfps` permissions.

The dev database was upgraded from 0001 to 0002 in place, with no data loss.

## 5. API changes (additive, under `/api/v1`)

- `GET /home/counts?domain=`, `GET /home/activity?limit=`
- `GET /rfps` (q, status[], domain, mine, archived, sort, page, pageSize)
- `POST /rfps` (multipart: `data` JSON + `files[]`)
- `GET /rfps/assignable-users?domain=`
- `GET|PATCH /rfps/{id}`
- `POST /rfps/{id}/archive`, `POST /rfps/{id}/restore`
- `POST /rfps/{id}/transition`, `PATCH /rfps/{id}/outcome`
- `PUT /rfps/{id}/members`, `DELETE /rfps/{id}/members/{userId}`
- `POST /rfps/{id}/files` (multipart), `PATCH|DELETE /rfps/{id}/files/{fileId}`, `GET /rfps/{id}/files/{fileId}/download`

No Phase 1 endpoint changed.

## 6. Tests executed and results (1 Dec 2026)

| Suite | Result |
|---|---|
| Backend pytest against real PostgreSQL 16, schema from migrations 0001 and 0002 | **108 passed** (63 Phase 1 + 45 Phase 2), statement coverage **95%** |
| Backend static checks: ruff lint and format, mypy `--strict`, bandit | Clean |
| Gateway | 10 passed, clean |
| Web unit tests (Vitest), `tsc`, ESLint, production build | **25 passed**, clean, build OK |
| **Browser E2E (Playwright + Chrome) against the running stack** | **7 passed**: 3 RFP-management flows and 4 Phase 1 regression flows |
| HTTP smoke test through the Vite proxy | **23/23 passed** |
| **Docker Compose stack** (Postgres, Redis, ClamAV, migrate, API, Celery worker, gateway, nginx web), first run 1 Dec 2026 | All containers up; Postgres, Redis, ClamAV, API and worker report healthy. **Smoke 23/23** through nginx on port 8080. **Browser E2E 7/7.** **Real ClamAV** passed a clean PDF and **rejected the EICAR test file** (Eicar-Test-Signature). The diagnostic job completed on the **real Celery worker**. |
| Dependency audits: pip-audit on the runtime lock; npm audit | 0 known vulnerabilities |
| **GitHub Actions CI** (private repository) | **Run #1: all 4 jobs passed** (2m 20s) |

What the tests prove includes:
- a disguised executable is rejected as the main document, nothing is created and storage stays empty;
- macro-enabled Office documents and extension/content mismatches are rejected;
- uploads are size-limited;
- the ClamAV protocol works: clean, infected (EICAR) and unreachable (fail-closed);
- infected uploads are rejected through the API;
- RSBM users get 404 for DES RFPs and DES files;
- Team Members see only RFPs where they are on the team, and contributors cannot manage;
- the owner must be in the RFP's domain;
- the main document is locked;
- edits use version checks;
- archived RFPs are excluded from tiles and lists, and cannot be edited;
- the status machine allows user transitions only where permitted;
- Home tile numbers match hand-calculated values;
- every non-public endpoint still returns 401 without a session (the check was extended automatically to the new routes).

## 7. Known issues and gaps

1. ~~Docker Compose not executed~~ **Resolved 1 Dec 2026:** Docker Desktop installed and the full stack verified (see §6). The first build failed because the host `node_modules` was copied into the web image. Fixed by adding a root `.dockerignore`, which also keeps `.env` files and local data out of every image. The smoke test now waits for asynchronous worker jobs.
2. ~~CI not run~~ **Resolved 1 Dec 2026:** GitHub Actions enabled on the private repository. **CI run #1 passed on all jobs**: gitleaks (no leaks), backend (lint, format, mypy, bandit, pip-audit, licence gate, 108 tests on a pgvector service container, OpenAPI drift), gateway, and web (audit, type drift, typecheck, lint, 25 tests, build). Action versions were updated to Node 24 builds; `gitleaks-action@v2` still targets Node 20, so watch for a new major version. Browser E2E is not yet in CI; it can be added as a Compose job.
3. **File storage is local disk.** An S3/Azure Blob adapter is needed before multi-node production (D-016).
4. ZIP and `.msg` files are stored but not unpacked yet. Unpacking and deep inspection (archive-bomb limits, nested files) arrive with ingestion in Phase 3.
5. RFP status cannot advance past `new` until Phase 3 (extraction) and later phases. "Mark as submitted" and "Record outcome" were verified by setting the status in tests.
6. The E2E and smoke runs leave clearly labelled fictional records ("E2E …", "Smoke RFP …") in the **local dev database** only.
7. Starlette/httpx deprecation warning in the test client (carried over from Phase 1).

## 8. Manual testing instructions

1. Start the stack (`README.md` → *Local development*), then run migrations and seed again: `alembic upgrade head` and `python -m yrfp.seed`.
2. Sign in as the dev admin. **Home** shows four tiles, quick actions and recent activity.
3. **New RFP:**
   1. Choose a domain and an owner.
   2. Add two PDFs and mark the second as the main document.
   3. Add a `.exe` renamed to `.pdf` as a supporting file.
   4. Create the RFP. It is created and the toast reports the rejected file.
4. **RFP page:**
   1. Edit the customer and deadline.
   2. Add a team member (contributor or reviewer).
   3. On **Assets**, change a file's role, tick "Extract requirements", mark it superseded, download it, remove it.
   4. Confirm the main document cannot be removed.
5. **RFPs list:** search, filter by status and domain, sort by deadline, then archive an RFP and find it with the "Archived" filter.
6. In Manage Users, create a Team Member with DES only. Sign in as that user and check:
   - there is no New RFP button and no RFP Settings menu;
   - the RFP list is empty until you add them to an RFP's team;
   - an RSBM RFP URL shows "Page not found".
7. Optional automated checks (with the stack running):

From `web\` (sets `E2E_ADMIN_PASSWORD` to the dev admin password from `backend\.env`):

```powershell
$env:E2E_ADMIN_PASSWORD = ((Get-Content ..\backend\.env | Select-String '^YRFP_SEED_ADMIN_PASSWORD=') -split '=', 2)[1]; npm run e2e
```

From `backend\`:

```powershell
..\.venv\Scripts\python scripts\smoke_test.py http://127.0.0.1:5173
```

## 9. Regression testing

- **All 63 Phase 1 backend tests pass unchanged, except one:** the production-config baseline gained `virus_scan`, because the production rule became stricter.
- All 10 gateway tests and all 17 Phase 1 web tests pass.
- New browser regression tests now cover the Phase 1 screens: navigation, Manage Users, Tenant Settings and sign-out. They found and confirmed fixes for four Phase 1 UI defects (see §1).

## 10. Approval requested

Please review and approve so Phase 2 can be **frozen**. Phase 3 (Document processing and Summary) will not start until you approve.

Phase 3 will need the AI provider decision (open question Q-03: approved Claude endpoint and hosting) and approval to process tender text with AI (Q-04). Without those, Phase 3 can build the ingestion pipeline and run AI features only against the clearly labelled mock provider.
