# Phase 3 — Document Processing and Summary: Completion Report

| | |
|---|---|
| Date | 1 December 2026 |
| Branch | `phase/3-documents-summary` (pushed to the private GitHub repository). Phase 2 is frozen on `main`, tag `phase-2-frozen`. |
| Status | **Complete, including the live Anthropic check** (§6). Awaiting your approval to freeze. |

> All code and configuration are unverified structural drafts. The engineering team stays accountable for validation, SAST and sandbox testing before any merge to staging or production.

## 1. Features implemented

| Area | Delivered |
|---|---|
| **AI Gateway v1** | **Anthropic provider (Claude Opus 5.5)** through the official SDK: streaming, adaptive thinking, schema-constrained JSON output, prompt caching of document blocks, server-side refusal fallback, clear errors for refusals and truncated output. Reversible masking of e-mails, phones, IBANs and card numbers. Injection screening (flagged and counted). Documents wrapped as untrusted data. Token and cost metering. Model and effort per tier are configurable. The mock provider is allowed only in dev/test. |
| **Ingestion pipeline (worker)** | PDF (text and page rendering), Word (headings become page labels; tables flattened), Excel (visible sheets only; **hidden sheets flagged, not read**), PowerPoint, text/CSV/Markdown. **E-mail (.eml) and Outlook (.msg, via BSD-licensed olefile)**: body page plus attachments. **ZIP** with bomb and traversal guards. Unpacked files are validated and **ClamAV-scanned** like uploads. **Tesseract OCR** for scanned pages. **LibreOffice** conversion of legacy `.doc`/`.xls`. Idempotent reprocessing. |
| **Traceability** | Every page is stored (`document_pages`). **Every AI statement carries page citations**, which are verified in code (invalid ones dropped and counted). The "view source page" dialog shows the cited page text with previous/next navigation. |
| **Summary tab (Emplay)** | Executive summary, **Solicitation** (RFP number, issuer, contact, type, vertical, estimated value, submission deadline, evaluation method, period; missing values show **"Not stated"**), **Compliance requirements**, **Key dates & milestones**, and **Requirement highlights** per top-level section (Mandatory / Good to have), each with citation chips. Generate and Refresh (owner/manager). Processing banner with live progress. A clear message when AI is disabled. A warning if the tender was too long to send in full. |
| **Assets tab additions** | Processing status per file (Queued / Processing / Processed / Could not read / Not processed) with the reason. Page count and OCR count. Unpacked files shown under their archive or e-mail. Warnings: hidden sheets, scanned pages, skipped archive members, legacy conversion. **AI explainer note** ("AI draft" → Confirm / Edit, or "Suggest a note"). **Reprocess documents.** |
| **Automation** | Uploading files to an RFP starts processing, then explainers, then the summary (when AI is enabled). The submission deadline fills the RFP due date if none is set (audited). |
| **Metering and audit** | Content-free, append-only `ai_calls` log. Audit events for summary generation, due date from summary, reprocess and explainer changes. |
| **Proposal types (added at review)** | Three report types: **DES - Blending, DES - TMS, RSBM**. The New RFP dialog asks for one or more (checkboxes grouped by domain); Edit RFP can change them. Selecting DES and RSBM types makes a **joint RFP, visible to users of either domain** (team rules still apply). Badges on Home, list and RFP header; list filter by proposal type. Admins manage the catalogue (name, description, **AI context**, active) under Tenant Settings. The **summary prompt uses the AI context of each selected type** and says which part of the scope each type covers. |
| **Docker** | The API and worker image now includes Tesseract and headless LibreOffice. Compose passes the AI switch and the gateway's Anthropic key (from the git-ignored `.env` only). |

## 2. Files created

