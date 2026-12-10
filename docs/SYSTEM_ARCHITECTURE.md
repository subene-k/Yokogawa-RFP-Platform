# System Architecture (Proposed)

Status: **Phase 0 proposal — pending approval.** Exact library versions are pinned in Phase 1 after a licence and CVE check. All diagrams and configurations here are unverified structural drafts; the engineering team remains accountable for validation, SAST and sandbox testing before any merge to staging or production.

## 1. Drivers

| Driver | Source | Architectural consequence |
|---|---|---|
| Reproduce Emplay functionality and IA | User brief, Emplay analysis | Module boundaries mirror Emplay modules; API resources mirror Emplay's (`rfps`, `sections`, `responses`, `attachments`, `library`, `export-templates`…) |
| RSBM / DES separation | User brief, workshop decks | `business_domain` is a first-class column on every business table; enforced in SQL and in vector search |
| Confidential customer tenders | User brief, data inventory (prices, CVs, contacts) | Private hosting, OIDC SSO, RBAC, encryption at rest, PII redaction in AI gateway, audit trail, no public exposure |
| All AI through an approved safety gateway | User brief | Separate gateway service is the only component with model credentials and egress |
| Long-running document and AI jobs | 100s of pages per tender; bulk drafting of 270+ requirements | Async workers + job tables + progress events; idempotent, resumable jobs |
| DOCX template fidelity is priority 1 | User brief | Template filling in-place on the uploaded DOCX (placeholders/content controls/heading anchors), golden-file tests |
| Deterministic business logic | User brief | Permissions, numbering, dates, statuses, scores computed in code, never by the model |
| Maintainable by a small team | User brief | Modular monolith (one API codebase) + workers + gateway; no microservice sprawl |

## 2. Context

```mermaid
flowchart LR
  U[Yokogawa users<br/>Owner / Contributor / Reviewer / Admin] -->|HTTPS + OIDC SSO| W[Web app<br/>React SPA]
  W -->|REST JSON + SSE| API[Platform API<br/>FastAPI modular monolith]
  API --> DB[(PostgreSQL 16<br/>+ pgvector)]
  API --> OBJ[(Object storage<br/>S3-compatible)]
  API --> R[(Redis<br/>queue + cache + pub/sub)]
  R --> WK[Workers<br/>Celery]
  WK --> DB
  WK --> OBJ
  WK --> CONV[Document conversion sandbox<br/>LibreOffice headless · OCR]
  WK --> AV[ClamAV]
  API --> GW[AI Gateway]
  WK --> GW
  GW -->|allow-listed egress| LLM[Claude via<br/>Yokogawa-approved endpoint]
  GW --> EMB[Embedder service<br/>self-hosted bge-m3, Phase 5]
  IDP[Entra ID / Okta] -. OIDC .- W
  IDP -. token validation .- API
```

## 3. Components

| Component | Responsibility | Technology (proposed) |
|---|---|---|
| **Web app** | All screens; design system; optimistic UI for edits; progress via Server-Sent Events | React + TypeScript + Vite, Tailwind CSS, TanStack Query/Router/Table, Radix primitives (shadcn-style), Tiptap (rich-text responses), Playwright + axe |
| **Platform API** | Auth/session, RBAC + domain enforcement, all business modules, job submission, audit logging, SSE progress | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (typed), Alembic |
| **Workers** | Ingestion, extraction, summary derivation, bulk drafting, compliance assessment, library indexing, export rendering, notifications | Celery (Redis broker), `acks_late`, per-queue concurrency (`ingest`, `ai`, `export`) |
| **AI Gateway** | Sole holder of model keys; PII redaction/restoration; prompt-injection defence; schema-validated structured output; model routing by task tier; token/cost metering; content-free audit log; rate limits | Separate FastAPI service; Anthropic SDK (or provider SDK for the approved Claude endpoint); Presidio (pinned digest) |
| **Database** | System of record; full-text search; vector search | PostgreSQL 16 + pgvector (HNSW, fixed dimension) |
| **Object storage** | Original uploads, derived text/page images, templates, exports | MinIO (dev) → Azure Blob / S3 (prod); server-side encryption; signed, short-lived download URLs |
| **Conversion sandbox** | Legacy `.doc/.xls/.ppt` → OOXML; TOC/field refresh; DOCX → PDF; OCR | Container with LibreOffice headless, Tesseract; no network; CPU/memory/time limits |
| **ClamAV** | Malware scan on every upload and every unpacked member | Separate container; fail closed |
| **Identity provider** | SSO | Entra ID or Okta via OIDC (open question); local accounts only in dev/test |

