# Development Roadmap (Proposed)

Status: **Phase 0 proposal — requires approval before Phase 1 starts.** Phases follow the strict phased model in the project brief: one phase at a time; each phase is tested, stabilised, reported and **frozen** before the next begins. Effort estimates are indicative only and assume one senior full-stack engineer with AI assistance.

## 0. Rules applied to every phase

- Feature branch per phase (`phase/N-name`), PR into `main` only after phase approval.
- No phase starts until the previous phase report is approved.
- Frozen modules change only for defects or approved changes; shared-component changes require a dependency check and full regression run.
- Every phase delivers: features, files created/modified, DB migrations, API changes, tests executed + results, known issues, manual test instructions, regression results.
- Tests are required evidence: unit, API, integration, and (from Phase 2) Playwright e2e for the phase's flows.
- No real customer documents in the repository or CI; fictional fixtures only.
- No deployment to shared staging without explicit approval.

## 1. Phase plan

| Phase | Scope | Depends on | Exit / acceptance criteria (summary) | Indicative effort |
|---|---|---|---|---|
| **0 Discovery** | This documentation set | — | User approval of all Phase 0 docs and resolution (or explicit deferral) of blocking open questions | done (pending approval) |
| **1 Foundation** | Monorepo (web, api, worker, gateway skeleton), Docker Compose (postgres+pgvector, redis, minio, clamav, mailpit), config & secrets handling, Alembic baseline (tenants, domains, users, roles, permissions, memberships, audit, jobs), auth (OIDC + dev local login), session/CSRF, RBAC + domain enforcement framework, design system & app shell (sidebar, header, nav per Emplay, empty/loading/error states), logging, error handling, OpenAPI → TS client, CI (lint, types, tests, gitleaks, SAST, dependency/licence scan) | 0 | Login works (dev + OIDC mock); nav renders per role; permission tests prove backend denial; domain filter helper tested; CI green; `docker compose up` runs everything | 2–3 weeks |
| **2 Home & RFP management** | Home tiles/quick actions/recent activity from real data; RFP list (search, filter, sort, pagination, archive); New RFP (title, customer, vertical, **domain**, reference no., type, brief, deadline, owner, template, multi-file upload with main-file flag); RFP header; edit; status machine; Assets tab (file list, roles, superseded, remove, download); Manage Users basic (users, roles, domain membership) | 1 | E2E: create RFP with files → appears on Home/RFPs; counts correct; Contributor cannot create; cross-domain RFP invisible | 2 weeks |
| **3 Document processing & Summary** | Ingestion pipeline (validate, scan, convert legacy, unpack zip/msg/eml, parse, OCR, page store), job progress (SSE), explainer notes, AI Gateway v1 (provider, PII, injection policy, metering), Summary tab (executive summary, solicitation, compliance requirements, key dates, highlights, "Not stated"), Refresh | 2 | Fictional tender pack processes end-to-end; scanned page OCR'd; summary fields cite pages; missing values show "Not stated"; gateway audit has no content | 2–3 weeks |
| **4 Requirements** *(approved and frozen 1 Dec 2026, tag `phase-4-frozen`)* | Extraction to section tree (node role, required level, format, type, paths), completeness check, re-extract with snapshot/restore (no duplicates), Requirements grid (tree, filters, presets, bulk select), section detail page (outline, requirement, edit details, type override), assignees (Owner/Contributor/Reviewer), target dates, manual responses with versions, comments, audit timeline, status workflow (submit/approve/request changes) | 3 | Extraction eval recall ≥ target on fictional set; re-extract idempotent; permission matrix tests per role; traceability to file/page | 3 weeks |
| **5 Content Library & AI drafting** *(approved and frozen 2 Dec 2026, tag `phase-5-frozen`)* | Library upload/folder ingest, domain classification, **proposal-type tagging (DES-Blending / DES-TMS / RSBM, D-034)**, taxonomy & auto-tag, versioning, archive/delete, preview, chunk+embed (HNSW per domain), hybrid search, AI draft/refine/regenerate with citations and gap flags, bulk draft (pause), library matches, response guidelines (RFP Settings tab), publish answer to library | 4 | Retrieval eval (recall@5) met; **cross-domain leakage tests = 0**; retrieval honours the RFP's proposal types (no Blending-only content in a TMS draft); unsupported-claim flagging works; drafts cite only supplied passages | 3–4 weeks |
| **6 Assets/evidence & Compliance** *(approved and frozen 2 Dec 2026, tag `phase-6-frozen`)* | Evidence links (response attachments + library items), missing-evidence tracking, compliance assessment (gated, AI verdicts, risk, fix, skip, stale), deterministic score/stats, customer compliance vocabularies & mapping, human verification, compliance/deviation matrix XLSX/DOCX | 5 | Score matches hand calculation; unsupported mandatory never "fully compliant"; verification audit; matrix export opens in Excel/Word | 2–3 weeks |
| **7 Assignments & collaboration** *(approved and frozen 2 Dec 2026, tag `phase-7-frozen`)* | Assignments page (filters, mine, overdue), reassign, due dates, review requests, approval history, notifications (in-app + email), audit viewer | 4–6 | Full Owner→Contributor→Reviewer flow e2e; notifications sent; audit complete; self-approval rule enforced | 2 weeks |
| **8 Chat** *(approved and frozen 2 Dec 2026, tag `phase-8-frozen`)* | RFP chat threads, hybrid retrieval over RFP + domain library, deterministic tools (unanswered/mandatory/gaps), citations, history, access control | 5–6 | Chat eval ≥ target; no other-RFP or other-domain content in answers (tests) | 1–2 weeks |
| **9 Export templates & Export** *(approved and frozen 2 Dec 2026, tag `phase-9-frozen`)* | Template upload, analysis → manifest editor (sections, fill mode, placeholders, boilerplate), versions, activation, default per domain, preview; export readiness validation, override with audit, DOCX (+PDF) generation preserving template, history, download, regenerate, publish to library, filled-XLSX | 6–7 | Golden-file fidelity tests pass on fictionalised Yokogawa TMS/Blending/RSBM templates; validation blocks unapproved content; override audited | 3 weeks |
| **10 Settings & Analytics** *(approved and frozen 3 Dec 2026 — see phase-reports/PHASE_10_REPORT.md)* | RFP Eval Instructions (criteria/pillars, weights, distribute), Tenant Settings (branding, responding company, sign-up, notifications, feature flags), Tag Vocabulary management (+ re-tag), permission matrix editor, Usage & Impact (real metrics incl. AI token/cost), Win-Loss (from recorded outcomes) | 9 | All figures reproducible from SQL; no mock data; settings changes audited | 2 weeks |
| **11 Integration & stabilisation** *(approved and frozen 3 Dec 2026 — see phase-reports/PHASE_11_REPORT.md)* | Full workflow e2e, security testing (authz, IDOR, upload, injection), data-isolation tests, AI accuracy evals, export formatting, performance, regression, documentation & runbooks | 10 | No open critical/high defects; all suites green; evaluation report | 2–3 weeks |
| **12 DES-TMS proposals on the Master Proposal TOC** *(proposed — see phase-reports/PHASE_12_PLAN.md)* | Client Master Proposal TOC as versioned catalogue (core/conditional sections, triggers, owners, formats); master-code tagging of tender requirements with U1 unmapped holding; per-RFP proposal outline (triggered sections, tender rules: no deviations/assumptions, separate commercial volume, buyer structure cross-reference); section drafting with original clause numbers and never-generated bid-team fields; architecture reuse from closest past proposal (library image extraction); compliance XLSX in client template (per-document sheets, Summary, Deviation List, checks); internal draft and customer export DOCX; BAPCO (T01) acceptance reference | 11 | BAPCO outline matches the client T01 trigger row; ≥80% master-code group accuracy on a checked sample, misses held as U1; compliance XLSX passes template checks (one code per row, zero V/A when forbidden); customer DOCX free of internal content; all suites green (backend, gateway, web, live + mock E2E) | 2–3 weeks |

