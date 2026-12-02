# Phase 6 — Assets/Evidence & Compliance: Completion Report

| | |
|---|---|
| Date | 2 December 2026 |
| Branch | `phase/6-assets-compliance`. Phase 5 is frozen on `main`, tag `phase-5-frozen` (approved: "after checking and resolving proceed", D-057). |
| Status | **Delivered — awaiting your testing and approval.** Phase 7 has not been started. |
| AI usage | Built and tested on the mock provider (D-039). At your request the stack now uses the **live Anthropic provider** with a US$20 daily budget guard (D-063). |

> All code and configuration are unverified structural drafts. The engineering team stays accountable for validation, SAST and sandbox testing before any merge to staging or production.

## 1. Before Phase 6: training packs and Phase 5 approval

The DES Blending training materials were not in the Content Library because they had never been loaded. They are now loaded together with the DES TMS pack, the DES knowledge bank and the RSBM training pack and knowledge bank. Loading them exposed ingestion gaps that were fixed in Phase 5 before it was frozen; see `PHASE_5_REPORT.md` §10a and D-055 / D-056. Status at the time of this report:

| Folder | Items | Indexed | Approved on load |
|---|---|---|---|
| Training Pack DES (Blending + TMS) | 270 | 138 | 17 (final Yokogawa proposals and replies) |
| Knowledge bank DES | 5 | queued | 5 |
| Training Pack RSBM | 709 (upload complete) | queued | 120 |
| Knowledge bank RSBM | 652 | queued | 645 |

Indexing continues in the background on the laptop CPU (≈ 4–5 s per passage; RSBM needs more than a day). Items are visible and listed by folder at once. Stop `library-bulk-worker` to pause; browser uploads are indexed separately and stay fast.

## 2. Features implemented

