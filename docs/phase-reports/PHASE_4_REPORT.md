# Phase 4 — Requirements Extraction and Management: Completion Report

| | |
|---|---|
| Date | 1 December 2026 |
| Branch | `phase/4-requirements` (pushed to the private GitHub repository). Phase 3 is frozen on `main`, tag `phase-3-frozen`. |
| Status | **Approved and frozen** 1 Dec 2026 (`main`, tag `phase-4-frozen`) after the open cases in §12 were closed. |
| AI usage | **Mock provider only (D-039).** No billed AI calls were made in this phase. |

> All code and configuration are unverified structural drafts. The engineering team stays accountable for validation, SAST and sandbox testing before any merge to staging or production.

## 1. Your two decisions (recorded first)

| Decision | What was done |
|---|---|
| **D-039 Testing phase → no billed AI calls** | Tests, development and the Docker stack use the mock provider (`YRFP_GW_PROVIDER=mock`, unchanged). The mock now returns realistic extraction results: requirements built from the supplied pages (numbered headings → sections, shall/must → mandatory, should/may → good to have), each with a valid page citation. It reports `mock/<model that would be used>`, so the model choice per task can be checked at no cost. Open question **Q-43** asks for your go-ahead before any live call. |
| **D-040 Model per task (resolves Q-40)** | The gateway maps each skill to a tier: **heavy → Claude Opus 5.5** (RFP summary, **requirements extraction**, compliance verdicts, drafting), **standard → Claude Sonnet 5.5** (refine one answer, chat, key dates), **light → Claude Haiku 5.5** (file explainer notes, tagging, classification). Callers cannot up- or downgrade a known skill. Each tier and single skills can be re-pointed in configuration. The refusal fallback is sent only to Opus 5.5 and Sonnet 5.5 (Haiku 5.5 has none). Prices updated (per million tokens): Opus 5.5 $4/$20, Sonnet 5.5 $2/$10, Haiku 5.5 $0.10/$0.50 (higher above 100K-token prompts). Verified in Docker: explainers ran as `mock/claude-haiku-5-5`, summary and extraction as `mock/claude-opus-5-5`. |

## 2. Features implemented

