# Phase 9 Report — Export Templates & Export

Branch `phase/9-export` (from `main` at `phase-8-frozen`). Status: **approved with corrections and frozen 2 Dec 2026** (tag `phase-9-frozen`, D-099).
All code is an unverified draft: the engineering team remains accountable for review, static analysis (SAST) and
sandbox testing before any merge to staging or production.

## 1. Before Phase 9: Phase 8 approval and Q-54

- Phase 8 was frozen (`7341fa7`, tag `phase-8-frozen`, merged to `main`, pushed; D-079).
- **Q-54 (yes)** — the live answer evaluation on two real tenders is **prepared but not run**: the Anthropic account
  ran out of credit. Two real DES tenders were loaded as RFPs ("Q-54 eval - TBBM Maumere TAS": TAS and instrument
  specifications; "Q-54 eval - Rompetrol Petromidia inline blending": tender book) and summarised (US$0.72), then
  requirement extraction failed with "Your credit balance is too low". 30 questions with the engineer's expected
  answer (including 4 the tenders do not answer) are in the git-ignored `customer-data/q54/questions.json`; the runner
  `backend/scripts/chat_answer_eval.py` writes a marking sheet (Right / Partly / Wrong). After the top-up: retry
  extraction on both RFPs, then run the script (≈ US$1–2).
- The first error message was unhelpful ("AI provider error (200)"), so the gateway now names the cause (D-088).

## 2. Features implemented