| Area | Delivered |
|---|---|
| Evidence links (M07 "Add", Q-19) | Per requirement: link Content Library items (only from the RFP's domains the user belongs to, plus SHARED, D-053) or upload files (type-checked, virus-scanned), with a note; soft removal, audited. "Evidence required" is automatic for upload-format or evidence-type requirements and can be switched per requirement. Missing evidence is counted and shown on the requirement, on the Compliance tab and on the Assets tab (new "Evidence" panel under the tender files). |
| AI compliance assessment (M08) | Advisory verdict per requirement: fully / partially / non-compliant, missing, manual check, not applicable; risk; reason; suggested fix; suggested customer code and remark. Heavy tier (Opus 5.5, D-040), batches of 6, small schema (D-038). Full run gated until every requirement has an answer (Admin override with reason, audited); single rows any time; stale flag when the answer changes; per-batch failures isolated. |
| Rules enforced in code (D-060) | No answer → missing (no AI call). **A mandatory requirement without cited library content or linked evidence is never "fully compliant"** → manual check. Suggested codes outside the vocabulary dropped. Deterministic score = (fully + 0.5 × partial) / assessable × 100. |
| Customer-facing statement + verification (BR-061) | Code (from the RFP's vocabulary), clarification remark, cost / schedule impact; "Use suggestion" copies the AI's code. Verified / rejected by a reviewer, **never by the person who set the code**; audited with before / after. A changed answer or a changed statement puts the row back to "pending verification". |
| Vocabularies (BR-060, D-061) | House vocabularies per domain (DES `C CC N E A V na`, RSBM `C N E A V`), each code mapped to one of 9 internal statuses; Admins add customer vocabularies in Tenant Settings, one default per domain. An RFP's vocabulary can be changed by its owner; statements are converted through the internal status. |
| Compliance tab | Vocabulary, Assess all / Assess anyway (Admin), progress, KPI cards (score, fully, partial, non/missing, high risk, manual/skipped, verified, missing evidence), filters (needs attention, not verified, skipped), matrix (§, requirement, answer, AI assessment, statement, verification, evidence, actions: Statement, Verify, Re-assess, Skip). |
| Section page | New Compliance card (verdict, statement, verify, re-assess) and Evidence card (list, link library item, upload, remove, evidence required). |
| Matrix export (D-062) | Excel: Table of Compliance in the Yokogawa house layout + Deviation List + optional Internal review sheet; Word: the same tables. Any vocabulary; unmapped codes block the export with the rows listed; formula-injection guard; unverified rows counted and shown; audited. |
| Permissions | New `run_compliance` (Admin, Manager, Approver; RFP owners always) and `verify_compliance` (Manager, Team Member, Approver) in the matrix (Manage Users). |

## 3. Files created

| File | Purpose |
|---|---|
| `backend/src/yrfp/models/compliance.py` | `SectionEvidence`, `ComplianceVocabulary`, `RfpCompliance`, `ComplianceRun`, `ComplianceVerdict`, `ComplianceRow` |
| `backend/alembic/versions/0007_compliance.py` | Additive migration (6 tables, `sections.evidence_required`) |
| `backend/src/yrfp/compliance/{vocab,schemas,service,assess,export,router}.py` | Vocabulary mapping, rows / stats / permissions / statements / verification / evidence, AI assessment with code rules, XLSX / DOCX export, API |
| `backend/tests/test_compliance.py` | 10 tests: score fixture, vocabularies, gate + rules + stale + skip, batch failure isolation, four-eyes verification + reset, row permissions, export + mapping + injection guard, evidence, schema guard |
| `web/src/pages/rfps/ComplianceTab.tsx`, `SectionCompliance.tsx`, `compliance.api.ts` | Compliance tab, section cards, API hooks, export download |
| `web/src/pages/admin/ComplianceVocabulariesCard.tsx` | Tenant Settings card |
| `web/src/test/compliance.test.tsx`, `web/e2e/compliance.spec.ts` | Unit test (stats), browser E2E |

## 4. Files modified (dependency check done first)

| File | Change | Risk to earlier phases |
|---|---|---|
| `iam/catalog.py`, `seed.py` | Two permissions, house vocabularies (seeded once, idempotent) | None: only missing grants / rows are added |
| `models/requirements.py`, `models/__init__.py` | `evidence_required` column; model exports | Nullable column |
| `summary/processing.py`, `worker/tasks.py` | `schedule_compliance`, `assess_compliance` task (default queue) | Additive |
| `main.py` | Compliance routers | Additive |
| `gateway/providers.py` | Mock `assess-compliance` response | Other skills unchanged |
| `web`: `RfpDetailPage` (Compliance tab live), `SectionDetailPage` (two cards in the right column), `AssetsTab` (Evidence panel), `TenantSettingsPage` (vocabularies card), `requirements.api.ts` / `library.api.ts` (answers also refresh compliance data), `types.ts`, `schema.d.ts` | Placeholder "Compliance — scheduled for Phase 6" removed | No earlier test relied on the placeholder |
| `tests/conftest.py` | New tables in the per-test cleanup | Tests only |

## 5. Database changes

Migration `0007` (additive only; autogenerated and reviewed): `section_evidence`, `compliance_vocabularies` (partial unique index: one active default per domain), `rfp_compliance`, `compliance_runs`, `compliance_verdicts`, `compliance_rows`, and nullable `sections.evidence_required`. Applied to the existing Docker data (backup taken first: `pre-0007.dump`); existing rows unchanged.

## 6. API changes (additive)

See `API_DESIGN.md` §2.7. All Phase 1–5 endpoints and fields are unchanged.

## 7. Tests executed and results (2 Dec 2026)

| Check | Result |
|---|---|
| Backend tests | **201 passed** (10 new), coverage **93 %** (compliance module 84–100 %) |
| Gateway / embedder / web unit tests | 41 / 5 / 45 passed |
| ruff, mypy, bandit (CI settings), tsc, ESLint, build | clean |
| Migration 0007 on existing Docker data | applied; vocabularies seeded |
| Smoke test (HTTP) | 24/24 |
| Browser E2E (Docker stack) | **13 passed**, 1 skipped (grid performance needs a prepared RFP) — includes the new compliance flow: gate, evidence upload, assess, downgrade rule, statement from suggestion, no self-verify, Excel download, Assets evidence, vocabularies card |
| Export opens in an office suite | Excel and Word exports converted to PDF by LibreOffice in the API container (Microsoft Office not available here) |
| Score by hand | Fixture: 7 fully, 2 partial, 1 non, 1 missing → (7 + 1) / 11 = 72.7 %, matches |
| Live Anthropic calls | **None** (D-039); one live check of the compliance schema proposed (Q-49) |

## 8. Known issues and gaps

1. **Assessment quality is unmeasured.** Mock only; the evaluation against Yokogawa's real codes (BAPCO and others, AI_WORKFLOW §10) needs live calls and a test set.
2. The model sees the answer, linked evidence names and the number of cited passages — it does not retrieve extra library content during assessment.
3. The export writes Yokogawa's house layout; filling the **customer's own** compliance workbook in place is Phase 9 (Q-24).
4. Admins cannot verify statements by default (Phase 0 matrix, Q-48); they can enable `verify_compliance` in Manage Users.
5. "Noted" and "Comply with Comments" count as "comply with clarification" and are not on the deviation list (Q-50).
6. Evidence files are not indexed into the library (they stay with the RFP); promote them to the library by uploading there.
7. Library indexing of the RSBM packs will take more than a day on this laptop (see §1).
9. Fixed after the report (user check, 2 Dec 2026): (a) library items failed with "Indexing failed." when a page heading was longer than 200 characters (Vietnamese specifications) - headings are now shortened and errors name their cause; (b) the waiting queue is rebuilt with **approved items first**, so drafting sources are searchable sooner; (c) the "files cannot be processed" on RFPs were test RFPs with fake PDFs - archived, and the tests now upload a valid PDF (D-064); (d) **live AI is on** with a US$20 daily budget guard (D-063).
8. Fixed during this phase: re-uploading a file identical to an **archived** library item failed with a server error and lost its whole upload batch (the duplicate check ignored archived items, the database key does not). It is now skipped with "restore it instead"; regression test added.

## 9. Manual testing instructions

The stack is running with the mock AI provider (no billed calls).

1. Open http://localhost:8080 and sign in as `dev.admin@example.com`.
2. Open (or create) an RFP with a few requirements → **Compliance** tab: the amber note says how many still need an answer; **Assess all** is disabled. As Admin, **Assess anyway…** asks for a reason.
3. Answer the requirements (Requirements → a requirement → **Write answer**). On one, use the **Evidence** card: **Upload file** or **Link library item**.
4. **Compliance → Assess all**: the one with evidence becomes "Fully compliant"; a mandatory one without evidence shows "Manual check" + "No evidence". Edit an answer → its assessment shows "Stale"; use the row's **Re-assess** button.
5. **Statement** → **Use suggestion** (or pick a code, add a clarification and an impact). The row shows "Pending verification"; you (who set it) have no **Verify** button. Sign in as a Manager / Approver of the domain to verify or reject; then change the answer — the row is pending again.
6. **Export matrix → Excel / Word**; try exporting in another vocabulary (create one in **Tenant Settings → Compliance vocabularies** without a "comply with clarification" code to see the blocking message).
7. **Assets** tab: the Evidence panel lists requirements needing evidence and what is linked.

## 10. Regression testing

- All 191 Phase 1–5 backend tests pass unchanged; 40 earlier gateway tests and 43 earlier web unit tests pass.
- All 12 earlier browser tests pass against the rebuilt stack.
- Smoke test 24/24.

## 11. Approval

Please test (section 9) and approve Phase 6 so it can be frozen. Open questions:
- **Q-49:** may I make one live compliance-assessment call on fictional content to check the schema?
- **Q-48:** should Admins verify compliance statements, and is four-eyes always required?
- **Q-50:** confirm that "Noted" / "CC" mean "comply with clarification" and stay off the deviation list.
- Still open from Phase 5: **Q-45** (manager library rights).

Phase 7 will not start until you approve.
