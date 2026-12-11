# Phase 12 Report — Master Proposal TOC for DES-TMS

Branch `phase/12-master-toc-proposals` (from `main` at `f48d0ad`). Status: **approved and frozen 10 Dec 2026** (tag `phase-12-frozen`, D-125).
All code is an unverified draft: the engineering team remains accountable for review, static analysis (SAST) and
sandbox testing before any merge to staging or production.

## 1. Before Phase 12

Phase 11 was approved and frozen (`phase-11-frozen`). The Phase 12 plan ([PHASE_12_PLAN.md](PHASE_12_PLAN.md)) was
approved by the user on 10 Dec 2026 with answers to Q-60–Q-65 (plan §5). The same message brought new RSBM material:
the evaluation checklist, GS documents and templates, the wider Control & Safety System scope, and questions about
per-chapter output. These are recorded as a proposed **Phase 13** (plan §6). Phase 12 keeps to DES-TMS, but the engine
is generic (catalogue + templates per proposal type), so RSBM can reuse it.

## 2. Work done (the user's seven rules)

| Rule | Result |
|---|---|
| **1. Master TOC as the default; conditional sections only when triggered; buyer structure when prescribed** | Catalogue `outline/catalog/des_tms_v1.json` built from the client's final TOC (`scripts/build_master_toc_catalog.py`): 73 sections (incl. 4.2.1 third-party software and licences, client note), 95 codes. `outline/logic.py`: core sections always in; conditional ones from the tender's codes; 2.9 removed when the tender forbids assumptions or deviations; 1.4 Mode A / B; children follow parents; numbering closes up. Changes by a person need a reason and are shown as "Included / Excluded by …". Buyer structure (Q-62): manual chapter order, buyer chapters and a cross-reference table (D-122). |
| **2. Tag each requirement with its code; answer it in the matching section with its clause number** | `masterCode` is part of the extraction call (Opus, no extra call). Tenders extracted earlier are re-tagged with the new `tag-master-codes` skill (Opus, Q-61), in batches of 40. A code set by a person is never overwritten (D-119). Clause tables in each section keep the tender's clause number. Master-code column, filter and override on the Requirements tab. |
| **3. Format always present; names, CVs, references, prices and design figures left blank** | The template's tables stay even when empty. AI drafts (`draft-outline-section`, Haiku, cached per section) pass a guard that replaces prices, names, counts, years of experience and performance figures with "[to be filled by the bid team]". |
| **4. Compliance table in the template format** | `outline/workbook.py` from the client's compliance template: one sheet per tender document, tender order with headings, one tick per row, the Check formula, Summary sheet with the deviation flag, Deviation List or "No deviations". Customer variant drops the INTERNAL columns and Read me. |
| **5. Architecture reused from the closest past proposal, no other customers' names** | Figures are read from library Word proposals (`outline/assets.py`), with their heading, caption and OCR text. Candidates are ranked by proposal type, wording and age. Other customers' names and site labels are flagged; the customer export is blocked until engineering marks the drawing reviewed or uploads its own (Q-63, D-121). |
| **6. Internal draft and customer export** | Internal draft from the client's final template, with the platform's reason, owner and clause count under every heading, plus an annex of held requirements. Customer export from the client's customer-view template (D-120), with a final leak check that fails the export if internal text remains. Separate commercial volume when the tender asks for it. Both downloads (DOCX, XLSX, optional PDF) appear in the Export tab history. |
| **7. Unmapped requirements held and flagged** | Unknown codes become `U1`. Unmapped, out-of-scope and "section excluded" requirements are listed on the Outline tab and in the internal annex, and block the customer export until resolved or overridden with a reason. |

**Q-65 (server):** the client's template files and catalogue are committed as package data (D-118), so CI/CD and the
Docker image carry them. Verified on a rebuilt local image: `alembic current` = `0013 (head)` and the catalogue and
templates load inside the container.

### Speed-ups added after the first report (user request, 10 Dec 2026, D-123)

Same models, prompts and effort; only the waiting is removed.

| Change | Effect |
|---|---|
| File notes, "Draft all" and outline section drafts send their AI calls at the same time (`YRFP_AI_PARALLEL_CALLS`, default 4) | Measured live on the laptop (Haiku): 3 file notes 5.4 s one by one, 1.9 s four at a time. A 40-section "Draft all" is expected to take about a quarter of the time. |
| New `interactive` queue and `worker-fast` service for summary, drafts, exports and template guidance | These no longer wait behind a long extraction or compliance run. The main `worker` also serves the queue, so nothing is stuck if `worker-fast` is down. |
| The export is ready when the DOCX / XLSX are saved; the PDF follows. "Also produce a PDF" is off by default | Downloads are available before LibreOffice runs; a PDF failure no longer affects the DOCX. |
| Fix (older than Phase 12): the RFP page refreshes itself while files are being read | The Assets tab showed "Queued" until reload when the Summary tab was closed early. This was the cause of the `documents-summary` E2E failures. |