### Why a modular monolith
Emplay's behaviour is highly cross-linked (sections ↔ responses ↔ compliance ↔ export ↔ assignments). One API codebase with clear internal modules gives transactional consistency and simpler permission enforcement. The AI gateway is separated **for security**, not scale: it isolates credentials and egress and gives one auditable choke point.

## 4. Backend module layout

```
apps/api/src/yrfp/
  core/          config, db session, security, errors, logging, pagination, audit
  auth/          OIDC, sessions, current principal
  iam/           users, app roles, permission matrix, domain memberships
  domains/       business domains (RSBM, DES), shared-content authorisation
  rfps/          RFP CRUD, status machine, outcome, settings (response guidelines)
  documents/     RFP files (Assets), ingestion jobs, pages, explainer notes
  extraction/    requirement tree extraction, completeness check, re-extract/restore
  summary/       executive summary, solicitation, key dates, highlights
  sections/      section tree, assignees, target dates, status workflow
  responses/     versions, draft/refine/regenerate, citations, comments, attachments, approvals
  library/       library items, taxonomy, ingestion, chunking, retrieval
  compliance/    assessment runs, verdicts, human verification, customer vocabulary mapping
  exports/       templates, manifests, export jobs, validation, publish-to-library
  chat/          threads, messages, retrieval-grounded answers
  assignments/   cross-RFP assignment views
  analytics/     usage/cost metering views, win-loss
  settings/      tenant settings, eval criteria & pillars, tag vocabulary
  notifications/ in-app + email notifications
  ai_client/     typed client for the AI Gateway (no provider SDK here)
```
Each module owns its models, schemas, service layer, router and tests. Cross-module calls go through service interfaces, not direct table access.

## 5. Key cross-cutting designs

### 5.1 Security
- **AuthN:** OIDC authorisation-code + PKCE; server-side session (HttpOnly, Secure, SameSite=Lax cookie), idle + absolute timeout, revocation list in Redis. CSRF: Origin check + custom header for unsafe methods.
- **AuthZ:** deny-by-default dependency on every route: `require(permission, resource)` evaluating app-role permission × section role × domain membership (see `USER_ROLES_PERMISSIONS.md`). All list queries are built through a repository helper that injects `tenant_id` and `domain_id IN (:user_domains)` — no handler writes its own unscoped query. Postgres Row-Level Security on domain-scoped tables as defence in depth (proposed).
- **Uploads:** size/type allow-list via magic bytes, archive guards, ClamAV, quarantine → clean state machine, stored under random keys, never served from the API origin path directly.
- **Secrets:** environment/secret store only (Azure Key Vault in prod); `.env.example` with placeholders; gitleaks in CI.
- **Data protection:** TLS everywhere, encryption at rest (DB + object store), PII redaction before model calls, configurable retention, audit log append-only (DB trigger).
- **OWASP:** parameterised SQL only, output encoding in React, strict CSP, rate limiting on auth and AI endpoints, formula-injection guard on XLSX export, dependency scanning (pip-audit, npm audit, Trivy for images), SAST (Semgrep/Bandit) in CI.

### 5.2 Jobs and progress
`jobs` table (type, status, progress, error, idempotency key, created_by) + Celery task. Workers publish progress to Redis pub/sub; API relays as SSE to the browser. Jobs are idempotent (re-running extraction on the same file set reconciles rather than duplicates — see `AI_WORKFLOW.md` §4).

### 5.3 Domain isolation
- `business_domain_id` NOT NULL on rfps, library_items, library_chunks, export_templates, eval_criteria, tag_values (nullable = global), with `is_shared` flag on library items/templates settable only by Admin (audited).
- Retrieval SQL always includes `(domain_id = :rfp_domain OR is_shared)`; pgvector **partial HNSW index per domain**.
- Gateway requests carry `domain` in metadata; prompts are domain-specific (RSBM vs DES system prompts).
- Automated leakage tests: seed canary documents in each domain and assert they never appear in the other domain's retrieval, chat or drafts.