- **Gateway:** `src/yrfp_gateway/{policy,providers,pricing,schemas}.py` (`app.py` was rewritten)
- **Backend:**
  - `src/yrfp/ai/client.py`
  - `src/yrfp/ingestion/{parsers,unpack,tools,pipeline}.py`
  - `src/yrfp/summary/{service,processing,router}.py`
  - `src/yrfp/models/documents.py`
  - `alembic/versions/0003_document_processing.py`
  - `scripts/docker_processing_check.py`
  - `tests/test_ingestion.py`, `tests/test_summary.py`
- **Web:**
  - `src/pages/rfps/{SummaryTab,TeamCard}.tsx`, `src/pages/rfps/summary.api.ts`
  - `src/components/rfp/Citations.tsx`
  - `src/test/summary.test.tsx`, `e2e/documents-summary.spec.ts`
- **Proposal types:** `backend/src/yrfp/rfps/proposal_types.py`, `alembic/versions/0004_proposal_types.py`, `tests/test_proposal_types.py`; `web/src/components/rfp/ProposalTypePicker.tsx`, `web/src/pages/admin/ProposalTypesCard.tsx`, `web/src/test/proposalTypes.test.tsx`, `web/e2e/proposal-types.spec.ts`
- **Docs:** this report

## 3. Files modified (dependency check done first)

| File | Change | Impact on frozen phases |
|---|---|---|
| `rfps/router.py` | Schedules processing after create and after uploading files | Additive. The Phase 2 suite passes unchanged |
| `rfps/schemas.py`, `rfps/service.py` | File output gains processing and explainer fields; `FileUpdate` gains explainer edit/confirm | Additive fields only |
| `models/rfp.py` | New columns on `rfp_files` (with server defaults) | Migration `0003`, additive |
| `worker/tasks.py` | `ingest_rfp` and `summarize_rfp` tasks | Diagnostic task unchanged |
| `core/config.py`, `main.py`, `models/__init__.py` | Settings, routers, models | Additive |
| `web/.../RfpDetailPage.tsx`, `AssetsTab.tsx` | Summary tab replaced by the AI summary; Team card moved to its own file; Assets processing UI | Phase 2 browser tests pass unchanged |
| `infra/docker/*`, `pyproject.toml`, lock files | Tools, AI settings, dependencies | — |
| `models/rfp.py`, `rfps/{access,schemas,service,router}.py`, `home/router.py`, `iam/catalog.py`, `seed.py` | **Proposal types and joint RFPs.** Visibility now matches the lead domain *or* any selected type's domain; owner/team may come from any of the RFP's domains; `assignable-users` accepts several domains | Changes frozen Phase 2 behaviour by design (your decision). All 108 Phase 1–2 tests pass unchanged; the old `businessDomain`-only create still works |
| `summary/service.py` | Prompt context from the selected proposal types | Phase 3 only |
| Web: `NewRfpModal`, `EditRfpModal`, `RfpListPage`, `RfpDetailPage`, `HomePage`, `TeamCard`, `TenantSettingsPage`, `RfpBadges`, `api/client.ts` (repeated query parameters) | Proposal type picker, badges, filter, admin card | Phase 2 browser tests updated to tick "DES - TMS" instead of choosing a domain |
| `docs/DECISIONS.md` (D-024 to D-037), `docs/OPEN_QUESTIONS.md` (Q-40 to Q-42; **Q-42 resolved**), `DATABASE_DESIGN.md`, `API_DESIGN.md`, `DEVELOPMENT_ROADMAP.md` | Documentation | — |

## 4. Database changes

Migration **`0003_document_processing`** is additive and was applied to the Docker database, which already held Phase 2 data, with no issues:
- New tables:
  - `document_pages`, unique per (file, page);
  - `rfp_summaries`;
  - `ai_calls`, append-only via a trigger.
- New columns on `rfp_files`: parent file, parse status (check constraint), parse error, page count, text characters, OCR pages, flags (JSONB) and explainer fields.
- Existing files default to `parse_status='pending'`, so they are picked up by "Reprocess".

