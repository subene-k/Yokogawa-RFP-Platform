# Yokogawa AI RFP Management Platform — Project Overview

| | |
|---|---|
| Phase | **0 — Discovery and analysis (complete, awaiting approval)** |
| Date | 1 December 2026 |
| Repository | `D:\Projects\Yokogawa-RFP\Yokogawa-RFP-Platform` (new, independent) |
| Reference material (read-only) | `D:\Projects\Yokogawa-RFP\Docs` (Emplay screens, RSBM and DES packs, workshop decks); `D:\Projects\Yokogawa-RFP\Yokogawa-RFP` (Scopewright code); Emplay live app |

## 1. Purpose

Build an enterprise AI-assisted RFP (tender) response platform for Yokogawa that reproduces and improves the functionality of the Emplay RFP Platform, and adds what Yokogawa specifically needs. The two main additions are strict separation of the **RSBM** (control and safety systems / DCS) and **DES** (terminal management, blending, supply-chain solutions) business domains, and proposal export into Yokogawa's own Word templates.

## 2. Sources and authority

| Priority | Source | How it was used | Coverage |
|---|---|---|---|
| 1 | **Emplay RFP Platform** (live, Admin account, 1 Dec 2026), plus 30 saved screens and the app's JS bundle | Functional and UI reference. Explored read-only: every nav page, every RFP tab, section detail, New RFP dialog, template manifest, and the data model through read-only API calls | Screens and data model verified. **Not executed live:** upload/extraction, drafting, approval, compliance run, export generation, chat answers (no data was changed in the reference system) |
| 2 | **Yokogawa project material**: RSBM and DES workshop decks, knowledge banks, training tenders (~2,250 files, ~3.5 GB) | Business requirements, proposal structures, compliance formats, data-handling needs | Decks fully read; packs inventoried and sampled in depth (e.g. BAPCO TMS, Advario) |
| 3 | **Scopewright** (Kamran's repository) | Technical reference only (no code reuse); independent assessment of its design patterns | Read-only review; nothing executed |

Google Drive was not needed: the same folders were supplied locally.

## 3. Key findings

1. **Emplay's real workflow** is: create RFP (title, customer, vertical, brief, files) → automatic extraction into a **hierarchical section tree** (group/leaf, up to 5 levels; requirement / informational / instruction / evaluation-criteria nodes; mandatory / good-to-have; response format) → AI Summary (executive summary, solicitation, compliance requirements, key dates, requirement highlights) → per-section Owner/Contributor/Reviewer assignment → AI draft / refine / regenerate with citations and versions → submit → approve → **Compliance** assessment (available only once everything is drafted) → **Export** into a branded DOCX template (available only once everything is drafted) → publish to library → record outcome.
2. **Emplay's "Assets" tab is the RFP's own tender files** (main document locked, plus tender files tagged tender file / knowledge base / reference only, AI explainer notes, "mark superseded"). It is not an evidence library. The brief's evidence-asset idea is therefore an addition (see Open questions).
3. **Emplay has no business-domain separation.** Its library is tagged only by content type, industry, product L1/L2 and outcome, and its industry vocabulary is generic (no Oil & Gas). RSBM/DES isolation is new work.
4. **Emplay's dashboards (Usage and Impact, Win-Loss) show hard-coded demo data.** They are about networking vendors and do not reflect the tenant's data. We will build real analytics.
5. Emplay contains modules that are **switched off** on the reference tenant: Opportunity Finder, Tender Sources, Deals (bid/no-bid), the API usage page and the anomaly check. They are proposed for later phases.
6. **Yokogawa compliance needs go beyond Emplay.**
   - Emplay's assessment uses Fully / Partially / Non-compliant / Missing / Manual check / N/A.
   - Yokogawa submits clause-by-clause Tables of Compliance and Deviation Lists. These use house codes (E/C/CC/V/A/N/NA) and often each customer's own format.
   - A configurable compliance vocabulary per domain, with human verification, is required.
7. **Proposal structures are stable and suitable for templates.**
   - DES: TLS- (terminal management) and AMB- (blending) proposals share an Executive Summary → Solution → Basis & Assumptions → Execution → Scope of Supply → Warranty/AMC → Commercial skeleton. Emplay already holds Yokogawa TMS and Blending templates.
   - RSBM: chaptered A1.1 Basis & Assumptions, A1.2 Compliance/Deviation, A2 Architecture, A3 I/O Summary, A4 BOM, B1–B3 Commercial.
8. **The data needs careful handling.**
   - The material contains prices, CVs, banking documents, contact details, hidden spreadsheet sheets and competitor tender queries.
   - It is multilingual (Russian, Vietnamese, Korean).
   - Scanned drawings, legacy .doc/.xls files and .msg emails all need processing.
9. **Scopewright** uses the right technology family and has valuable patterns: an AI safety gateway, upload hardening, hybrid retrieval, an orchestrator and DOCX content-control templating. However:
   - It is not production-hardened: its SAML sign-in has security gaps and its CI file is mis-named, so CI never runs.
   - Its AI quality is unproven.
   - It has no licence file.
   - It depends on GPL-3.0 libraries for reading .msg files.
   - **Decision (1 Dec 2026): Scopewright is a reference only.** No code is reused; all code is written fresh.

## 4. Proposed solution (summary)

- **Architecture:**
  - A modular monolith: FastAPI with SQLAlchemy and Alembic, and Celery workers on Redis.
  - A separate **AI Gateway**, the only component that calls Claude. It handles PII redaction, injection defence, metering and audit.
  - PostgreSQL 16 with pgvector, using HNSW indexes per domain and hybrid search.
  - S3-compatible object storage and a sandboxed document-conversion service.
  - A React/TypeScript/Vite/Tailwind/TanStack front end.
  - OIDC single sign-on.
  - Docker Compose. → `SYSTEM_ARCHITECTURE.md`
- **Data model:** follows Emplay's observed entities, plus business domain, evidence, review history, compliance vocabularies, template versions and append-only audit. → `DATABASE_DESIGN.md`
- **API:** resources mirror Emplay's API, so screen behaviour can be reproduced. Yokogawa additions are marked. → `API_DESIGN.md`
- **AI:** skills modelled on Emplay's, all grounded and cited, scoped to the RFP's domain, and evaluated against Yokogawa training packs. → `AI_WORKFLOW.md`
- **Roles:**
  - App roles: Admin, Manager, Team Member, Approver.
  - Per-section roles: Owner, Contributor, Reviewer.
  - Domain membership on top of both, all enforced in the backend. → `USER_ROLES_PERMISSIONS.md`
- **Delivery:** 11 strictly gated phases. → `DEVELOPMENT_ROADMAP.md`

## 5. Document index

| Document | Content |
|---|---|
| `EMPLAY_FUNCTIONAL_ANALYSIS.md` | Verified Emplay functionality, module by module, with what to implement and acceptance criteria |
| `YOKOGAWA_BUSINESS_REQUIREMENTS.md` | Requirements shared across Yokogawa domains, KPIs, data handling |
| `RSBM_REQUIREMENTS.md` / `DES_REQUIREMENTS.md` | Domain-specific requirements, knowledge banks, training packs, templates |
| `SCOPEWRIGHT_CODE_ASSESSMENT.md` | Reuse classification, risks, licence |
| `SYSTEM_ARCHITECTURE.md` | Components, security, deployment, technology choices |
| `DATABASE_DESIGN.md` | Entities, constraints, indexes, migration policy |
| `API_DESIGN.md` | Endpoint catalogue and module dependencies |
| `AI_WORKFLOW.md` | Ingestion, extraction, drafting, compliance, chat, export, evaluations |
| `USER_ROLES_PERMISSIONS.md` | Emplay role model, proposed matrix, enforcement |
| `DEVELOPMENT_ROADMAP.md` | Phases, exit criteria, risks |
| `OPEN_QUESTIONS.md` | Decisions needed from StratAgile/Yokogawa |

## 6. Phase 0 limitations

- Emplay was explored read-only. No RFP was created and no extraction, draft, approval, compliance run or export was triggered, so those behaviours come from screenshots and the app bundle and are labelled as such.
- The workshop decks contain questions and an agenda, not Yokogawa's answers. Workshop minutes were not available.
- Training tenders have no won/lost tags.
- All designs are unverified structural drafts. The engineering team remains accountable for validation, static analysis (SAST) and sandbox testing before any merge into staging or production.
