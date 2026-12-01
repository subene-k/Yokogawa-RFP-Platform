# Scopewright Code Assessment

| | |
|---|---|
| Repository assessed | `D:\Projects\Yokogawa-RFP\Yokogawa-RFP` (Kamran's "Scopewright" pilot; git remote `Stratagile/Yokogawa-RFP`) |
| Date | 1 December 2026 |
| Method | Read-only review of docs, manifests and source. **Nothing was built, run, installed or modified** in that repository. Test-status claims in its docs are therefore **unverified**. |
| Status | Phase 0 draft — for engineering review. The engineer remains accountable for validating any reuse decision (SAST, licence scan, tests) before code is ported. |

Classification legend: **(1)** reusable without changes · **(2)** reusable with modifications · **(3)** requires a new implementation · **(4)** not suitable.

> **Decision (1 Dec 2026): Scopewright is a reference only.** No Scopewright code is copied, forked or ported into this project. All code is written fresh in this repository, with its own tests. The classes below rate how useful each component is **as a design reference**: "(1)/(2) reusable" means "a pattern worth following in our own implementation", not "code to copy".

---

## 1. Summary

Scopewright is a substantial early-pilot codebase (~61k lines, ~115 API routes, 25 Alembic migrations, ~360 Python and ~31 web test cases) written quickly with AI assistance. Its engineering discipline is good (typed OpenAPI contracts, mypy strict, ruff security rules, ADR-style decisions, an isolated AI gateway), but it is **not production-hardened** and its **AI quality is unproven**.

Its stack already matches the client's reference stack closely, so the architecture recommendation for the new platform keeps the same family of technologies (see `SYSTEM_ARCHITECTURE.md`). Its most valuable assets are *patterns*: the AI safety gateway, upload hardening, hybrid retrieval with SQL-level access control, the resumable orchestrator, and content-control DOCX templating.

It does **not** model Yokogawa's RSBM/DES separation as hard isolation (row filter on business unit only), its front end is half fixture-driven with a deliberately different brand, and it carries a GPL-3.0 dependency.

## 2. Actual stack (verified from manifests)

| Layer | Scopewright | Fit to client reference stack |
|---|---|---|
| Frontend | React 19.3, TypeScript ~6.0, Vite 8, Tailwind 4, Radix (shadcn-style), TanStack Query + Router, Tiptap 3, Vitest, Playwright + axe | Matches; **TanStack Table missing**; very recent majors (check LTS policy) |
| Contracts | FastAPI OpenAPI → `openapi-typescript` (`packages/contracts`) | Good pattern — adopt |
| API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, psycopg 3 | Matches |
| Workers | Celery + Redis; orchestrator lives in the API package | Matches |
| AI | Separate gateway service (Anthropic SDK, Presidio, fastembed bge-small-en) | Matches the "secure AI gateway" requirement |
| Database | PostgreSQL 16 + pgvector | Matches |
| Storage | **Local disk** (SeaweedFS S3 in Compose but unused) | Gap |
| Identity | Keycloak SAML (python3-saml) | Gap — security issues (§5) |
| Office | LibreOffice headless for TOC/field refresh and PDF | Acceptable, fidelity risk |
| Deploy | Docker Compose (dev + pilot/staging with Nginx) | Matches |

## 3. Maturity and provenance

- Git history: 2 commits only (whole-tree import on 30 Nov 2026 + a Compose rename). Original history was lost in a zip hand-over; design rationale survives only in `docs/DECISIONS.md`.
- Status sources disagree: `handover/STATUS.md` (10 Nov) says ~18% built; `docs/PROGRESS.md` (to 26 Nov) describes a fast-track that added intake, library, compliance, export, chat, sections, assignments, analytics and admin screens; a pilot server was reported live from 18 Nov.
- CI workflow file is named `.github/workflows/ci-wm.yys` — **GitHub Actions will not run it**, so none of its gates currently execute.
- No `LICENSE` file; `package.json` is `"private": true`.

## 4. Component classification

| # | Component | Key files | Class | Justification | Action for Yokogawa platform |
|---|---|---|---|---|---|
| 1 | Upload validation, archive & email unpacking | `uploads.py`, `unpack.py` | **2 (strong)** | Magic-byte sniffing, allow-list, size limits, zip-bomb guards (count/ratio/depth/path), ClamAV INSTREAM failing closed, hash dedup | Port design + tests; switch storage to S3-compatible object store with quarantine state |
| 2 | Document reader | `reading.py` | **2** | Deterministic text for PDF/DOCX/XLSX/PPTX/EML/MSG; not layout-aware; tables flattened; refuses legacy .doc/.xls | Replace core with layout-aware parser (Docling) + legacy conversion; keep page/anchor conventions |
| 3 | Scanned-page vision | `page_vision.py` | **2** | pypdfium2 render + Claude vision (3 pages/call, ≤60 pages); no Tesseract | Keep as fallback for drawings; add OCR first-pass for cost |
| 4 | AI gateway | `services/gateway/*` (`policy.py`, `pii.py`, `service.py`, providers) | **2 (high value)** | Correct pattern: sole key holder, service token, egress allow-list, PII redaction with reversible placeholders, injection policy, content-free append-only verdict log, model tiers, prompt caching | Port architecture; add pluggable provider for Yokogawa-approved Claude endpoint, per-agent PII policy, real pricing, mTLS/OIDC service identity, classifier-based injection detection with review path |
| 5 | 27-agent catalogue | `packages/agents/*` | **4** | Not imported by the API; real prompts are inline in API modules; 1 agent has evals | Do not port; re-derive agents from verified Emplay "skills" (see `AI_WORKFLOW.md`) |
| 6 | Requirement extraction & summary | `intake.py`, `tender_sections.py` | **2** | Good "model proposes labels/pages, code numbers/dedups/orders" pattern; 40k-char chunks; deadline parsing in code; few evals; no revision/precedence | Reuse pattern; new prompts and eval set built from Yokogawa training packs; add re-extract idempotency keys |
| 7 | Content library, chunking, embeddings, search | `library_*.py`, `library_search.py` | **2** | Hybrid FTS + pgvector cosine merged by RRF, ACL in SQL — sound. But vector column has no fixed dimension (no HNSW), English-only 384-d model, no overlap/table-aware chunks, no reranker, 10-question eval | Re-implement schema with fixed dimension + HNSW per domain; multilingual embeddings; structure-aware chunking; retrieval eval set |
| 8 | Business-unit separation | `entitlements.py`, `seed.py`, `configuration-model.md` | **2** | Org → BU config, per-BU roles/modules, item scoped to BU or org | Elevate to first-class `business_domain` with SQL-enforced filters on every query and leakage tests |
| 9 | Database schema | `models.py`, 25 migrations | **2 (reference only)** | Useful entity catalogue (bids, sections, answers, clause responses, positions, audit, usage) | Fresh Alembic baseline from our own model (`DATABASE_DESIGN.md`) |
| 10 | Permission / section access engine | `access.py`, `roles.py` | **2** | Permission-based checks, section-level cascade, clause access on exports | Port design; align to Emplay's two-layer role model + domain |
| 11 | Authentication (SAML) | `auth_saml.py` | **3** | Missing InResponseTo check, no assertion replay cache, unsigned AuthnRequests, ACS URL from request | Replace with OIDC (Entra ID / Okta) via maintained library; local auth only in dev |
| 12 | Session, CSRF, headers | auth middleware | **2** | Signed cookies, idle/absolute timeouts, Redis revocation, Origin + header CSRF | Port with review |
| 13 | Orchestrator & workers | `orchestration.py`, `workflows.py`, `services/worker` | **2** | Resumable, idempotent runs, advisory lock, human checkpoints, progress via Redis pub/sub | Port pattern; simplify to the workflows we need |
| 14 | DOCX/XLSX export | `doc_template.py`, `proposal_export.py`, `compliance_export.py`, `package_export.py` | **2** | Content-control (`sw.*`) template filling with master styles; formula-injection guard; LibreOffice for TOC/PDF; fidelity proven once manually, not in CI | Adopt approach; add Emplay-style manifest (heading anchors + placeholders); golden-file fidelity tests on Yokogawa masters |
| 15 | Compliance drafting | `compliance.py`, `compliance_gating.py` | **2 (design) / 3 (quality)** | Good evidence gating and citation dropping; measured quality ≈ "always complies" baseline | Keep gating; new prompts + labelled eval from BAPCO/other compliance tables |
| 16 | Chat | `tender_chat.py` | **2** | Threads, section access applied, sources — but word-overlap retrieval | Switch to hybrid retriever, verify citations |
| 17 | Sections, answers, review, checks | `section_answers.py`, `answer_review.py`, `tender_checks.py`, `assignments.py` | **2** | Versioned answers with optimistic concurrency, refine/restore, quote-verified contradiction check | Port logic selectively behind our API contracts |
| 18 | Analytics | `analytics.py`, `usage_tracker.py` | **2–3** | Thin; placeholder prices | Build real usage/cost + win-loss on our data |
| 19 | Tender discovery | `discovery.py` | **3** | Notice import + keyword match only | Out of MVP scope |
| 20 | Frontend | `apps/web` | **2** (API client, contracts, auth gate) / **4** (visual design, fixture pages) | Half fixture-driven; Scopewright brand deliberately unlike Emplay; large files; no code-splitting | Build new UI on our design system; reuse only typed client patterns |
| 21 | CI | `.github/workflows/ci-wm.yys` | **2** | Good content (gitleaks, ruff, mypy, pytest, OpenAPI drift, Playwright) but mis-named | Recreate as `.yml` in our repo |
| 22 | Evals | `evals/*`, `held_out.py`, `retrieval_eval.py` | **2** | Good hygiene ideas; tiny datasets | Build proper eval sets per domain |

## 5. Security observations

**Strengths:** no real secrets in tracked files; production setting validators refuse weak secrets / wildcard CORS / disabled virus scan; ruff `S` rules; parameterised SQL (only constant f-strings); Excel formula neutralisation; thorough upload hardening; append-only audit tables enforced by DB trigger.

**Concerns:**
1. SAML replay / InResponseTo / unsigned AuthnRequest gaps (auth must be replaced).
2. Well-known dev credentials in dev Compose/README — must never reach staging.
3. Single shared bearer token between services; no per-service identity.
4. Regex-only prompt-injection detection that blocks whole requests; no review-and-release path.
5. Presidio images pinned to `latest` (supply-chain risk).
6. Files on local disk; no quarantine lifecycle.
7. CI not running, so no automated security gates.
8. Docs record that real customer tender text was sent to the Anthropic API on the hosted pilot (with a cited customer approval) — confirm data-processing approval for the new platform.

## 6. Licence and IP

- **No licence file and unclear ownership.** Before porting any code, StratAgile must confirm IP ownership / right to reuse. Until then, treat Scopewright as *design reference only*.
- **Copyleft flags (verify with a licence scanner, e.g. `pip-licenses` / ScanCode):**
  - `extract-msg` — **GPL-3.0** (Outlook .msg). Transitive `pcodedmp` — **GPL-3.0**; `RTFDE` — LGPL-3.0. **Do not adopt**; find a permissive path for .msg (see `OPEN_QUESTIONS.md`).
  - `psycopg` — LGPL-3.0 (normal dynamic use acceptable).
  - ClamAV (GPL-2) and LibreOffice (MPL-2.0) run as separate processes/containers (aggregation; generally acceptable — confirm with legal).
- PyMuPDF (AGPL) was correctly avoided; keep avoiding it.
- Discovery docs encode customer workshop content and a structural copy of the reference product — check contractual reuse rights.

## 7. Comparison with Emplay (reference product)

| Emplay capability (verified) | Scopewright equivalent | Gap |
|---|---|---|
| Section tree (group/leaf, 5 levels) with node roles requirement/informational/instruction/evaluation_criteria | `tender_sections.py`, requirements + sections | Node-role and response-format enums differ; re-model |
| Per-section Owner/Contributor/Reviewer assignees | `section_permissions`, assignments | Close; align semantics |
| Draft / refine / regenerate / versions / promote / comments / attach / approve | `section_answers.py`, `answer_review.py` | Close |
| "Draft all pending" bulk job, pause | orchestrator workflows | Pattern exists |
| Summary: exec summary, solicitation, key dates, requirement highlights, compliance requirements | `intake.py` summary | Fields differ; highlights per L1 missing |
| Extraction-completeness check ("shall/must sentences may be missing") | not present | New |
| Assets: main doc locked, tender files with role, AI explainer note, superseded | tender documents, unpack | Role/explainer/superseded missing |
| Compliance assessment (Fully/Partial/Non/Missing/Manual/N/A, risk, fix, score), gated | `compliance.py` (E/C/A/N/X statuses — customer-style) | Two different concepts; we need both (see `AI_WORKFLOW.md`) |
| Export: template manifest (sections, guidance, placeholders, boilerplate strip), versions, DOCX/PDF, publish to library, filled XLSX | `doc_template.py`, `proposal_export.py` | Manifest/AI analysis missing; publish-to-library missing |
| Content library with taxonomy (content type, industry, product L1/L2, outcome), auto-tag, re-tag, flush | library tables, `library_load.py` | Taxonomy dimensions differ; no domain in Emplay either |
| Chat per RFP with threads | `tender_chat.py` | Retrieval weak |
| Settings: response guidelines per RFP (≤2000 chars) | not identified | New |
| App-role permission matrix (8 permissions × 4 roles) | role/permission tables | Close |
| Tenant settings (branding, responding company, sign-up domains, feature flags) | org config | Partial |
| Eval criteria & pillars | not identified | New |
| Dashboards (Emplay's are mock) | analytics (thin) | Build real |

## 8. Recommendation

1. **Do not fork.** Start a clean repository (done: `Yokogawa-RFP-Platform`) with a fresh schema baseline.
2. **Reference only — no code reuse (decided 1 Dec 2026).** Study these patterns and implement them independently: AI gateway, upload hardening, hybrid retrieval with SQL ACL, orchestrator, content-control templating, OpenAPI → TS contracts, CI gates.
3. **Re-implement:** authentication (OIDC), document parsing (layout-aware + OCR), vector schema (fixed dim + HNSW per domain), domain isolation, compliance prompts/evals, all UI.
4. **Drop:** agent catalogue, fixture pages, Scopewright branding, GPL `.msg` stack.

*Unverified structural draft. Engineering must validate (licence scan, SAST, tests) before any reuse.*
