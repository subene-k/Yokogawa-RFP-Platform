# Decision Log

Architecture and process decisions, newest first. Each entry records the context, the decision and its consequences.

## 2026-12-01 — Decisions recorded at Phase 2 review (user)

| # | Decision | Consequence |
|---|---|---|
| D-023 | **AI provider: Anthropic API (direct)** (open question Q-03, endpoint part). | Phase 3 adds an Anthropic provider to the AI Gateway. The key is set only in the gateway's environment (`YRFP_GW_ANTHROPIC_API_KEY`). The API and the web app never see it. |
| D-022 | **Uploaded files will move to S3-compatible object storage.** The local-disk storage used now is an interim step. | The `Storage` protocol (D-016) gets an S3 adapter. It is scheduled before any multi-node or production deployment. The local adapter stays for development and tests. |
| D-021 | **Real tender text may be processed by AI** (open question Q-04 resolved). | From Phase 3, uploaded tender documents are sent for summary and extraction, only through the AI Gateway (PII redaction, injection defence, content-free audit). Repository, CI and test fixtures remain fictional. Q-03 (which Claude endpoint and key) is still needed to switch from the mock provider to the real one. |

## 2026-12-01 — Phase 2 implementation decisions

| # | Decision | Context / rationale | Consequence |
|---|---|---|---|
| D-020 | **RFP visibility** = the RFP is in one of the user's domains AND (the user has the new `view_all_rfps` permission [Admin, Manager, Approver] OR is on the RFP team). **Management** (edit, files, team, archive, status) = the RFP owner OR the new `manage_rfps` permission [Admin, Manager]. Everything else returns 404. | Emplay shows Team Members only the RFPs they are assigned to; Managers manage everything. Owner/Contributor/Reviewer roles exist at RFP level now, and at section level from Phase 4. | Two new permissions are added by the idempotent seed. Visibility is enforced in SQL (`rfps.access.visibility_filter`). |
| D-019 | **The business domain cannot be changed after an RFP is created.** The owner and team must belong to the RFP's domain. | Moving an RFP would move its confidential content between RSBM and DES. | To move an RFP, archive it and recreate it in the right domain (a deliberate, audited act). |
| D-018 | **Status machine:** Emplay's 8 statuses. The system makes all transitions except "approved → submitted" (mark as submitted) and "submitted → in_progress" (reopen). An outcome (won, lost, no decision) can only be recorded once the RFP is submitted. | Statuses reflect real work done in later phases (extraction, drafting, review). | Home tiles roll up statuses deterministically (`rfps/status.py`). |
| D-017 | **Archive, not delete:** RFPs are soft-archived and can be restored. Files are soft-removed. The main document is locked: it cannot be removed and its role cannot change. | Audit and traceability. Emplay offers delete; Yokogawa needs a history of every change. | Archived RFPs are excluded from lists and tiles, and can be listed with the "Archived" filter. |
| D-016 | **File storage:** a `Storage` protocol with `LocalStorage` (opaque server-generated keys, path-traversal-proof). An S3 adapter is required before multi-node production (confirmed: D-022). | No object store on this workstation. One node is enough for the pilot. | Compose mounts a shared `filestore` volume for the API and worker. |
| D-015 | **Upload validation is by content:** magic bytes must match an allow-listed extension. Executables and macro-enabled Office files are rejected, and so are empty or oversized files (200 MB default). **ClamAV INSTREAM scan, fail-closed.** Production requires `YRFP_VIRUS_SCAN=clamav`. In dev, scanning is `off` and files show "Not scanned (dev)". | OWASP file-upload guidance. | Files can be downloaded only when their scan status is `clean` or `skipped`. Downloads are always `Content-Disposition: attachment` with `nosniff`. |
| D-014 | **If the main document is rejected, the RFP is not created** and nothing is stored. Rejected supporting files are reported per file and audited. | Avoids RFPs without their source document, and orphaned objects in storage. | The main document is validated before any other file. |
| D-013 | **Browser E2E uses Playwright with the locally installed Chrome** (`channel: 'chrome'`). No browser binaries are downloaded. Runs against the running dev stack. | Phase 1 was verified over HTTP only. Browser tests in Phase 2 found two real UI defects (see the Phase 2 report §7). | E2E needs a running stack plus `E2E_ADMIN_PASSWORD`. It is not yet part of CI (needs Compose in CI). |