Not changed, to keep quality: Opus for extraction and compliance, thinking effort, and extraction parts read in order.
**Staging needs the new `worker-fast` service** when this branch is deployed (`compose.prod.yml` includes it, 512 MB).

### Staging test fixes (D-124)

From the testers' "Scopewright V1 testing" document (three bugs, found on staging before this branch was deployed):

| Bug | Cause | Fix |
|---|---|---|
| The same upload marks a different main document | The New RFP dialog marked the first file of the selection, and that order depends on how the files are picked | The main document is suggested from the file names, type and size; same files, same suggestion. The user's choice is kept. |
| `Attachments.pdf` "Scan failed" | Shown when the scanner cannot be reached or gives no verdict (for example during a signature reload); there was no retry and the message read like a threat | Scanner retries; "Process again" scans the file again; separate messages for "could not check" and "threat found". |
| "Draft all" 1 of 234, 1 failed, no progress after 6 minutes | Reason not visible in the screenshot. A run whose worker stopped (restart, deploy, memory) stayed "running" for ever | The bar shows the latest failure reason; a run resumes when its task is delivered again. Root cause on staging still to confirm from the failed section's reason or the worker log. |

## 3. Files created

- Backend: `src/yrfp/outline/{__init__,catalog,logic,tagging,service,schemas,router,render,workbook,draft,assets,exporter}.py`,
  `outline/catalog/des_tms_v1.json`, `outline/assets/des_tms/{proposal_template.docx,customer_template.docx,compliance_template.xlsx}`,
  `models/outline.py`, `alembic/versions/0013_master_toc_outline.py`, `scripts/build_master_toc_catalog.py`,
  `tests/test_outline.py`.
- Web: `src/pages/outline/{OutlineTab.tsx,outline.api.ts}`, `src/test/outline.test.tsx`, `e2e/outline.spec.ts`.
- Backend: `tests/test_ai_parallel.py` (D-123).
- Docs: this report.

## 4. Files modified

- Backend: `requirements/{extraction,schemas,service}.py` (master code in extraction and lists), `models/{__init__,requirements}.py`,
  `export/{service,router,schemas}.py` (master-TOC rendering, commercial download, regenerate), `summary/processing.py`
  and `worker/tasks.py` (tagging job), `main.py` (routers), `pyproject.toml` (package data), `openapi.json`.
- Gateway: `models.py` (two skills), `providers.py` and `mock_fixtures.py` (mocks), `tests/test_gateway.py`.
- Web: `RfpDetailPage.tsx` (Proposal outline tab), `RequirementsTab.tsx` (master-code column and filter),
  `ExportTab.tsx` (commercial download), `api/{schema.d.ts,types.ts}`, `test/requirements.test.tsx`.
- Docs: `DECISIONS.md` (D-118–D-122), `RUNBOOKS.md` (§10), `PHASE_12_PLAN.md` (§5 answers, §6 RSBM / Phase 13),
  `DEVELOPMENT_ROADMAP.md`.

## 5. Database changes

Migration `0013` (additive): `sections.master_code`, `master_code_source`, `master_code_reviewed`; new tables
`proposal_outlines` (per-RFP rules, overrides, order, buyer chapters, cross-references, role owners, architecture,
draft cache; optimistic version) and `library_assets` (figures from library documents). Downgrade provided.

## 6. API changes

`GET /master-catalogs/{id}`; `GET|PATCH /rfps/{id}/outline`; `POST /rfps/{id}/outline/tagging`, `/apply-owners`,
`/exports`; `GET /rfps/{id}/outline/architecture/candidates`, `/image`; `PUT /rfps/{id}/outline/architecture`;
`POST /rfps/{id}/outline/architecture/upload`; `PUT /sections/{id}/master-code`. `GET /exports/{id}/download` accepts
`format=commercial`. Section list items carry `masterCode`, `masterCodeSource`, `masterCodeReviewed`. Every change is
audited (`outline.update`, `outline.architecture`, `outline.tagging_started`, `requirement.master_code`, `export.*`).

## 7. Tests executed and results (10 Dec 2026)