Migration **`0004_proposal_types`** is additive and was applied to the Docker database with existing data:
- New tables `proposal_types` (per tenant, tied to a domain) and `rfp_proposal_types` (RFP ↔ type).
- The three default types were created; the seed adds their AI context.
- Existing RSBM RFPs (2) were linked to RSBM. Existing DES RFPs (9) were left without a type and show **"Type not set"**; edit them to pick Blending or TMS.

## 5. API changes (additive)

- `GET /rfps/{id}/summary`: summary, AI status, processing progress and latest job.
- `POST /rfps/{id}/summary/refresh`: owner/manager only; 400 `ai_disabled`, 409 `summary_running` or `nothing_to_summarise`.
- `POST /rfps/{id}/reprocess`: owner/manager only.
- `GET /rfps/{id}/files/{fileId}/pages/{n}`: source page text, visible to anyone who can see the RFP.
- `POST /rfps/{id}/files/{fileId}/explainer/suggest`.
- `PATCH /rfps/{id}/files/{fileId}` also accepts `explainer` and `confirmExplainer`.
- File objects gain `parentFileId`, `parseStatus`, `parseError`, `pageCount`, `ocrPages`, `flags`, `explainer`, `explainerSource` and `explainerConfirmed`.
- Gateway `/v1/complete` has a new v1 contract: documents, images, JSON schema, `restorePii`.
- **Proposal types:** `GET /proposal-types` (caller's domains; admins see all, `includeInactive`), `POST /proposal-types` and `PATCH /proposal-types/{id}` (`manage_settings`). `POST /rfps` accepts `proposalTypes[]` (`businessDomain` becomes optional). `PATCH /rfps/{id}` accepts `proposalTypes`. `GET /rfps` accepts `proposalType`. RFP objects gain `domains[]` and `proposalTypes[]`. `GET /rfps/assignable-users` accepts repeated `domain`.

## 6. Tests executed and results (1 Dec 2026)

| Suite | Result |
|---|---|
| Backend pytest (real PostgreSQL; schema from migrations 0001 to 0004) | **150 passed** (108 Phase 1–2 + 31 Phase 3 + 11 proposal types); coverage **93%** |
| Backend ruff, format, mypy `--strict`, bandit | Clean |
| Gateway pytest (including a fake Anthropic SDK client: request shape, fallback, refusal, truncation, cost) | **19 passed**; ruff and mypy clean |
| Web unit tests, `tsc`, ESLint, build | **33 passed**; clean |
| **GitHub Actions CI run #4** (Phase 3 branch) | **All jobs passed** |
| **Docker stack** (rebuilt with OCR and LibreOffice; AI flow with the mock provider) | Container check **4/4**: legacy `.doc` converted; scanned PDF read by **Tesseract OCR**; files scanned by ClamAV; explainers and summary flow completed. **Smoke 24/24. Browser E2E 10/10** (7 earlier + 1 Phase 3 flow + 2 proposal-type flows) |
| **Live Anthropic check** (Claude Opus 5.5, fictional DES - TMS tender, 3 documents) | **First attempt failed**: the summary schema was too complex for Anthropic's structured-output grammar limit (the 3 explainer calls worked). Fixed by simplifying the schema (D-038) and re-run: **summary ready**. 0 invented values (7 of 9 solicitation fields correctly "Not stated"), 0 invalid citations, submission deadline and due date parsed, the scope note names DES - TMS and the TLS module chapters. The failed call is logged in `ai_calls` with its error code. **Total spend for both attempts: US$0.064** (summary US$0.039, explainers about US$0.004 each; summary latency 14 s) |
| Dependency audits | Runtime: 0 known vulnerabilities. Licences: only LGPL `psycopg` (unchanged) |

Highlights of what the tests prove include:
- invalid citations (wrong file, page out of range) are dropped and counted;
- "Not stated" values become null;
- ambiguous dates are never guessed;
- an existing due date is never overwritten;
- failed and refused AI calls are logged with their error code;
- `ai_calls` cannot be modified;
- hidden Excel sheets are not read;
- ZIP traversal and bombs are blocked;
- e-mail and `.msg` attachments are unpacked;
- reprocessing does not duplicate files;
- page and summary endpoints return 404 across domains, and contributors can read but not reprocess;
- e-mails and phone numbers are masked before AI calls, and not restored for unapproved skills;
- tender numbers and dates are not mistaken for phone numbers;
- a joint DES-Blending + RSBM RFP is visible to an RSBM manager but a Blending-only RFP is not; a DES team member not on the team still gets 404;
- users cannot select types of domains they don't belong to, and keep (but cannot change) other domains' types when editing;
- the lead domain must keep a type, and a domain cannot be removed while a team member depends on it;
- the summary prompt for Blending + RSBM contains Blending and RSBM context and **no TMS context**, and vice versa.

## 7. Known issues and gaps

1. **Live Anthropic check done** (§6). It found one real issue that the mock could not: the schema size limit, now fixed and guarded by a test. Only a tiny fictional tender was used; quality on a real, long tender is still to be judged by the bid team.
2. Person names are not masked, as you decided (Q-42 → D-037). Who entered data is recorded on every record and in the audit log.
9. Proposal types so far shape the **summary**. Type-specific knowledge retrieval, templates and drafting arrive with the Content Library (Phase 5) and Export (Phase 9), per D-034. Old DES RFPs need their type chosen once.
3. Tenders over about 900k characters are summarised from the first part only, with a visible warning. Map-reduce summarisation comes later.
4. Drawings and P&IDs are OCR'd as text only. Claude vision for drawings is designed for but not enabled (cost decision).
5. Embedded Outlook messages inside `.msg` files are listed as "not extracted".
6. Progress updates use polling rather than SSE (D-033).
7. A developer laptop without Tesseract or LibreOffice shows "OCR unavailable" or "converter not installed". Docker has both.
8. The new browser test accepts either the AI summary or "AI is not enabled", so it can run on stacks without AI.

## 8. Manual testing instructions

1. Docker stack: in `infra/docker/.env` set `YRFP_AI_ENABLED=true` and either:
   - `YRFP_GW_PROVIDER=mock`, to see the flow with placeholder text; or
   - `YRFP_GW_PROVIDER=anthropic` with `YRFP_GW_ANTHROPIC_API_KEY=…`, for real summaries.
2. Start the stack:

```powershell
docker compose -f infra/docker/compose.yml --env-file infra/docker/.env up -d --build
```

3. Open http://localhost:8080 and click **New RFP**. Tick one or more proposal types (try **DES - Blending + RSBM** for a joint tender). Add:
   - a tender PDF;
   - a ZIP containing a Word file;
   - a scanned PDF.
4. **Summary** shows "Reading tender documents…" and then the summary. Click a citation chip (for example "F1 p.2") to see the source page.
5. On **Assets**, check each file's status and page count, the files unpacked from the ZIP, and the OCR count for the scanned PDF. Then:
   1. confirm or edit the AI note;
   2. click **Reprocess documents**.
6. Upload an Excel file with a hidden sheet. It shows "Hidden sheets not read".
7. Proposal types: on **RFPs**, filter by proposal type. Open an RFP → **Edit** → change the types. Under **RFP Settings → Tenant Settings → Proposal types**, edit a type's AI context or deactivate it. Sign in as an RSBM-only user to see that a joint RFP is visible and a DES-only RFP is not.

## 9. Regression testing

- All Phase 1 and Phase 2 backend tests (108) pass unchanged.
- All earlier browser tests (7) pass against the rebuilt Docker stack.
- Smoke 23/23, and CI is green on the Phase 3 branch.
- Phase 2 API fields are unchanged (additions only); `businessDomain` became optional on create.
- Proposal types change Phase 2 visibility rules on purpose (joint RFPs); the Phase 2 leakage tests still pass.

## 10. Approval

Please review and approve so Phase 3 can be **frozen**. Phase 4 (Requirements extraction and management) will not start until you approve.