| Area | Delivered |
|---|---|
| **Extraction** | Runs automatically after the first upload (after processing and the summary), or with **Re-extract**. Uses the main document and the files ticked "Extract requirements"; superseded files are skipped. Long tenders are sent **in parts of about 25 pages**; headings still open from the previous part are passed on, and clause numbers place `5.2.1` under `5.2`. Each node has role (requirement / informational / instruction / evaluation criteria), required level, response format, category, confidence, verbatim text and **page citations verified in code**. A requirement with no valid page reference is **not imported** and counted. The selected proposal types' AI context is in the prompt. |
| **Tree and statuses** | Groups and leaves with paths (the tender's own clause numbers where given), "N requirements" per group. Informational leaves are **acknowledged automatically** and left out of the drafted count; instructions are confirmed; requirements go Pending → Drafted → Submitted → Approved, or Changes requested. The RFP owner becomes owner of every leaf that needs work. RFP status: New → Extracting → Extracted → In progress (first answer). |
| **Completeness check** | Deterministic (no AI): every shall / must / required / mandatory sentence that no requirement covers is listed ("N sentences … may be missing — Show them"). **Add as requirement** creates a section under the one citing that page; **Dismiss** hides it for good. |
| **Re-extract** | An upsert, never duplicates: unchanged clauses keep answers and assignments; a **reworded clause is updated in place and flagged** with its old wording (approved answers then need re-approval); new clauses are added; vanished clauses are soft-deleted and listed with their answer count. **Review changes** shows added / changed / removed, and **Restore removed sections** brings them back. Manual sections and your type changes are kept; sections a person deleted stay deleted. |
| **Requirements grid** | Columns: select, Section (expand/collapse, path badge), Type, Level, Status, Confidence, Assignees, Target date, Updated. Presets **All / My open / Submitted / Approved**, filters by type and status, search, Expand/Collapse all. Progress: Requirements drafted/total, Instructions confirmed/total, Approved, Drafted %. **Bulk assign** (user, role, target date) is all-or-nothing with per-row reasons. **Add Section** (manual). |
| **Section detail page** | Breadcrumb, status/type/level badges, **Outline** with per-node status, **Requirement (from RFP)** with source chips (open the page text), Format / Category / Confidence / Versions, **Edit details** (name, text, type, level, format, category; type override recorded), **Delete**, **Activity** timeline (who changed what, before → after). |
| **Answers, versions, review** | Manual answers saved as **versions** (never edited in place; older versions readable and can be made current). Editing from a stale version is refused (409). **Submit for review**, **Approve section**, **Request changes** (comment required), **Confirm** for instructions. **No self-approval**: the author of the current answer cannot approve it. Editing an approved answer → **Needs re-approval**. Review history is immutable. **Comments** with resolve. |
| **Assignees** | Owner / Contributor / Reviewer per section; adding an owner replaces the old one; **Assign me: Owner · Reviewer · Contributor**; target date. Assignees must belong to one of the RFP's domains and are added to the RFP team so they can open it. |
| **Permissions** | Enforced in the API (§5 of `USER_ROLES_PERMISSIONS.md`, new §4.4). Other domains and non-team members get 404; joint RFPs are visible to either domain; archived RFPs are read-only. Every change records who made it (D-037). |

## 3. Files created

- **Gateway:** `src/yrfp_gateway/models.py` (skill → tier → model, fallback support)
- **Backend:**
  - `src/yrfp/models/requirements.py`
  - `alembic/versions/0005_requirements.py`
  - `src/yrfp/requirements/{__init__,extraction,completeness,service,schemas,router}.py`
  - `tests/test_requirements.py`
- **Web:**
  - `src/pages/rfps/{RequirementsTab,SectionDetailPage}.tsx`, `src/pages/rfps/{requirements.api,requirementsTree}.ts`
  - `src/test/requirements.test.tsx`, `e2e/requirements.spec.ts`
- **Docs:** this report

## 4. Files modified (dependency check done first)

| File | Change | Impact on frozen phases |
|---|---|---|
| `gateway/src/yrfp_gateway/{app,providers,pricing,schemas}.py`, `gateway/tests/test_gateway.py` | Model per skill, fallback only where supported, prices, mock extraction, response reports `tier` | Phase 3 gateway behaviour changes **by your decision**: light/standard skills no longer use Opus. All 19 earlier gateway tests pass (one default-model assertion updated) |
| `backend/src/yrfp/ai/client.py` | Records the tier the gateway actually used in `ai_calls` | Additive |
| `backend/src/yrfp/rfps/status.py` | `extracting` may return to `drafting` / `in_progress` (a re-extraction restores the status it started from) | Additive transitions only; Phase 2 status tests pass |
| `backend/src/yrfp/worker/tasks.py`, `summary/processing.py` | New `extract_requirements` task; first upload schedules extraction after the summary | Phase 3 flow unchanged otherwise. **One Phase 3 test assertion updated**: the upload test now sees a third AI call (`extract-rfp-requirements`) |
| `backend/src/yrfp/core/config.py`, `main.py`, `models/__init__.py` | Chunk settings, routers, models | Additive |
| `backend/tests/conftest.py` | New tables in the cleanup list | Test-only |
| `backend/scripts/docker_processing_check.py` | Adds the requirement-extraction check | — |
| `backend/openapi.json`, `web/src/api/{schema.d.ts,types.ts}` | Regenerated / new type aliases | Additive |
| `web/src/pages/rfps/RfpDetailPage.tsx`, `TeamCard.tsx`, `web/src/router.tsx` | Requirements tab live, section route, team card text | Phase 2–3 browser tests pass unchanged |
| `docs/DECISIONS.md` (D-039…D-044), `OPEN_QUESTIONS.md` (Q-40 resolved; Q-43, Q-44), `AI_WORKFLOW.md`, `API_DESIGN.md`, `DATABASE_DESIGN.md`, `USER_ROLES_PERMISSIONS.md`, `DEVELOPMENT_ROADMAP.md` | Documentation | — |

No new third-party dependencies (Python or npm).

## 5. Database changes

Migration **`0005_requirements`** is additive (no existing table or row changed) and was applied to the Docker database, which already held 22 RFPs from Phases 2–3 (a backup was taken first), with no issues:
- `sections` (tree, role, level, format, category, status, citations, `extraction_key` UNIQUE per RFP, `extraction_anchor`, previous wording, soft delete, version);
- `section_assignees` (one owner per section, partial unique index);
- `responses` (versions, one current per section, partial unique index);
- `section_comments`; `review_actions` (**append-only**, same trigger as the audit log);
- `rfp_extractions` (status per RFP), `extraction_snapshots` (re-extraction change lists), `extraction_findings` (completeness).

Existing RFPs show "Requirements have not been extracted yet" with an **Extract requirements** button.

## 6. API changes (additive)

`GET/POST /rfps/{id}/sections` (filters `preset`, `type`, `status`, `sectionType`, `assignee`, `q`), `POST /rfps/{id}/sections/bulk-assign`, `GET /rfps/{id}/extraction`, `POST /rfps/{id}/extract`, `GET /rfps/{id}/extract-completeness`, `POST /rfps/{id}/findings/{fid}/add|dismiss`, `POST /rfps/{id}/sections/snapshot/{sid}/restore|dismiss`, `GET/PATCH/DELETE /sections/{sid}` (PATCH with `If-Match` → 412 when stale), `PUT /sections/{sid}/target-date`, `POST /sections/{sid}/assignees`, `DELETE /sections/{sid}/assignees/{userId}?role=`, `GET /sections/{sid}/audit`, `POST /sections/{sid}/responses` (stale `baseVersionNo` → 409), `POST /sections/{sid}/responses/{rid}/promote`, `POST /sections/{sid}/submit|approve|request-changes|confirm`, `POST /sections/{sid}/comments`, `POST /sections/{sid}/comments/{cid}/resolve`. Gateway `/v1/complete` responses gain `tier`. Details: `API_DESIGN.md` §2.5.

## 7. Tests executed and results (1 Dec 2026)

| Suite | Result |
|---|---|
| Backend pytest (real PostgreSQL; schema from migrations 0001–0005) | **165 passed** (150 earlier + 15 Phase 4); coverage **93%** |
| Backend ruff, format, mypy `--strict`, bandit (`-ll`, as in CI) | Clean |
| Gateway pytest (fake Anthropic SDK client) | **34 passed** (19 earlier + 15 new: request shape per model, Haiku without fallback, mapping, overrides, prices, mock extraction); ruff and mypy clean |
| Web unit tests, `tsc`, ESLint, build, `npm audit` | **38 passed** (33 + 5); clean; 0 vulnerabilities |
| **Docker stack** (rebuilt; mock AI) | Migration 0005 applied to existing data. **Smoke 24/24.** **Container check 5/5** (new: requirements extracted with valid page citations — 5 sections, 3 requirements). `ai_calls` shows explainers on `mock/claude-haiku-5-5`, summary and extraction on `mock/claude-opus-5-5`, cost $0 |
| **Browser E2E** against http://localhost:8080 | **11/11** (10 earlier + new Requirements flow: upload → automatic extraction → completeness finding added → answer, submit, self-approval blocked → second user requests changes, then approves → version history → type override in Activity → bulk assign → re-extract keeps rows and the approved answer). The E2E run found and fixed one real defect (the findings dialog closed itself when the last finding was handled). A scripted run of the manual amendment scenario (§9 step 7) found a second: an unrelated new clause was paired with a removed one because they shared boilerplate ("The Contractor shall provide…"); matching now compares content words only (regression test added), and the scenario gives exactly 1 added, 1 changed (answer kept), 1 removed |
| Live Anthropic calls | **None** (D-039) |

What the backend tests prove (fictional data):
- citations to pages that don't exist are dropped and counted; a requirement with only invalid citations is not imported;
- extraction uses the heavy tier and the selected proposal types' context; each chunk is metered;
- long tenders are extracted in parts and a heading repeated across parts is not duplicated;
- re-extracting the same tender adds 0 rows; an amended tender gives 1 added, 1 changed (answer kept, old wording shown), 1 removed (restorable);
- type overrides survive re-extraction and are audited with old and new values; person-deleted sections stay deleted;
- bulk assign is all-or-nothing; assignees outside the RFP's domains are refused; assignees join the team;
- stale edits are refused (409 / 412); request changes without a comment is 422; self-approval is 403; editing an approved answer sets "Needs re-approval" and drops it from the approved count; review history cannot be updated;
- permission matrix: non-team DES member → 404; RSBM manager on a DES RFP → 404, but can see and extract a joint DES+RSBM RFP; team reviewer can read and comment but not restructure, assign or answer; a DES approver can approve without assignment but cannot answer; archived RFPs are read-only;
- the extraction schema stays within the grammar limits (no unions, all properties required, string citations, no nested objects; guard test).

## 8. Known issues and gaps

1. **The extraction schema has not been checked against the live API yet** (D-038 says every new schema needs one live check). This waits for your go-ahead (Q-43). The mock does not enforce Anthropic's grammar limit; the guard test keeps the schema small.
2. **Extraction quality on real tenders is unmeasured.** The roadmap's recall target needs a fictional evaluation set and live calls; it is ready to run once live use is approved (Q-21, Q-43).
3. **Self-approval is blocked for everyone**, including a one-person bid (Q-44).
4. Removing someone from the RFP team (Phase 2 screen) does not remove their section assignments; they lose access to the RFP but stay listed on those sections until reassigned.
5. If the RFP owner changes, sections keep the previous owner until reassigned.
6. Addendum precedence (an addendum overriding clauses of the main specification) is not automatic yet; re-extraction flags changed wording instead.
7. The grid renders every row (no virtualisation). The 2,000-row / 1-second target was not measured in a browser; typical tenders (200–500 sections) render instantly.
8. Answers are plain text. Rich text, AI drafting, library matches, evidence attachments and bulk approve come in Phases 5 and 7.
9. Not in this phase: per-requirement compliance codes (Phase 6), notifications and the Assignments page (Phase 7).

## 9. Manual testing instructions

The stack is running with the mock AI provider. Nothing you do triggers a billed call.

1. Start or refresh the stack (already done for this report):

```powershell
docker compose -f infra/docker/compose.yml --env-file infra/docker/.env up -d --build
```

2. Open http://localhost:8080 and sign in as `dev.admin@example.com`.
3. **New RFP** → tick **DES - TMS** → upload a PDF or Word file with numbered headings and "shall / should / is required" sentences (fictional text only).
4. Open the **Requirements** tab. Within a few seconds the tree appears (mock extraction). Check:
   1. paths, "N requirements" on groups, Acknowledged informational rows;
   2. the amber banner → **Show them** → **Add as requirement** or **Dismiss**;
   3. presets, filters, search, Expand/Collapse all.
5. Click a requirement row:
   1. click a source chip (e.g. "F1 p.2") to see the page text;
   2. **Write answer** → **Save as new version** → **Submit for review**. You cannot approve your own answer;
   3. add a colleague as **Reviewer** (or create a DES user in Manage Users), sign in as them, **Request changes** or **Approve section**;
   4. **Edit details** → change the type → open **Activity**.
6. Back on the grid: tick rows → **Assign**. Try a contributor on an informational row: nothing changes and the reason is shown.
7. **Re-extract**: rows and answers stay, nothing is duplicated. To see the change list (the main document is locked, D-017, so use a second file):
   1. create an RFP with a main document plus a second tender file ticked "Extract requirements";
   2. answer one requirement from the second file;
   3. on **Assets**, mark the second file superseded and upload a reworded copy (one sentence changed, one removed, one added) with "Extract requirements" ticked;
   4. **Re-extract** → **Review changes**: 1 added, 1 changed (answer kept, old wording shown on the section), 1 removed → **Restore removed sections**.
8. Sign in as an RSBM-only user: a DES-only RFP is not visible; a joint DES + RSBM RFP is.
9. Open an existing RFP from earlier phases: Requirements shows **Extract requirements**.

## 10. Regression testing

- All 150 Phase 1–3 backend tests pass; one Phase 3 assertion was updated for the new automatic extraction call.
- All 19 earlier gateway tests pass; the default-model assertion was updated for D-040.
- All 33 earlier web unit tests and all 10 earlier browser tests pass against the rebuilt stack. Smoke test 24/24.
- Phase 1–3 API fields are unchanged (additions only).

## 12. Open cases closed after review (1 Dec 2026)

| Open case | Outcome |
|---|---|
| Live check of the extraction schema (Q-43) | **Done, one call (D-046).** Claude Opus 5.5, heavy tier, effort high, on a fictional 3-page TMS tender with an answer key: schema accepted, `end_turn`, 16 s, **US$0.052**. **11/11 obligations found** (including "will", "is required to", should/may and an evaluation criterion); role, required level and cited page correct for 11/11; 0 citations dropped; 19 nodes with paths 1 … 5.1. The stack stayed on the mock provider. |
| Extraction quality on real tenders | The live sample above is small (one tender, 11 obligations). A recall figure for real tenders still needs a larger fictional evaluation set and more live calls (Q-21); real customer tenders are not used in tests. |
| Self-approval (Q-44) | **Changed per your answer (D-045):** the section owner and the RFP owner may approve their own answer; contributors still need someone else. New test; E2E updated (the admin owner sees "Approve section"). |
| Team removal left assignments | **Fixed:** removing a member removes their section assignments on that RFP; sections they owned return to the RFP owner; audited (`section_assignments_removed`). New test. This touches the frozen Phase 2 `remove_member` (additive call). |
| 2,000-row grid speed | **Measured, then fixed.** First measurement missed the target (first render 1.3 s, expand-all 1.27 s). The grid now renders only the rows in view above 200 rows. Re-measured in Chrome on 2,000 fictional sections (`backend/scripts/seed_large_tree.py`, `web/e2e/grid-performance.spec.ts`): API 0.27 s, first render 0.39 s including the API call, collapse-all 0.11 s, expand-all 0.08 s, one toggle 0.08 s, scroll to the last row 0.05 s. A dependency (`@tanstack/react-virtual`) was not added; the windowing is ~40 lines of our own code. |
| Scenario coverage | New edge-case test (filters by assignee/none/status, groups refuse answers, submit/approve/confirm without an answer, extraction already running, missing finding/snapshot, invalid ids, invalid parent, dismissed findings stay dismissed, contributor cannot resolve others' comments, set target dates or promote versions, removing a non-existent assignee). |

Updated results: backend **168 passed** (coverage 94%), mypy/ruff clean, web unit tests **39 passed**, browser E2E **12/12** (11 + grid performance), smoke and container checks unchanged.

## 11. Approval

Please test (section 9) and approve Phase 4 so it can be frozen. Two questions are open for you:
- **Q-43:** may the stack switch to live Anthropic calls after your testing? A single live check of the extraction schema is then needed.
- **Q-44:** should self-approval ever be allowed?

Phase 5 (Content Library & AI drafting) will not start until you approve.