Total indicative: ~24–30 weeks of engineering. **Note:** the Scopewright notes cite a Yokogawa pilot timeline (internal testing 2nd week of December 2026, results last week of January 2027). That timeline is **not achievable** with this phased plan; scope and dates need to be agreed (see `OPEN_QUESTIONS.md`).

## 2. Candidate later phases (not in current scope)

- Opportunity Finder & Tender Sources (tender discovery; flagged off in Emplay reference tenant; deck "RFP Finder").
- Deal review / bid-no-bid (flagged off in Emplay).
- Anomaly / contradiction check across tender files (flagged off in Emplay).
- SharePoint/OneDrive library connectors (Emplay lists as "not yet available").
- RSBM engineering artefacts: I/O summary, BOM, architecture drawing generation.

## 3. Risk register (top)

| Risk | Impact | Mitigation |
|---|---|---|
| Template fidelity of complex Yokogawa DOCX masters | High | Fill-in-place approach, golden tests early (spike in Phase 1/3), commercial renderer fallback |
| AI extraction/compliance quality | High | Eval sets from training packs, human gates, gap flagging |
| Domain leakage | High | SQL-level filters, partial indexes, canary leakage tests in CI |
| Confidential data handling (prices, CVs, contacts) | High | Redaction, exclusion lists, approval for model endpoint, access control |
| Scope vs pilot dates | High | Agree MVP cut; phase gates |
| Legacy/scanned/multilingual inputs | Medium | Conversion sandbox, OCR, multilingual embeddings |
| Licence issues (GPL .msg parser) | Medium | Licence scan, permissive alternatives. Scopewright IP is not a risk: it is a reference only, with no code reuse |