| Area | What you get |
|---|---|
| **Settings → Export Templates** (D-080) | Upload a Word master (.docx, content-checked, macro files refused, malware scan) for one domain or shared, tagged with proposal types. Table: template, domain, format, archetype, chapters, version, default, status, **Review manifest →**. Show archived. |
| **Manifest** (D-081) | Chapters in render order (custom heading styles recognised by outline level) with fill mode (**Write from answers (AI)** / **Keep as is** / **Placeholders only** / **Requirement responses go here**), optional, exclude, guidance (inferred from title, or **Suggest guidance (AI)** on demand), requirement types used; placeholders found in body, tables, headers, footers and content controls with their source (customer, title, RFQ no., dates, owner, person exporting, version, asked when exporting, fixed text, remove); instructions to the author to strip; response-chapter settings; **Re-analyse (keeps edits)**, **Save**, **Save & Accept**, versions, preview, download. |
| **Versions, default, archive** | A new file = a new version: edits are carried over, it must be accepted and **activated**; one active version per template, one default per domain; archive / restore. Every change audited. |
| **RFP → Export tab** (D-083) | Choose a template (the one matching the RFP's proposal types is suggested) or the customer's Excel questionnaire. **Readiness**: requirements without an answer, waiting for review, not approved, mandatory with a deviation / non-compliant assessment, missing evidence, empty "write from answers" chapters, placeholders without a value — each with links to the sections. Values asked at export (e.g. Yokogawa reference). **Generate export** when ready; otherwise **Export anyway…** with a reason (Admin only by default; audited with the bypassed checks). |
| **Rendering** (D-082) | The template is filled in place: placeholders (also when Word split them over runs), instructions removed, excluded chapters removed, chapters written from approved answers (D-084), the response chapter under its chapter (or appended) with the template's own heading / body / list / table styles, optional compliance statements and summary table, review comments removed, Word asked to refresh the table of contents. Prices are never generated. |
| **PDF** (D-086) | Produced by LibreOffice in the worker with the table of contents refreshed (checked: real page numbers in the PDF). |
| **Excel questionnaire** (D-085) | The customer's own workbook is filled: response column found or added, compliance codes, rows matched by clause number / text, hidden sheets removed, formula-safe text, sign-off blocks kept; unmatched requirements listed. |
| **History** (D-087) | Versions with template name / version / hash, statistics (placeholders filled, housekeeping stripped, requirements, chapters written), override reason and person; **DOCX / PDF / XLSX** downloads (audited), **Preview**, **Publish to Library** (draft item), **Regenerate**, **Delete**. The answers used are frozen in a snapshot. |
| **Samples** | Three fictional masters in `samples/export-templates/` (TMS, Blending, RSBM A1.1) modelled on the structure of the training-pack proposals — upload them to try the feature (Q-23 default). |

## 3. Files created

- Backend: `export/{__init__,docx_tools,analysis,render,samples,templates,service,schemas,router,ai,xlsx_fill,pdf,uno_pdf}.py`, `models/export.py`, migration `0011_export.py`, `tests/test_export.py` (15 tests), `scripts/make_sample_templates.py`, `scripts/chat_answer_eval.py` (Q-54).
- Web: `pages/export/{ExportTemplatesPage.tsx,export.api.ts}`, `pages/rfps/ExportTab.tsx`, `e2e/export.spec.ts`.
- Samples: `samples/export-templates/*.docx` (fictional). Docs: this report.

## 4. Files modified (dependency check done first)

- `main.py` (routers), `models/__init__.py`, `summary/processing.py` (2 schedulers), `worker/tasks.py` (2 tasks), `tests/conftest.py` (truncate list).
- Gateway: `providers.py` (clearer errors D-088; mocks for the 2 new skills), `models.py` (skill tiers), `policy.py` (`export-synthesise` may restore contact details), `tests/test_gateway.py` (+2 tests).
- Infra: `api.Dockerfile` (+ `python3-uno`, Liberation fonts).
- Web: `RfpDetailPage.tsx` (Export tab live), `router.tsx`, `navigation.ts` (Export Templates live), `components/ui/Modal.tsx` (extra-wide size), `api/types.ts`, `api/schema.d.ts`, `e2e/phase1-regression.spec.ts` (now checks a Phase 10 module).
- Docs: DECISIONS (D-079–D-088), OPEN_QUESTIONS (Q-54 answered, Q-10/23/24/25/26 defaults noted, Q-56–Q-59), API_DESIGN §2.8, DATABASE_DESIGN §3.6, USER_ROLES_PERMISSIONS §4.2, AI_WORKFLOW §9, roadmap.
- Frozen modules: no behaviour change. Export reuses read-only: `compliance.build_rows` / `current_responses` / `requirement_sections`, `requirements._ordered`, proposal-type helpers, library item model (publish), storage, scanner, validation.

## 5. Database changes (migration `0011`, additive)

New tables `export_templates`, `template_sections`, `template_placeholders`, `exports`. No existing table changed.
Applied to the Docker database (`alembic_version` = 0011).

## 6. API changes (additive)

`/export-templates` (list, upload, get, patch, versions, manifest, reanalyse, activate, default, archive,
suggest-guidance, preview, download); `/rfps/{id}/export/options`, `/rfps/{id}/export/readiness`,
`/rfps/{id}/exports`; `/exports/{id}` (get, download, preview, publish, regenerate, delete). Details: API_DESIGN §2.8.

## 7. Tests executed and results (2 Dec 2026)

| Check | Result |
|---|---|
| Backend tests | **234 passed** (15 new export tests; earlier phases unchanged) |
| Export tests (in the above) | analysis of the 3 masters (custom / outline-level heading styles, bindings, instructions); **golden fidelity** on all 3 masters: styles, numbering, theme, fonts, images, section breaks unchanged; headers / footers differ only by placeholder values; PAGE field kept; no placeholder left; instructions and comments removed; exact heading outline; split placeholder keeps formatting; compliance table in the template's table style; template API (upload, manifest edit, two response chapters refused, stale version refused, versions carry edits, activate, default moves, archive, preview, download, audit); upload validation and permissions (macro, wrong type, unknown domain, Team Member / Manager refused, RSBM template hidden from a DES user until shared); readiness + override (blocked without, 403 without permission, audited bypass counts, snapshot of answer versions, AI chapter written from 2 approved answers, document contents); member sees history but cannot export / download / delete; domain isolation (other-domain template is a hard block, not overridable); Excel fill (response column, formula-safe, hidden sheet removed, sign-off kept); publish / duplicate publish / regenerate / delete; AI off keeps template text |
| Gateway / web unit tests | 44 (2 new) / 45 passed |
| ruff, mypy, bandit (no medium / high), tsc, ESLint, build | clean |
| Smoke on the Docker stack | sample TMS master → export ready → **DOCX and PDF**; the PDF's table of contents has real page numbers; header "TMS Proposal — TLS-… Rev. A" and footer page numbers filled |
| Browser E2E, live stack | **12 passed** (including the new export test), 6 skipped (5 mock-only, 1 performance), **1 failed**: the summary test, because the AI account has no credit (the page shows "The AI provider account has run out of credit", D-088). In the first full run the RFP-management tests also failed once; they passed when re-run (3/3). |
| Browser E2E, mock AI (gateway temporarily on mock, restored to Anthropic afterwards) | export (both tests, incl. "[MOCK synthesis]" chapter), chat, requirements, compliance, documents-summary passed; **library-drafting failed** — see §8.2 |

## 8. Known issues and gaps

1. **AI credit exhausted** — all live AI features (summary, extraction, drafting, chat, compliance, chapter writing) fail until the Anthropic balance is topped up. Q-54 waits for it.
2. **Library search ranking (Phase 5, frozen — not changed):** with ~9,800 library chunks indexed today, a long query is now outranked by RSBM manual pages that match common words ("safety", "level"); the Phase 5 browser test that searches with such a query fails, and drafting / chat retrieval quality may suffer the same way. The item is still found with a precise query. Proposed fix (needs your approval because Phase 5 is frozen): rank keyword hits by the share of query terms they contain before `ts_rank_cd`, and tighten the test query.
3. Real Yokogawa masters not yet tested (Q-56); fidelity is proven on fictional masters with the same structure.
4. The DOCX asks Word to "update the fields" on first opening (to refresh the table of contents); the PDF is made by LibreOffice and can differ slightly from Word (Q-58).
5. Not built: per-chapter packages, priced / unpriced variants (Q-59); customer compliance templates in DOCX format; images and charts inside a filled Excel workbook are lost (warned).
6. Infrastructure: no new service; the API / worker image now includes `python3-uno` and Liberation fonts (image size grows). Exports run on the existing default queue.

## 9. Manual testing instructions

1. Open http://localhost:8080 → **RFP Settings → Export Templates** → **Upload template** → choose `samples/export-templates/DES-TMS sample proposal template.docx`, domain DES, type DES-TMS.
2. In the manifest: look at the 7 chapters (Commercial is "Keep as is" and optional), the placeholders (set **<<Revision>>** to fixed text "A"), the instructions to strip; click **Save & Accept** (status Ready, Active).
3. Open an RFP of type DES-TMS with requirements → tab **Export** → the template is suggested; read the readiness list (click an item to open the section).
4. Approve the answers (or, as Admin, use **Export anyway…** with a reason); fill **<<Yokogawa Ref>>**; **Generate export**.
5. In History: download **DOCX** and **PDF** (Word asks to update fields — answer Yes), **Preview**, **Publish to Library**, **Regenerate**, **Delete**. Check Settings → Audit Log for `export.create`, `export.override`, `export.download`.
6. Upload a new version of the template (Upload new version in the manifest), accept and activate it; check that your placeholder setting was kept.
7. For an RFP with an Excel questionnaire: Export → **Fill the customer's Excel questionnaire** → generate → download **XLSX**.

## 10. Regression testing

- All Phase 1–8 backend tests pass; all earlier browser tests pass except the two explained in §8 (AI credit; library search ranking).
- Shared code touched: gateway providers (all gateway tests pass), worker tasks / scheduling (additive), Modal component (new optional size), navigation (Export Templates live).

## 11. Approval

Please test (section 9) and approve Phase 9 so it can be frozen. Questions: **Q-56** (real masters), **Q-57**
(AI-written chapters), **Q-58** (PDF rendition), **Q-59** (packages / priced variants); still open: Q-45, Q-48, Q-50,
Q-55. Also: top up the AI credit (Q-54), and approve or decline the library search fix (§8.2).

Phase 10 will not start until you approve.

## 12. Addendum after review (2 Dec 2026): local AI, token use, proposal structure, realistic test data

Your feedback: AI drafts failed because the Claude credit ran out; generate as much as possible locally, use Claude
only for complex work; optimise and show token use; follow the structure of the training proposals (TLS-20-14-016
BAPCO, AMB-15-13-018 Taneco); Q-57 — chapters from answers, training documents and the library; no "[MOCK]" text;
a mock provider for tests and Haiku as the development model.

| Change | Decision |
|---|---|
| Local model **Qwen3 4B** (Apache-2.0) in a new internal `ollama` service; gateway mode `hybrid`: light / standard tasks local, heavy tasks on Claude with local fallback | D-089 |
| **AI Usage** page (Settings): tokens, cost, local / Claude / cache split, per task, model and day, budget; gateway response cache; medium thinking effort for heavy tasks; smaller output caps and chat context | D-090 |
| Templates built from the real proposals (`backend/scripts/make_templates_from_training.py`, output git-ignored); chapter depth 2 (sub-chapters written separately) | D-091 |
| Chapters written from approved answers **and** the content library / training proposals, never copying another customer's details | D-092 |
| Mock provider with realistic fictional fixtures; Claude **Haiku in dev / test** by default, production mapping in staging / prod, per tier by environment | D-093 |
| Test data with mock text archived | D-094 |
| Library auto-tagging by keyword match (free, instant) by default; AI tagging optional | D-095 |

**Measured local performance (this laptop, Docker, CPU only):** the model reads about 26 tokens/s and writes about
9 tokens/s. A chat answer with compact context takes about 1–3 minutes; a template chapter about 1 minute; a full
tender extraction would take far too long locally, so it stays on Claude (when credit is available). The first test
showed the background library indexing flooding the local model with tagging requests — tagging is now keyword-based.

**Found and fixed while testing on the real tenders:** dense specifications overflowed one extraction answer —
chunks are now split adaptively (D-097, TBBM: 959 requirements from 55 pages); a cut-off answer is now metered
(it is still billed); Content Library and chat page search ranked common-word pages and contents pages first
(D-096); chat excerpts are taken where the question's words are densest and prompt caching is limited to reused
documents (D-098); the Requirements tab did not refresh when it opened just before the automatic extraction.

**Q-54 (live answer evaluation, done):** 30 questions on the two real tenders, Claude Sonnet 5.5 (chat temporarily
routed to Claude for the run, then back to local). Marking sheet: `customer-data/q54/results.xlsx` (git-ignored, real
tender content). Engineer's first read: about 25 right, 3 partly right, 2 wrong; every question the tenders do not
answer was answered "not found"; no invented figures. Still missed: the HMI / PCS power supply clause (§4.16), which
loses against ESD power pages. AI cost of today's evaluation work: about US$2 (summaries, extraction with Haiku,
Sonnet chat).


**Final test results (after all corrections, 2 Dec 2026):**

| Check | Result |
|---|---|
| Backend tests | **243 passed** (export 19, chat 9, requirements 19, library 28, AI usage 1, …) |
| Gateway tests | **49 passed** (local provider, hybrid routing and fallback, response cache, prompt-cache scope, model profile, realistic mock fixtures) |
| Web unit tests, tsc, ESLint, build | 45 passed; clean |
| ruff, mypy, bandit | clean (bandit: only the existing low-severity asserts) |
| Browser E2E, live hybrid stack | all pass (12 incl. export; 6 mock-only / performance skipped) after the timing fixes |
| Browser E2E, mock provider | 7 of 7 pass (chat, compliance, export ×2, library drafting, requirements) |
| Local model on the real tender | answers (cost US$0); about 26 tokens/s read, 9 tokens/s write on this laptop |

Phase 9 was approved by you together with these corrections ("after all corrections and check / test all cases start
phase 10"); it is frozen as `phase-9-frozen` (D-099).
