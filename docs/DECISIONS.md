# Decision Log

Architecture and process decisions, newest first. Each entry records the context, the decision and its consequences.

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