| Suite | Result |
|---|---|
| Backend (`pytest`, one session) | **316 passed** (17 min), including `test_ai_parallel.py`, PDF-after-DOCX, scanner retry and rescan, and "Draft all" failure reason and resume after a worker restart. |
| Gateway | **54 passed** |
| Web unit (`vitest`) | **52 passed** (incl. main-document suggestion); `tsc` and `eslint` clean |
| Lint / types | `ruff check`, `ruff format --check`, `mypy src` clean (backend 147 files, gateway) |
| Live E2E (Claude stack, rebuilt images) | **17 passed**, 7 skipped (mock-only), after the speed-ups and the staging fixes. |
| Mock E2E (`E2E_AI=mock`) | **23 passed**, 1 skipped, including both outline specs. |

Outline tests cover: the client's T01 (BAPCO) trigger row reproduced with fictional clauses; unmapped and excluded
requirements held, not forced; rule detection; the never-generate guard; customer export free of internal content;
renumbering; clause numbers kept; workbook (one code per row, V/A flagged when forbidden, internal columns removed);
figure extraction and name flags; API permissions, version conflict and audit; tagging with unknown codes → `U1`
and human codes kept; internal and customer exports end to end, including the block and the override.

## 8. Known issues and gaps

- **Live BAPCO check (WP8) not yet run.** The approved check (Q-64) was to run on the staging BAPCO RFP after this
  branch is deployed there. CI has no deploy job and the branch must not be merged before approval, so staging does
  not run this code yet. The laptop stack has no BAPCO RFP; a local check would need a fresh Opus extraction of the
  4.5 MB tender (more than the US$3–6 approved). **Decision needed:** deploy the branch to staging for the check, or
  approve the local run and its higher cost.
- Architecture name flags need Tesseract OCR (present in the worker image); without it no names are flagged, but the
  customer export still waits for engineering review.
- The Export tab preview shows the first 600 blocks; the internal annex at the end of long drafts is only in the DOCX.
- Separate commercial volume: rendered from the same template (chapter 6 only); the buyer's own price schedule format
  (A3.1) is not generated.
- Figures are extracted from Word proposals only (not PDF), on first search (backfill).
- RSBM items (checklist as acceptance test, GS documents, Control & Safety scope, per-chapter files with revisions)
  are **not** in Phase 12; see plan §6 (proposed Phase 13).

## 9. Manual testing instructions

1. Rebuild and start the stack (RUNBOOKS §2); migration 0013 runs automatically.
2. Create an RFP with proposal type **DES-TMS** and a tender file; after extraction open **Proposal outline**.
3. Check the tender rules (hints quote the tender), confirm them, set role owners, "Apply section owners".
4. Review sections: reasons, excluded sections, Mode A / B; exclude one with a reason.
5. Requirements tab: master-code column and filter; change a code (marked reviewed).
6. Architecture: "Find past drawings" (needs a DES-TMS Word proposal in the library), choose one, check flags, mark
   reviewed or upload a drawing.
7. Generate **Internal draft**, then **Customer export**; download DOCX and XLSX from the Export tab. Check the customer
   files contain no grey / purple / amber boxes, no AI notes and no internal columns.

## 10. Regression testing

All existing backend, gateway, web and E2E suites were run (section 7). The existing template-based export is
unchanged: master-TOC exports are selected only by `options.mode = "master_toc"`.

## 11. Approval

Approved by the user on 10 Dec 2026 ("if all testing ok merge phase 12 to main") after all suites passed. Merged to
`main` and tagged `phase-12-frozen` (D-125). Still open: the live BAPCO check on staging (section 8), to run once staging
runs this release.

## 11. Post-freeze fixes from the live BAPCO check (11 Dec 2026, D-127)

The live check on staging (US$3.37) found four issues; all are fixed on `main` (no migration):

| Issue | Fix |
|---|---|
| Only the main file was extracted, so FILE NO.2 rules (no deviations / assumptions, CVs) were missing | Not a code bug (supporting files are opt-in); FILE NO.2 and NO.3 were included on test-01 and it was re-extracted |
| Master codes for the same clauses changed between runs (D8, D9, D16 found, then lost) | Code legend carries the client's trigger rule per code plus coding rules; unchanged clauses keep their code on re-extraction |
| A Draft-all run lost its worker during a deploy and stayed "running", blocking new runs | Stalled detection (15 min), Cancel and Resume |
| 3 outline section drafts cut off | 4000 output tokens, one retry with 8000 |

After re-extraction, test-01 matched 16 of the 23 T01 sections (13/17 in, 3/6 out; 1.4 Mode A; the no-deviation
rule detected and awaiting the bid team's confirmation, which removes 2.9).