## 2026-12-01 — Phase 1 implementation decisions

| # | Decision | Context / rationale | Consequence |
|---|---|---|---|
| D-012 | **Scopewright is a reference only** (user decision). No code is copied, forked or ported. | Licence and IP were unclear, and it uses GPL dependencies. | All code is written fresh. Scopewright designs are studied, not reused. |
| D-011 | Open questions Q-01–Q-04, Q-06 and Q-07 proceed on their **proposed defaults** (Phase 0 approval). | Not answered before Phase 1. | Generic OIDC, design for a single tenant, row-level domain filtering, the two-layer role model, and fictional data only. Revisit when answered. |
| D-010 | Local development and tests use **embedded PostgreSQL 16 + pgvector** (the `pgserver` wheel). CI uses a `pgvector/pgvector` service container. | This workstation has no Docker. Tests must run against real Postgres, not SQLite. | `pgserver` is a dev-only dependency. Docker Compose is provided but was **not executed** in Phase 1. |
| D-009 | Case-insensitive email uniqueness uses a **functional unique index on `lower(email)`**, not `citext`. | `citext` is not bundled with the embedded Postgres, and the index works on any Postgres. | Deviation from DATABASE_DESIGN.md §3.1, which has been updated. |
| D-008 | **Server-side sessions** with an opaque random cookie (only its SHA-256 is stored). Idle timeout 60 min, absolute 12 h. Revoked on logout and on user deactivation. | Supports immediate revocation and permission changes, and avoids long-lived JWTs in the browser. | One DB lookup per request (last-seen is written at most once a minute). |
| D-007 | **CSRF defence:** unsafe methods need the `X-Requested-With: yrfp` header and an allow-listed `Origin`. Cookie is `SameSite=Lax` and `HttpOnly`. | Standard defence for cookie-authenticated SPAs. | Non-browser API clients must send the header. |
| D-006 | The **OIDC flow is implemented directly** (auth code + PKCE, state/nonce in a signed short-lived cookie, ID token checked against JWKS with `joserfc`). Only pre-provisioned users may sign in; the subject is linked on first login. | Avoids the deprecated `authlib.jose` module. Provisioning policy (JIT/SCIM) is open question Q-02. | Tested against an in-process fake IdP with real RSA signatures. Not yet tested against Entra ID or Okta. |
| D-005 | **Permission catalogue:** Emplay's 8 permissions with their live default values, plus 6 Yokogawa permissions. Admin always keeps `manage_users` and `manage_settings`. The last active Admin cannot be removed. | Reproduce Emplay and prevent lock-out. | Matrix editable in Manage Users. Every change is audited. |
| D-004 | Items in other **business domains return 404 (not 403)**. `Principal.domain_filter()` must be used in SQL for every domain-scoped query. | Avoid revealing that a resource exists. Enforce isolation in the database query. | Domain-scoped business tables arrive in Phase 2. Leakage tests are required there. |
| D-003 | **Audit log is append-only**, enforced by a DB trigger that blocks UPDATE, DELETE and TRUNCATE. | Tamper resistance. | Test cleanup disables the trigger explicitly as a superuser. Production roles must not have that privilege. |
| D-002 | The **AI Gateway** is a separate service with providers `disabled` (default) and `mock` (dev/test only). Service-token authentication. | Security boundary is in place before any AI feature. The real Claude provider comes in Phase 3. | No AI calls are possible in Phase 1. |
| D-001 | **Login rate limiter is in-process** (10 attempts per 15 min per IP and email). | Enough for a single API instance. | Must move to Redis before running more than one API replica. |

## 2026-12-01 — Phase 0

The Phase 0 discovery set was approved. See [PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md).