### 5.4 Document pipeline
1. Upload → validate → scan → store original.
2. Normalise: legacy formats converted in sandbox; `.zip` / `.msg` / `.eml` unpacked to child documents.
3. Parse: layout-aware text + tables + page map (Docling); OCR for image-only pages; vision model for drawings on demand.
4. Persist `document_pages` (text, page number, bbox anchors) and table structures.
5. Downstream: extraction (RFP files) or chunk + embed (library).

### 5.5 Export pipeline
Template upload → structural analysis → **manifest** (sections by heading, placeholders, boilerplate blocks, fill mode) reviewed by Admin → export job: validate readiness → fill placeholders → render sections in the template's own styles → append requirement-response chapter / compliance matrix → refresh TOC/fields (LibreOffice) → DOCX (+ optional PDF) → store version + hash. Details in `AI_WORKFLOW.md` §9 and `API_DESIGN.md`.

### 5.6 Observability
Structured JSON logs with request/job correlation IDs (no document content in logs), OpenTelemetry traces, Prometheus metrics (job durations, queue depth, AI tokens/cost, error rates), health/readiness endpoints, Sentry-compatible error reporting (self-hosted or approved).

## 6. Deployment

| Environment | Form | Notes |
|---|---|---|
| Local dev | Docker Compose: web (Vite), api, worker, worker-fast (short jobs, D-123), library-worker + library-bulk-worker (Content Library indexing: browser uploads and bulk loads, Phase 5), embedder (bge-m3), gateway, postgres+pgvector, redis, minio, clamav, converter, mailpit | Mock AI provider by default; real provider opt-in with dev key |
| CI | GitHub Actions: lint, type-check, unit, API, integration (compose services), e2e (Playwright), OpenAPI drift, gitleaks, SAST, dependency & licence scans, image scan | No real customer data in CI |
| Staging / Prod | Yokogawa-approved private cloud (Azure assumed per Scopewright notes — open question); Compose on a VM for pilot, container platform later | No deployment to shared staging without explicit approval |

## 7. Technology choices and alternatives

| Decision | Choice | Alternatives considered | Rationale |
|---|---|---|---|
| Backend language | Python/FastAPI | Node/NestJS | Best document/AI ecosystem; client reference stack |
| ORM / migrations | SQLAlchemy 2 + Alembic | SQLModel, Django | Mature, typed, explicit migrations |
| Queue | Celery + Redis | RQ, Dramatiq, Arq | Client reference stack; retries, routing, beat |
| Vector store | pgvector (HNSW) | Qdrant, Azure AI Search | One database, transactional ACL filters; scale is ~10⁵–10⁶ chunks |
| Search | Hybrid: Postgres FTS + vector, RRF fusion, optional reranker | Vector-only | Part numbers, clause IDs and standards (IEC 61508) need lexical match |
| Parsing | Docling (MIT) + Tesseract (Apache-2.0) + vision fallback | Unstructured, PyMuPDF (AGPL — rejected) | Licence-clean, layout-aware |
| DOCX | python-docx + docxtpl-style placeholder engine + LibreOffice for TOC/PDF | docx4j, Aspose (commercial) | Permissive, in-process; LibreOffice fidelity validated by golden tests; Aspose kept as fallback option if fidelity fails |
| Embeddings | **Chosen (D-048): BAAI bge-m3, MIT, self-hosted** in the `embedder` service | bge-small-en (Scopewright), Voyage/OpenAI | Content includes Russian, Vietnamese, Korean; keeps data in-house |
| Auth | OIDC | SAML | Simpler, well-maintained libs; avoids Scopewright's SAML gaps |
| Frontend | React + TanStack | Next.js | SPA behind SSO; no SSR need |

## 8. Non-functional targets (proposed — confirm with Yokogawa)

| Attribute | Target |
|---|---|
| Users | ≤ 100 named, ≤ 30 concurrent (pilot) |
| RFP size | ≤ 2,000 pages per RFP package; ≤ 1,500 requirement sections |
| Extraction time | ≤ 15 min for a 300-page package (async, with progress) |
| Interactive API latency | p95 ≤ 500 ms (non-AI) |
| Draft latency | single section ≤ 60 s; bulk drafting with visible queue and pause |
| Availability | Business hours, 99.5% (pilot) |
| Backup | Nightly DB + object store, 30-day retention, tested restore |
| Audit retention | ≥ 3 years (confirm) |
