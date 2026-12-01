# Emplay RFP Platform: Functional Analysis (Phase 0)

| Item | Value |
|---|---|
| Project | Yokogawa AI RFP Management Platform |
| Reference product | Emplay RFP Platform (vendor reference) |
| Document status | Phase 0 discovery draft. All "implement" decisions are **proposals pending Phase 0 approval** |
| Date | 1 Dec 2026 |
| Companion document | `USER_ROLES_PERMISSIONS.md` |

Terminology follows the Phase 0 decisions brief: "business domain" (seed values **RSBM** and **DES**), "SHARED" (content explicitly authorised for all domains by an Admin), "app role" (Admin / Manager / Team Member / Approver), "section role" (Owner / Reviewer / Contributor).

---

## 1. Method and evidence levels

### 1.1 Evidence levels

Every statement about Emplay in this document carries one of these labels.

| Label | Meaning | Source |
|---|---|---|
| **[L] Verified live** | Observed on the running product on 1 Dec 2026 (build 2026-11-30T16:58, tenant "default", app key "rfp", Admin account), including JSON returned by read-only GET calls | Live read-only exploration |
| **[S] Snapshot** | Seen in saved HTML snapshots of 21 Oct 2026 (older build, about 6 weeks before the live build). Real UI, but may have changed since | 30 saved screen snapshots |
| **[B] Bundle-only – unverified UI** | Code, route, enum or UI string present in the compiled JS bundle, but no screen showing it was observed | Mined SPA bundle |
| **[I] Inferred** | Deduced from the above; not directly shown | Analyst reasoning |
| **[U] Unverified** | Ambiguous or contradictory evidence; see section 7 | - |

Where live and snapshot evidence differ, the live observation wins and the difference is noted.

### 1.2 What was and was not exercised

| Exercised live (read-only) | NOT exercised (behaviour from [S]/[B] only) |
|---|---|
| Navigation, every visible nav page, every RFP tab on an existing RFP | **No create, edit or delete** of any record |
| Read-only GET API calls (features, RFP detail, home counts, library items, taxonomy, permissions, users, tenant settings, eval criteria, assignments) | Upload and requirement extraction, re-extract |
| "New RFP" dialog opened and cancelled | AI drafting (single, bulk "Draft all pending"), refine, regenerate |
| One export-template manifest opened and closed without saving | Submit for review, approve (single and bulk), assignment changes |
| | Compliance assessment run (gated on the sample RFP) |
| | Export generation, DOCX/PDF/XLSX download, Publish to Library (gated on the sample RFP) |
| | Chat answers (no question was sent) |
| | Library ingest, retag, flush; user add/remove; settings save |
| | Outcome recording; feature-flagged modules |

**Consequence:** every workflow step after "extraction finished" is described from snapshots and the bundle. Acceptance criteria in section 4 are written for **our** platform and do not assume Emplay's unobserved behaviour is correct.

### 1.3 Scopewright reference classes

**Decision (1 Dec 2026): Scopewright is a reference only.** No code is copied, forked or ported. All platform code is written fresh in this repository.

The "Scopewright reference" rows point to Scopewright modules whose *design ideas* are worth studying. The classes from the code assessment show how useful each one is as a reference:
- **(2)** a sound pattern to follow in our own implementation;
- **(3)** a weak pattern, so we design our own;
- **(4)** not relevant.

---

## 2. Global shell and navigation

### 2.1 Sidebar navigation (exact labels)

| # | Label | Route | Evidence | Notes |
|---|---|---|---|---|
| 1 | Home | `/home` | [L] | |
| 2 | RFPs | `/rfps` | [L] | |
| - | Deals | `/rfp/deals` | [B] | Only when flag `dealReview` on. Off live |
| 3 | Content Library | `/rfp/content-library` | [L] | |
| - | Opportunity Finder | `/rfp/opportunities` | [S] | Visible in Oct snapshots; hidden live (flag `tenderDiscovery` off) |
| 4 | Assignments | `/rfp/assignments` | [L] | |
| 5 | Dashboard (group) | - | [L] | Visible only with analytics permission [B] |
| 5a | Usage and Impact | `/rfp/dashboard` | [L] | Demo data, see G-01 |
| 5b | Win-Loss Analysis | `/rfp/win-loss` | [L] | Demo data, see G-01 |
| 5c | API usage | `/rfp/api-usage` | [B] | Only when flag `usagePage` on. Off live |
| 6 | RFP Settings (group) | - | [L] | Visible only with `manage_users` [B] |
| 6a | Export Templates | `/rfp/export-templates` | [L] | |
| 6b | RFP Eval Instructions | `/rfp/rfp-eval-instructions` | [L] | Page H1 is "Evaluation Configuration" [S] |
| 6c | Manage Users | `/rfp/manage-users` | [L] | |
| 6d | Tenant Settings | `/rfp/tenant-settings` | [L] | |
| - | Tender Sources | `/rfp/tender-sources` | [S] | Hidden live (flag off) |
| 6e | Tag Vocabulary | `/rfp/tag-vocabulary` | [L] | |
| Footer | Send feedback, Collapse, build-version button ("click to force-reload") | `/feedback` | [L] | |
| Top bar | Brand name, page title, greeting, avatar ("Account settings") | - | [S] | |

### 2.2 Feature flags

Source: `GET /api/apps/rfp/features` [L]; toggles in Tenant Settings [S]/[B].

| Flag | Live value | Controls | Our scope proposal |
|---|---|---|---|
| `tenderDiscovery` | false | Opportunity Finder + Tender Sources | Later phase (workshop decks request an "RFP Finder") |
| `dealReview` | false | Deals page + per-RFP "Deal review" tab (bid/no-bid) | Later phase (bid/no-bid requested in workshops) |
| `usagePage` | false | API usage page (token/cost analytics); set by the operator console | **MVP** as a real cost dashboard (see M14) |
| `contradictionCheck` | false | "Find anomalies" on Summary | Candidate for MVP+1 (DES/RSBM amendments and TQ rounds) |

Proposal: keep a server-side feature-flag table, flags default OFF, enabling a flag is an audited Admin action (matches the decks' "new features off until approved").

### 2.3 Front-end routes [L from live bundle]

- App: `/home`, `/rfps`, `/rfp/:id` (tab via `?tab=summary|requirements|assets|compliance|export|chat|settings`), `/rfp/:id/section/:sectionId`, `/rfp/content-library`, `/rfp/assignments`, `/rfp/opportunities(/:id)`, `/rfp/dashboard`, `/rfp/win-loss`, `/rfp/api-usage`, `/rfp/export-templates`, `/rfp/rfp-eval-instructions`, `/rfp/manage-users`, `/rfp/tenant-settings`, `/rfp/tender-sources`, `/rfp/tag-vocabulary`, `/rfp/deals`, `/feedback`.
- Auth: `/`, `/signup`, `/verify`, `/check-email`, `/forgot`, `/reset`.
- Operator console (multi-tenant control plane): `/console`, `/console/login`, `/console/tenants(/:id)`. **Out of scope** (single-organisation deployment).

Route guards [B]: `view_rfps` (Home), `view_analytics` (Usage), `view_win_loss`, `view_opportunities`, `manage_users` (all RFP Settings pages and API usage). Guards are client-side in the bundle; server enforcement was not tested (see U-03).

### 2.4 API surface summary [L: paths from live bundle; behaviour of write endpoints unverified]

Prefix `/api/apps/{app}` unless noted.

| Area | Endpoints (abridged) |
|---|---|
| Auth | `/api/auth/me`, `login`, `signup`, `logout`, `forgot`, `reset`, `verify` |
| RFP | `/rfps` (cursor pagination `nextCursor`/`hasMore`), `/rfps/{id}` GET/PATCH/DELETE, `/extract`, `/extract-completeness`, `/transition`, `/outcome`, `/derive-key-dates`, `/derive-highlights`, `/rollup`, `/settings` (response guidelines) |
| Sections | `/sections` (+ `/restore`, `/snapshot`, `/snapshot/{}/dismiss`, `:bulk-assign`, `:bulk-approve`), `/bulk-draft` (+ `/latest`, `/jobs/{}`), `/sections/{s}` GET/PATCH/DELETE, `/metadata`, `/node-role`, `/draft`, `/refine`, `/approve`, `/audit`, `/assignees(/{email})`, `/target-date`, `/library-matches?k=3`, `/compliance` |
| Responses | `/sections/{s}/responses`, `/responses/{r}/promote`, `/comments(/{c}/resolve)`, `/attachments(/{a})` |
| Compliance | `/compliance`, `/assess-compliance` (+ `/jobs/{}`) |
| Assets | `/attachments` (+ `/{a}`, `/{a}/note/suggest`, `/{a}/library`) |
| Export | `/export/xlsx`, `/exports/{u}/publish-to-library`, `/published-library-row` |
| Other RFP | `/chat`, `/contradictions/export?format=`, `/deal-review` |
| Home | `/home/counts` → `{new, inProgress, approved, dueThisWeek}` |
| Library | `/library/items(/{id}, /{id}/retag)`, `/library/taxonomy`, `/library/retag`, `/library/ingest(/{job})`, `/library/flush`, `/library/file?path=|ref=` |
| Settings | `/users` (paged), `/users/{id}`, `/permissions(/{id})`, `/rfp-eval-criteria(/{id}, /distribute)`, `/export-templates`, `/tenant-settings`, `/tender-sources`, `/tenders`, `/deal-*`, `/assignments`, `/feedback` |
| Admin usage | `/api/admin/usage/summary|dimensions|by-skill|by-user|by-rfp|by-day?from=` |

Observations: no dedicated "submit for review" endpoint appears in the list (U-05). Identifiers in assignee paths are **user emails** (`/assignees/{email}`); our design uses opaque user IDs.

### 2.5 Named AI "skills" [S]/[B]

`extract-rfp-requirements`, `rfp-generator` (draft), `rfp-refine-response`, `derive-key-dates`, `derive-requirement-highlights`, assess-compliance, `extract-completeness`, `bulk-draft`, chat; a "chat-agent" service performs storage and linearisation [S].

---

## 3. End-to-end workflow as Emplay implements it

### 3.1 Flow

```mermaid
flowchart TD
    A["New RFP dialog<br/>Title, Customer, Vertical, Brief, Files [L]"] --> B["Upload & extract<br/>status: new → extracting [B]"]
    B --> C["Extraction: section tree + requirements<br/>status: extracted [L]"]
    C --> C2["Completeness check<br/>'N shall/must sentences may be missing' [L]"]
    C --> D["Summary skills: exec summary, solicitation,<br/>key dates, requirement highlights [L]"]
    C --> E["Requirements tree grid [L]<br/>informational leaves auto-acknowledged"]
    E --> F["Assign sections (Owner/Reviewer/Contributor)<br/>creator is default owner [L]"]
    F --> G["Draft: single or 'Draft all pending' [L button]<br/>execution not observed"]
    G --> H["Refine / Edit / Regenerate → new version [S]"]
    H --> I["Submit for review [B]<br/>mechanism unverified"]
    I --> J["Approve section (single or bulk) [S]/[B]"]
    J -->|response edited after approval| K["'Needs re-approval' [B]"]
    K --> J
    G --> L{"Every requirement drafted?"}
    L -- no --> L1["Compliance + Export tabs gated [L]"]
    L -- yes --> M["Compliance assessment (advisory) [S]"]
    M --> N["Export: template → DOCX/PDF, XLSX fill [S]/[B]"]
    N --> O["Publish to Library [S]"]
    N --> P["Mark submitted to buyer [B]"]
    P --> Q["Record outcome: Won / Lost / No decision [B]"]
```

Key rule differences:
- **Export gate is "every requirement drafted"** [L], while the Home tile "Ready to Export" means "every requirement leaf approved" [S]. Approval is therefore **not** enforced before export in Emplay (G-07).
- Compliance is advisory, never blocks export; export shows a warning banner linking to Compliance [S].

### 3.2 RFP status state machine

Enum [B]: `new`, `extracting`, `extracted`, `drafting`, `in_progress`, `in_review`, `approved`, `submitted`; rollup also accepts `uploaded`, `won`, `lost`. Values seen: live `IN PROGRESS`, `EXTRACTED` [L]. Transitions via `POST /rfps/{id}/transition {to}` [B]; the allowed-transition table is not visible (U-06). Outcome is a separate field [L] (`outcome`), values Won / Lost / No decision [B].

```mermaid
stateDiagram-v2
    [*] --> new
    new --> extracting: upload & extract
    extracting --> extracted
    extracted --> drafting: drafting starts (inferred)
    drafting --> in_progress
    extracted --> in_progress
    in_progress --> in_review: (inferred)
    in_review --> approved
    approved --> submitted: "Mark as submitted to the buyer" [B]
    submitted --> [*]
    note right of submitted: outcome (won/lost/no decision) recorded separately
```

Home tile rollup [B]: new/uploaded → New; extracting/extracted/in_progress/drafting/in_review → In Progress; approved → Ready to Export only if every requirement approved, else In Progress; submitted/won/lost → Submitted (fourth group, not shown on the live Home).

### 3.3 Section status state machines

Enum [B]: `pending`, `drafting`, `drafted`, `submitted`, `approved`, `acknowledged`, `confirmed`, `extracted`, plus job states Queued (#n), Generating, Failed. Live JSON shows `pending | acknowledged | drafted | …` [L]. Bundle groupings: drafted = {drafted, submitted, approved}; instruction done = {confirmed, submitted, approved}.

```mermaid
stateDiagram-v2
    state "Requirement leaf" as R {
        [*] --> pending
        pending --> queued: Draft / Draft all pending
        queued --> generating
        generating --> drafted
        generating --> failed
        failed --> queued: retry
        pending --> drafted: manual "Save as new version"
        drafted --> drafted: refine / edit / regenerate (new version)
        drafted --> submitted: Submit for review [B]
        submitted --> approved: Approve section
        drafted --> approved: Approve section (direct, [S] button on drafted)
        approved --> approved_stale: response edited
        approved_stale --> approved: re-approve
    }
    state "Informational leaf" as INF {
        [*] --> acknowledged: automatic, excluded from denominator
    }
    state "Instruction leaf" as INS {
        [*] --> ipending
        ipending --> confirmed
    }
```

`approved_stale` represents the [B] "Needs re-approval" flag; whether it is a status or a flag is unverified (U-07). Group nodes have no status ("—").

### 3.4 Response lifecycle

Response JSON [L]: `version`, `isCurrent`, `parentResponseId`, `reviewState (draft|…)`, `conflictWith[]`, `seededFromLibraryEntry`. Only `draft` was observed for `reviewState`; other values unverified (U-08). Versions can be promoted to current [B] (`/responses/{r}/promote`).

```mermaid
stateDiagram-v2
    [*] --> v1_current: AI draft / manual answer / seeded from library
    v1_current --> v2_current: refine, regenerate or edit (v1 kept in history)
    v2_current --> v1_current: promote older version [B]
    note right of v2_current: reviewState observed: draft only [L]
```

### 3.5 Compliance state machine

Run level [L gating text; rest S/B]:

```mermaid
stateDiagram-v2
    [*] --> gated: some requirement undrafted [L]
    gated --> available: every requirement drafted
    available --> running: Assess (Admin/Manager only [B])
    running --> assessed
    assessed --> stale_rows: response edited after assessment [B]
    stale_rows --> running: Re-assess row / Re-assess all
```

Row verdict enum [S]/[B]: `fully_compliant`, `partially_compliant`, `non_compliant`, `missing`, `requires_manual_check`, `not_applicable`; risk `high|medium|low`; row can be **Skipped** (excluded from future runs). Score = (Fully + 0.5 x Partial) / assessable [S]. There is **no human-verified state** in Emplay; verdicts are AI-only and advisory (G-09).

---

## 4. Module-by-module specification

Legend for "Implement": **Parity** = reproduce as observed; **Improve** = reproduce with changes; **Add** = new, not in Emplay; **Omit** = out of scope / later phase.

### M01 Home

| Aspect | Detail |
|---|---|
| What Emplay does | Greeting; "N RFPs in the system · admin dashboard"; four tiles **New / In Progress / Ready to Export / Due this week** from `/home/counts` [L]; tooltips define them [S]; quick actions New RFP, Manage users, Export templates, Eval criteria [L]; "Recent activity" list (title, customer, updated, status badge), 15 most recent [L]/[B]. Non-admins see a "My RFPs" variant [B]. A fourth rollup group "Submitted" exists in code but is not shown [B]. |
| Yokogawa requires | Per-user view across RSBM/DES; counts must respect domain membership; bid leads need deadlines and overdue items first. |
| Implement | **Improve**: same tiles plus Submitted; all counts filtered by the user's domains; domain chip on each recent item; "My work" panel (assigned sections, items awaiting my review); quick actions shown by permission. |
| Scopewright reference | (2) analytics/assignments queries as reference; (4) prototype home page visuals. |
| Build from scratch | Home counts endpoint with domain filter; role-aware layout. |
| Dependencies | M02, M05, domain membership, permissions. |
| Acceptance criteria | - Tile counts equal a direct SQL count of RFPs in the user's domains by status rollup.<br>- A DES-only user never sees RSBM RFPs in counts or recent activity (automated test).<br>- "Due this week" uses today..today+7 in the user's timezone.<br>- Quick actions hidden when the user lacks the permission and the API rejects direct calls (403). |

### M02 RFPs list and New RFP

| Aspect | Detail |
|---|---|
| What Emplay does | Columns **Title, Customer, Status, Due (inline "Set"), Uploaded by, Created, delete icon** [L]; cursor pagination [L]. New RFP modal: **Title, Customer, Vertical, Brief (optional), Files** (PDF, Word, Excel, text, Markdown, .eml/.msg, meeting transcript; "main RFP + supporting files"), **Upload & extract** [L]. Newer dialog marks one "Main document" and lets other files be ticked "Extract requirements" [B]. **No business domain, deadline, owner or template at creation** [L]. |
| Yokogawa requires | Domain (RSBM/DES) mandatory at creation; RFQ arrives as email + zip, .msg, .xls/.doc legacy, very large PDFs (up to ~1,500 pp), scanned drawings; brief-only bids (email/notes); revisions R0..Rn; customer ref, Yokogawa ref (TLS-/AMB- prefixes), end user, EPC/contractor. |
| Implement | **Improve**: add Domain (required, limited to the user's domains), Submission deadline, RFP Owner (default creator), Customer RFQ no., End user, EPC/contractor, proposal type (budgetary/firm), default export template (domain-filtered). Files: main + supporting, with zip/.msg unpacking. Add search, filters (domain, status, owner, due), soft delete with audit. |
| Scopewright reference | (2) `uploads.py` (magic-byte sniffing, size limits, archive-bomb checks, ClamAV fail-closed), `unpack.py` (zip/email unpack, dedup); (2) `reading.py` replaced by layout-aware parser; (3) `.msg` path (GPL dependency). |
| Build from scratch | Domain-aware RFP form; object storage (S3-compatible) instead of local disk; ingestion pipeline with Docling/OCR fallback. |
| Dependencies | Object storage, ClamAV, parser service, Celery, M07, domains. |
| Acceptance criteria | - Creating an RFP without a domain returns 422.<br>- A user can only pick domains they belong to; API rejects others (403).<br>- Uploading .pdf, .docx, .xlsx, .xls, .doc, .msg, .eml, .zip, .txt, .md succeeds; executables and macro files are rejected; infected test file (EICAR) is quarantined.<br>- Zip and .msg attachments appear as separate files with parent link; duplicates (same SHA-256) are flagged.<br>- Delete is soft, requires permission, and writes an audit event. |

### M03 RFP header

| Aspect | Detail |
|---|---|
| What Emplay does | Back link, title, status badge, **Customer, Vertical, Due** ("Set submission deadline"), **Requirements x / y, Sections n**, DRAFTED progress bar % [L]; snapshot also shows "Instructions: x / y" [S]. Tabs **Summary, Requirements, Assets, Compliance, Export, Chat, Settings** [L]. |
| Yokogawa requires | Domain visible at all times; approved count, not just drafted; revision (R0/R1…); owner. |
| Implement | **Improve**: add Domain badge, Owner, Revision, separate progress bars Drafted / Approved / Compliance verified; outcome badge once recorded. |
| Scopewright reference | (2) patterns only. |
| Build from scratch | Header component, rollup endpoint. |
| Dependencies | M05, M08. |
| Acceptance criteria | - Drafted % = drafted requirement leaves / requirement leaves (informational excluded), matches grid.<br>- Approved % and Verified % computed in backend code, not by the model.<br>- Due date edit requires `rfp.edit` and is audited. |

### M04 Summary

| Aspect | Detail |
|---|---|
| What Emplay does | **Executive Summary** (AI prose); **Solicitation** (RFP number, Issuer, Contact, Type, Vertical, Estimated value; "Not stated" when missing); **Compliance Requirements** bullets; **Key Dates & Milestones** (label + date text, "updated …", Refresh); **Requirement Highlights** (L1 sections only: Section, Sub sections count, Key requirements, Type MANDATORY / GOOD TO HAVE; Refresh; "Check answer coverage") [L]. Snapshot also shows **Schedule** and **Evaluation Methodology** with weights [S]. "Open Questions from Extraction", "Answer coverage/Clarifications needed", "Anomalies & clarifications" cards [B]. Data fields: `metadata{rfp_type, compliance[], rfp_number, issuer_name, issuer_contact, estimated_value, evaluation_method, evaluation_weights, period_of_performance, submission_deadline_iso/text}`, `openQuestions`, `requirementHighlights[]`, `keyDates[]` [L]. |
| Yokogawa requires | Bid summary with mandatory pass/fail criteria (e.g. "any deviation = rejection"), evaluation weights, deadlines, eligibility (OEM status, local presence, CVs); clarification (TQ/TCR) candidates; page citations for every point; amendment awareness. |
| Implement | **Improve**: parity cards plus page/file citation per point; "Mandatory pass/fail criteria" card; "Clarification candidates" (draft TQ list, human-approved, exportable); key dates parsed in code to ISO; explicit "regenerate" with version history. Anomaly check = later phase. |
| Scopewright reference | (2) `intake.py` summary workflow (chunking, page citations, code-side date parsing). |
| Build from scratch | Summary card UI; TQ candidate list; evals on Yokogawa packs. |
| Dependencies | Parser, AI gateway, M05. |
| Acceptance criteria | - Every summary bullet links to at least one source file + page; a bullet without a citation is visibly flagged.<br>- Submission deadline extracted from the 5 test-pack tenders matches the human answer in at least 4 of 5.<br>- "Not stated" shown when a field is absent (never invented).<br>- Refresh creates a new summary version; previous version retrievable. |

### M05 Requirements grid

| Aspect | Detail |
|---|---|
| What Emplay does | Completeness banner ("24 sentences with shall/must may be missing … Show them") [L]; tree grid "RFP SECTIONS – N sections · M requirements" [L]; columns **checkbox, Section (expand, path badge), Type, Status, Confidence, Assignee (avatar + assign), Target date (Set), Updated** [L]; buttons **Draft all pending (N), + Add Section, Re-extract** [L]; column filters Section/Type/Status/Assignee [L]. Presets All / My open / Submitted / Approved, "Pause drafting", Bulk assign (needs owner on every selected section), Bulk approve [B]. Types requirement / informational / instruction / evaluation_criteria, user-overridable [S]/[B]. Live sample: 418 sections (92 group, 326 leaf), 271 requirements, 63 informational auto-acknowledged, depth up to 5 [L]. Re-extract removes extracted sections; manual sections can be restored [B]. |
| Yokogawa requires | Clause-level traceability to the spec numbering (body numbering may differ from index); multiple spec documents per RFQ (one compliance table per spec); technical vs commercial tracks; internal-only flag; amendments updating the baseline; categories per domain (DES 18-category taxonomy; RSBM DCS/SIS clauses). |
| Implement | **Improve**: parity grid plus columns Domain category, Required level, Compliance status, Verification, Source (file + page + clause). Add `changes_requested` status, "track" (technical/commercial), internal-only flag, per-spec grouping, amendment diff on re-extract (preserve answers by matching). |
| Scopewright reference | (2) `tender_sections.py` (heading grouping), `intake.py` extraction chunking and dedup, `assignments.py`. |
| Build from scratch | Virtualised tree grid (TanStack Table, absent in Scopewright); bulk operations with per-row permission checks; re-extract diff. |
| Dependencies | Parser, AI gateway, M06, permissions. |
| Acceptance criteria | - Grid renders 2,000 rows with expand/collapse under 1 s on a standard laptop.<br>- Informational leaves are excluded from the drafted denominator.<br>- Bulk assign/approve rejects (per row, with reasons) sections where the actor lacks permission; no partial silent success.<br>- Re-extract on an amended file keeps existing answers for unchanged clauses and lists added/removed/changed clauses.<br>- Type override is audited with old/new value. |

### M06 Section detail

| Aspect | Detail |
|---|---|
| What Emplay does | Breadcrumb, status and type badges, **Activity** (audit timeline) [L]; left **OUTLINE** tree with per-node status [L]; title + **Edit details**; Priority, Format (Prose / Review summary …), N versions [L]; **REQUIREMENT (from RFP)** verbatim [L]; **RESPONSE** card (author/time, version selector "v.01 LATEST"), buttons **Regenerate, Edit, Copy, Comments, Attach, References (n), Approve section** [L]; "Relevant Library Answers" [L]; "Ask AI to refine, expand, or rephrase" (Ctrl+Enter; creates a new version) [L]; **ASSIGNEES** with role badge, Add user with role Contributor/Reviewer/Owner, "Assign me: Owner · Reviewer · Contributor" [L]. Adding an Owner replaces the existing owner [B]. Warnings "No sources — verify before approving", "Needs re-approval" [B]. Response formats Prose, Grid, Yes/No, Numeric, Upload, Review summary [B]. |
| Yokogawa requires | Draft only from approved content with source shown; per-requirement compliance code (E/C/CC/V/A/N/NA or customer vocabulary) plus remark/clarification; evidence links (datasheets, certificates, GS); reviewer send-back with comment; no cross-customer leakage in suggestions. |
| Implement | **Improve**: parity plus Submit for review, Request changes (with mandatory comment), compliance code + remark fields, evidence links, citation verification (citations must reference retrieved passages), domain-filtered library answers, optimistic concurrency on edit, internal-note field excluded from export. |
| Scopewright reference | (2) `section_answers.py` (versioned answers, optimistic concurrency, draft/refine/restore), `answer_review.py`, compliance gating "model proposes, code decides"; (2) Tiptap editor usage. |
| Build from scratch | Review actions and state machine; evidence linking UI. |
| Dependencies | M05, M12, AI gateway, retrieval with domain filter, permissions. |
| Acceptance criteria | - Refine/regenerate/edit always create a new version; previous versions remain readable and promotable.<br>- A citation pointing at a passage not supplied to the model is dropped and logged.<br>- Library answers never include items outside the RFP's domain + SHARED (leakage test).<br>- Editing an approved response sets "needs re-approval" and removes it from the approved count.<br>- Request changes without a comment is rejected (422).<br>- Concurrent edit with stale version returns 409. |

### M07 Assets

| Aspect | Detail |
|---|---|
| What Emplay does | The RFP's **own tender files**, not an evidence library [L]: **MAIN DOCUMENT** (locked; requirement list built from it); **TENDER FILES** "Used when drafting and in Chat · tick them at Re-extract to add their requirements", each with AI explainer note (AI draft → Confirm · Edit), role **Tender file / Knowledge-base / Reference only**, **Mark superseded**, **Remove**, "Add a note" [L]. Snapshot build had Primary/Supporting with kind Supporting/Appendix and "drafting integration on the roadmap" [S]. Attachment JSON: kind, filename, fileKind, sizeBytes, pageCount, extractQuality, supersededAt/By, explainer, explainerSource, libraryDocument [L]. |
| Yokogawa requires | Clarification/TQ rounds and amendments supersede earlier text; drawings (P&ID, architecture) flagged reference-only; customer compliance/deviation templates as inputs for export; evidence assets (datasheets, certificates) per requirement (user brief). |
| Implement | **Parity** for tender files (roles, superseded, explainer) **+ Add** file type "Customer response template" (to fill on export) and "Clarification/TQ round"; **Add** evidence links (see G-10, OQ FA-04). Main document replaceable via controlled re-extract rather than delete-and-reupload. |
| Scopewright reference | (2) `unpack.py`, `page_vision.py` (scanned pages via vision), document_pages model. |
| Build from scratch | Superseded chain UI; extract-quality scoring; evidence link model. |
| Dependencies | M02 ingestion, M05 re-extract, M09. |
| Acceptance criteria | - Superseded files are excluded from drafting/chat retrieval but remain downloadable.<br>- Low-text/scanned PDFs are detected and labelled with extract quality.<br>- AI explainer is marked "AI draft" until a user confirms; confirmation is audited.<br>- Files from RFP A are never retrievable from RFP B (test). |

### M08 Compliance

| Aspect | Detail |
|---|---|
| What Emplay does | Gated: "available once every requirement has a draft" [L]. Classifies Fully / Partially / Non-compliant / Missing, flags structural constraints (page limits) for manual verification, suggests fixes [L text]. KPI cards Compliance score, Fully, Partial, Non/Missing, High-risk, Skipped/manual; matrix columns **§, Requirement, Response excerpt, Status, Reason / Suggested fix, Risk, Actions** (View, Edit, Skip, Regenerate) [S]; Re-assess all / per row; stale flag; "Assessment is advisory" [S]/[B]. Running it: Admin/Manager only [B]. |
| Yokogawa requires | Customer-facing compliance/deviation statement per spec: house codes **E/C/CC/V/A/N/NA**, customer vocabularies (In Compliance / Noted / Alternative / Excluded / Deviation; A/X/S/NA; CE), remark/clarification column, deviation list with cost/schedule impact, technical vs commercial tracks; no-deviation tenders (e.g. DES TMS-01) push issues to pre-bid TQs. User's list: Compliant, Partially, Non-compliant, N/A, Pending Verification. |
| Implement | **Improve + Add**: two layers per requirement: (a) AI assessment (Emplay vocabulary, advisory) and (b) **customer-facing compliance statement** using a per-domain configurable vocabulary mapped to an internal canonical status, with human **verification state** (pending_verification → verified). Allow running per section before all drafted (gate only the full run score). Deterministic statistics. Deviation list and TQ list generated from rows. |
| Scopewright reference | (2) `compliance.py` (three-lane retrieval, 5 statuses), `compliance_gating.py` (evidence per category, banned phrases), `compliance_export.py` (formula-injection guard); quality not proven, needs new prompts/evals. |
| Build from scratch | Vocabulary configuration + mapping; verification workflow; compliance matrix UI. |
| Dependencies | M06, M09, M17 (vocabulary config per domain), AI gateway. |
| Acceptance criteria | - Score and counts are computed in code and match a fixture calculation exactly.<br>- A verdict changes to "verified" only by a user with `compliance.verify`; audited with before/after.<br>- Editing a response after verification marks the row stale and resets to pending_verification.<br>- Mapping table converts every house code to the canonical status; an unmapped customer code blocks export validation with a clear message.<br>- On the DES TMS-01 test tender, the assessor proposes "C"/"N" + TQ instead of "V" where the evaluation criteria forbid deviations (eval case). |

### M09 Export

| Aspect | Detail |
|---|---|
| What Emplay does | Gated: "Not ready to export yet. N requirements still need a drafted response" + "Draft remaining N requirements" / "Go to Requirements" [L]. Compliance warning banner [S]. History of export versions; preview; **DOCX, PDF, Publish to Library, Delete**; stats Placeholders filled, Housekeeping stripped, Template hash [S]. Appended chapter "Response to Customer Requirements" with one H2 per requirement [S]. New export: pick template → Reading template → Composing chapter → Rendering DOCX → Rendering PDF ("usually 5–20 min") [B]. XLSX: original xlsx filled with responses + AI Assessment sheet [B]. |
| Yokogawa requires | **Template fidelity first**: fill Yokogawa masters in place (TLS-/AMB- DES skeletons; RSBM A1.1 Basis & Assumptions, A1.2 Table of Compliance/Deviation List, A2–A4, B1–B3); per-chapter documents with cover pages, ToC, revision tables; fill **customer** compliance/deviation xlsx/docx in place (keep hidden sheets out, keep sign-off blocks); strip internal-only content; priced vs unpriced variants. |
| Implement | **Improve**: template-driven fill (content controls / placeholders / heading anchors) rather than an appended generic chapter; customer xlsx fill; per-chapter package (zip of DOCX + PDF); **pre-export validation** (unanswered, pending review, unapproved, non-compliant mandatory, missing evidence, missing required template sections) with authorised, audited override. |
| Scopewright reference | (2) `doc_template.py` (content controls `sw.*`, master styles by role), `package_export.py` (zip with hashes), `compliance_export.py`; LibreOffice for TOC/PDF (fidelity risk, untested in CI). |
| Build from scratch | Validation engine; override workflow; customer xlsx mapper; export audit. |
| Dependencies | M16, M08, M06, object storage, LibreOffice container. |
| Acceptance criteria | - Export generated from a Yokogawa master opens in Word without repair prompts; styles, numbering, headers/footers unchanged (visual diff on 3 masters).<br>- Internal-only notes and owner columns never appear in the output (automated scan).<br>- Validation blocks export when any mandatory requirement is unapproved; override requires `export.override`, a reason, and creates an audit event listing the bypassed checks.<br>- Each export version stores template hash, actor, timestamp and input snapshot. |

### M10 Chat

| Aspect | Detail |
|---|---|
| What Emplay does | New chat, RECENT list; "searches the parsed sections, uploaded source files, and the knowledge corpus"; suggested prompts [L]. Answers not executed [L]; threads per RFP [S]/[I]. |
| Yokogawa requires | Q&A with exact page reference; domain-restricted corpus; no leakage across customers; multilingual sources. |
| Implement | **Improve**: hybrid retrieval with domain + RFP filter in SQL, mandatory citations with file/page, private threads per user, "save answer as clarification/TQ" action. |
| Scopewright reference | (2) `tender_chat.py` (switch from word-overlap to hybrid retriever); (2) `library_search.py` hybrid search + RRF + SQL ACL. |
| Build from scratch | Streaming UI; citation verification. |
| Dependencies | Retrieval, AI gateway, M07, M12. |
| Acceptance criteria | - Every answer lists sources; answers without retrievable support say so.<br>- A question in an RSBM RFP never returns DES-only library passages (leakage test).<br>- Threads are visible only to their creator and Admin (configurable). |

### M11 RFP Settings tab (Response Guidelines)

| Aspect | Detail |
|---|---|
| What Emplay does | Response Guidelines free text (0/2000) "injected verbatim into every AI draft and refine call"; quick-add snippets; not retroactive [L]; "Previously saved" [B]. |
| Yokogawa requires | Answer rules (preferred sources, reuse vs generate, treatment of missing info, product release to assume); responding entity (YEA vs affiliate); language. |
| Implement | **Improve**: per-domain default guidelines (Admin) + per-RFP override; guidelines versioned; injected through the gateway as a delimited system section (not concatenated into user text). |
| Scopewright reference | (2) gateway prompt assembly patterns. |
| Build from scratch | Guidelines versioning and domain defaults. |
| Dependencies | AI gateway, domains. |
| Acceptance criteria | - 2,000-character limit enforced server-side.<br>- Draft records which guideline version was used.<br>- Domain default applies to new RFPs of that domain only. |

### M12 Content Library

| Aspect | Detail |
|---|---|
| What Emplay does | Search; filters **Content Type, Format, Source, Industry, Product L1, Product L2, Outcome**; columns **Name, Content type, Source (Corpus / Manual uploads), Industry, Product L1, Product L2, Outcome, Date added, row menu** [L]. 24 items live [L]. Add to Library (single file), Load corpus from folder (auto-tag on import, duplicates skipped), Flush corpus (type "FLUSH") [S]/[B]; Mark as Outdated, Remove, retag [B]; connectors SharePoint/Confluence/Web/OneDrive/Seismic "not yet available" [S]. Item fields: id, sourceId, source, subFolder, name, relativePath, kind, format, contentType, industry, productL1, productL2, usageOutcome, tags, notes, rating, sizeBytes, sha256, templateStatus [L]. **No business-domain field and no access partition** [L]. |
| Yokogawa requires | Strict RSBM / DES separation with SHARED corporate content (ISO certs, company profile); GS, manuals, brochures, references, CVs, certificates, boilerplate chapters, past proposals; freshness (discontinued products); approved-content-only drafting; PII/price handling; multilingual. |
| Implement | **Improve + Add**: domain_id on every item and chunk (or SHARED, Admin-authorised and audited); approval state (draft → approved → outdated) so drafting uses approved only; content owner; validity/expiry; confidentiality class; retrieval filter in SQL; per-domain HNSW partial index; ingestion with OCR fallback and dedup. Flush = Admin only, per domain, soft. |
| Scopewright reference | (2) `library_items`/`library_chunks` schema, `library_text.py` chunking (add overlap/table-aware), `library_search.py` (hybrid + RRF), `library_load.py` folder loader, BU visibility filter; (3) fixed-dimension vectors + HNSW. |
| Build from scratch | Domain/SHARED authorisation workflow; approval workflow; multilingual embeddings (e.g. bge-m3). |
| Dependencies | Domains, M20, AI gateway (embeddings), object storage. |
| Acceptance criteria | - Every library item has exactly one domain or SHARED; NULL rejected by DB constraint.<br>- Marking SHARED requires Admin and writes an audit event with reason.<br>- Cross-domain leakage suite: 0 results from the other domain across search, chat, drafting, library matches.<br>- Outdated or unapproved items are never used as drafting sources.<br>- Identical file (SHA-256) is not ingested twice in the same domain. |

### M13 Assignments

| Aspect | Detail |
|---|---|
| What Emplay does | Filters **Account, RFP, Assignee** [L] (+ Days left [S]); one row per (RFP, user): sections (chips, "+N more"), requirementCount, drafted/total leaves, deadline with overdue text [L]/[S]. Progress is RFP-wide, not per assignee [I]. |
| Yokogawa requires | Workload across domains for managers; SME load visibility; per-assignee progress. |
| Implement | **Improve**: per-assignee progress (their sections), role column (Owner/Reviewer/Contributor), review queue count, domain filter; reassign from this page (permission-checked). |
| Scopewright reference | (2) `assignments.py`. |
| Build from scratch | Aggregation queries with domain filter. |
| Dependencies | M05, M06, users. |
| Acceptance criteria | - Progress per row counts only that user's assigned leaves.<br>- Rows from domains the viewer is not a member of are not returned.<br>- Overdue = target date (or RFP due) < today and not approved. |

### M14 Usage and Impact

| Aspect | Detail |
|---|---|
| What Emplay does | **Hard-coded demo figures** (e.g. "Active users 22", "$8.4M revenue influenced"), networking-vendor content, unrelated to tenant data [L]/[S]. Real token/cost analytics exist behind `/api/admin/usage/*` and `/rfp/api-usage` but flag `usagePage` is off [L]/[B]. |
| Yokogawa requires | Token/cost dashboard per period and bid (P1 change request); KPIs: turnaround time, man-days, on-time rate, QC issues per proposal, reuse rate. |
| Implement | **Add (replace)**: real dashboards only: AI usage and cost by domain/RFP/user/skill/day; throughput (RFPs per status, cycle time extraction→approval→export); review metrics (send-backs, time in review); library reuse rate. No demo data in any environment. |
| Scopewright reference | (2)/(3) `analytics.py`, `usage_tracker.py`, `model_usage` table (placeholder prices must be replaced). |
| Build from scratch | Metric definitions, dashboards, cost table maintained by Admin. |
| Dependencies | AI gateway metering, audit events, M05/M06 timestamps. |
| Acceptance criteria | - Every figure traces to a documented query; no literal numbers in front-end code (lint rule/test).<br>- Cost per RFP equals the sum of gateway-metered calls for that RFP.<br>- Domain filter applied; Managers see only their domains. |

### M15 Win-Loss Analysis

| Aspect | Detail |
|---|---|
| What Emplay does | **Hard-coded demo content** (win rate by "SD-WAN", competitor "Acme Networks", etc.) [L]/[S]. Real outcome data exists only as `rfp.outcome` [L]. |
| Yokogawa requires | Outcome capture (won/lost/no decision), loss reasons, competitor, feed back into library; training material has no win/loss tags yet. |
| Implement | **Add (replace)**: outcome form (outcome, date, reason codes per domain, competitor, price position, notes), win rate by domain/customer/product/EPC, outcome propagated to library items published from that RFP. |
| Scopewright reference | (3) minimal win-loss in `analytics.py`. |
| Build from scratch | Outcome model, reason vocabularies, charts. |
| Dependencies | M02, M12, M20. |
| Acceptance criteria | - Recording an outcome requires `rfp.record_outcome` and is audited.<br>- Win rate = won / (won + lost), excludes no-decision, computed in SQL.<br>- Charts show "no data" rather than placeholders when empty. |

### M16 Export Templates and manifest

| Aspect | Detail |
|---|---|
| What Emplay does | Upload .docx ("Branded proposal document with section headings & instructions"); columns **Template, Format, Archetype, Sections, Default, Status, "Review manifest →"** [L]. Live: two Yokogawa templates (Blending, 7 sections; TMS, 10 sections), archetype "skeleton" [L]. Manifest: sections in render order (H1 headings) each with AI "guidance · inferred from title", **Optional / Exclude (mark boilerplate)**; **PLACEHOLDERS** mapped to data (`<<Customer>>`→rfp.customer, `<<Tender Title>>`→rfp.title, `<<Yokogawa Ref>>`→operator_review, `<<Date>>`→today_date, `<<Prepared By>>`→actor.name); **BOILERPLATE TO STRIP**; **Re-analyse (keeps edits), Discard, Save & Accept** [L]. Fill modes Synthesise / Keep as-is / Placeholders only; status Analysing → Ready / Needs review / Failed / Format not supported [B]. Admin only [S]. |
| Yokogawa requires | DES TLS-/AMB- skeletons; RSBM chapter structure and mail-merge style cover/ToC per chapter; 5–10 formats; customer compliance templates (xlsx/docx); custom heading styles (cannot rely on built-in Heading 1). |
| Implement | **Improve**: template has a domain (or SHARED); supports DOCX proposal masters, DOCX/XLSX compliance templates, and multi-document packages; manifest maps sections to requirement groups / library boilerplate; placeholder sources extended (customer RFQ no., Yokogawa ref, revision, end user, EPC); style-role map detects custom heading styles; template versioning with hash. |
| Scopewright reference | (2) `doc_template.py` content-control approach, `compliance_chapter.py` config-driven layout. |
| Build from scratch | Manifest editor; xlsx column mapping editor; template versioning. |
| Dependencies | M09, domains, object storage. |
| Acceptance criteria | - Uploading the two live-observed Yokogawa skeleton types yields section lists matching their H1/custom heading structure.<br>- Placeholders unresolved at export are listed in validation, never silently left as literals.<br>- Only Admins (or domain template managers, if approved) can upload/accept templates; audited.<br>- A template from domain X is not selectable for an RFP in domain Y unless SHARED. |

### M17 RFP Eval Instructions ("Evaluation Configuration")

| Aspect | Detail |
|---|---|
| What Emplay does | 5 criteria x 20% (allowed score 0–10, colour): HS Scoring {HS Compliance}; Business {Technical Capability, Team Experience, References, Methodology, Capacity}; Commercial {Price Competitiveness, Payment Terms}; Purpose {Mission Alignment, ESG Commitment}; Strategy {Innovation Roadmap, Partnership Value} [L]. "Distribute" auto-balances weights [L]. "Shared with the Proposal Evaluation app" [S]. **No visible link from criteria to any RFP screen** [S]/[U]. |
| Yokogawa requires | Bid/no-bid qualification and eligibility checklist (OEM status, certifications, local presence, value thresholds); per-domain criteria. |
| Implement | **Improve**: per-domain criteria sets used by a self-assessment ("bid quality / fit") scorecard on the RFP, AI-suggested scores with human confirmation; versioned. If no consumer is approved for MVP, ship config only (OQ FA-07). |
| Scopewright reference | (3). |
| Build from scratch | Criteria CRUD with weights summing to 100% (validated in backend); scorecard. |
| Dependencies | Domains, M04. |
| Acceptance criteria | - Save rejected unless weights total 100%.<br>- Criteria changes are versioned; scorecards keep the version used.<br>- Only Admin (or domain admin) can edit. |

### M18 Manage Users

| Aspect | Detail |
|---|---|
| What Emplay does | Users table (8 live) Name, Email, App Role, Status toggle, Last Login, Actions [L]/[S]; roles Admin / Manager / Team Member [L]/[S]; **8-permission matrix** with columns Admin / Manager / Team Member / Approver (keys admin/creator/contributor/approver), editable [L]. Self-sign-up lands as Manager [B]. Detail in `USER_ROLES_PERMISSIONS.md`. |
| Yokogawa requires | SSO (Entra ID or Okta), internal users only; domain membership; roles: admin, preparer, reviewer, approver, content repo owner, SME. |
| Implement | **Improve**: SSO-provisioned users (JIT or SCIM), no self-sign-up; domain memberships; expanded permission set; deactivation with reassignment flow; matrix guardrails. |
| Scopewright reference | (2) `access.py` permission engine, `roles.py`; (3) SAML layer (replace with OIDC). |
| Build from scratch | User admin UI, membership UI, OIDC integration. |
| Dependencies | Identity provider, audit. |
| Acceptance criteria | See `USER_ROLES_PERMISSIONS.md` section 7 and 8. |

### M19 Tenant Settings

| Aspect | Detail |
|---|---|
| What Emplay does | brandName, vendorName=Yokogawa ("responding company"), logo/favicon, accentColor #00BCEB, sidebarColor #003F5C, sender address/name, supportEmail, signupDomains, inviteOnly, notificationsEnabled, feature toggles (tenderDiscoveryEnabled, dealReviewEnabled, contradictionCheckEnabled), appBaseUrl, smtpHost [L]. |
| Yokogawa requires | Single organisation; responding entity may differ per bid (YEA vs affiliate); notifications; no public sign-up. |
| Implement | **Improve**: "Organisation Settings": branding, notifications, default responding entity per domain (overridable per RFP), feature flags (audited), retention policies. Omit sign-up domains (SSO only) and operator-managed fields. |
| Scopewright reference | (2) settings validators (refuse weak secrets, wildcard CORS). |
| Build from scratch | Settings UI and API. |
| Dependencies | M18, notifications service. |
| Acceptance criteria | - Only Admin can change settings; every change audited with before/after.<br>- Secrets (SMTP credentials) are never returned by the API.<br>- Disabling a feature hides UI and the API returns 404/403 for its endpoints. |

### M20 Tag Vocabulary

| Aspect | Detail |
|---|---|
| What Emplay does | Dimensions **Content Type** {RFP Response, Proposal, Template, FAQ, Product Sheet, Marketing, Call transcripts, Training, SOPs, Website, Sharepoint page}; **Industry** {Enterprise, Government/Public Sector, Healthcare, Financial Services, Retail, Manufacturing, Service Provider/Telco, Education} (no Oil & Gas); **Outcome** {Won, Lost, NA}; **Product L1/L2** hierarchy (empty) [L]. Auto-tagging picks only from these values; Re-tag library / Re-tag all [S]. |
| Yokogawa requires | Oil & gas / energy industries; product families (CENTUM VP, ProSafe-RS, TLSVP/TAS, VisaOM, PETRO, Blending); document types (GS, IM, TI, drawing, certificate, CV, reference, boilerplate chapter); geography; customer; solution area. |
| Implement | **Improve**: vocabulary values scoped per domain or SHARED; seed Yokogawa vocabularies; add dimensions Document type, Geography, Customer, Solution area, Confidentiality; compliance-code vocabularies also managed here (or in M08 config). |
| Scopewright reference | (2) `library_item_tags`, `solution_nodes` (L-levels framework tree). |
| Build from scratch | Seed data, per-domain vocabulary UI. |
| Dependencies | M12, domains. |
| Acceptance criteria | - Auto-tagger output outside the vocabulary is discarded (test).<br>- Removing a value in use requires a replacement or leaves items flagged "outdated tag".<br>- DES users see DES + SHARED values only. |

### M21 Flagged-off and out-of-scope modules

| Module | Emplay evidence | Summary | Proposal |
|---|---|---|---|
| Opportunity Finder | [S] (visible Oct), flag off live | Public tenders checked every 7 days; tabs All/New/Shortlisted/Accepted/Not interested/Closed; match %, Qualify (Pursue/Review/Pass), Accept → creates RFP | **Omit MVP**; later phase "RFP Finder" (workshop scope), with O&G sources |
| Tender Sources | [S] | EU TED source, categories, countries, min value, keywords, match profile from library, check frequency | **Omit MVP**; later with Finder |
| Deals / Deal review | [B only] | Bid/no-bid brief, recommendations (Bid … Need more information), gates, sign-offs, commitments, playbooks | **Omit MVP**; later bid/no-bid phase (OQ FA-08) |
| API usage | [B] | Token/cost analytics | **Add in MVP** as part of M14 |
| Anomaly check | [B] | "Find anomalies": contradictions across tender files, severity, actions | MVP+1 candidate (amendments, TQ rounds) |
| Send feedback | [L footer], form [B] | Category, rating, free text; email/role/page attached | **Parity** (internal feedback store, no PII beyond user ID) |
| Operator console | [B] | Multi-tenant control plane | **Omit** (single organisation; keep `tenant_id` column) |

---

## 5. Data model as observed

### 5.1 Entities and relationships

| Entity | Key fields (observed) | Evidence |
|---|---|---|
| Tenant / workspace | settings (section M19), feature flags, RBAC matrix | [L] |
| User | name, email, app role, status, last login | [L]/[S] |
| Permission matrix | permission x role (admin/creator/contributor/approver) booleans | [L] |
| RFP | id, title, customer, vertical, dueDate, status, outcome, brief, metadata{…}, openQuestions, requirementHighlights[], keyDates[], extractStartedAt, createdBy, createdAt, updatedAt, lastExtractFileIds, extractFiles, requirementsTotal, requirementsApproved | [L] |
| RFP settings | response guidelines (≤2000 chars) | [L] |
| Section | id, parentSectionId, path, depth, nodeKind, responseFormat, nodeRole, source, name, requirement, requiredLevel, sectionType, ordinal, status, confidence, assignee, assignees[], targetDate(+SetBy/SetAt), updatedAt | [L] |
| Section assignee | userEmail, role owner/reviewer/contributor | [L] |
| Response | id, version, text, citations[], confidence, createdBy, createdAt, parentResponseId, isCurrent, reviewState, conflictWith[], seededFromLibraryEntry | [L] |
| Comment | per response version, resolvable | [B] |
| Response attachment | evidence file on a response | [B] |
| Attachment (tender file) | id, kind, filename, fileKind, sizeBytes, pageCount, extractQuality, sourcePath, supersededAt/By, uploadedBy, explainer, explainerSource, libraryDocument | [L] |
| Compliance row | section, status, risk, reason, suggested fix, skipped, stale | [S]/[B] |
| Export version | template, version no., status, DOCX/PDF, stats, publish-to-library | [S] |
| Export template | name, format, archetype, sections, default, status, manifest (sections, guidance, optional/exclude, fill mode, placeholders, boilerplate) | [L] |
| Library item | id, sourceId, source, subFolder, name, relativePath, kind, format, contentType, industry, productL1, productL2, usageOutcome, tags, notes, rating, sizeBytes, sha256, templateStatus | [L] |
| Taxonomy | dimension → values (Product L2 → parent L1) | [L] |
| Eval criterion | name, description, weight, allowed score 0–10, colour, pillars[] | [L] |
| Chat thread / message | per RFP | [S]/[I] |
| Audit event | per section timeline | [S]/[B] |

```mermaid
erDiagram
    TENANT ||--o{ USER : has
    TENANT ||--o{ RFP : has
    TENANT ||--o{ LIBRARY_ITEM : has
    TENANT ||--o{ EXPORT_TEMPLATE : has
    TENANT ||--o{ EVAL_CRITERION : has
    RFP ||--o{ ATTACHMENT : "tender files"
    RFP ||--o{ SECTION : tree
    SECTION ||--o{ SECTION : children
    SECTION ||--o{ SECTION_ASSIGNEE : "owner/reviewer/contributor"
    USER ||--o{ SECTION_ASSIGNEE : ""
    SECTION ||--o{ RESPONSE : versions
    RESPONSE ||--o{ COMMENT : ""
    RESPONSE ||--o{ RESPONSE_ATTACHMENT : evidence
    SECTION ||--o| COMPLIANCE_ROW : assessed
    RFP ||--o{ EXPORT_VERSION : ""
    EXPORT_TEMPLATE ||--o{ EXPORT_VERSION : renders
    EXPORT_VERSION ||--o| LIBRARY_ITEM : "publish to library"
    RFP ||--o{ CHAT_THREAD : ""
    EVAL_CRITERION ||--o{ PILLAR : ""
```

Note: Emplay has **no business-domain entity** anywhere in this model [L].

### 5.2 Observed JSON shapes [L] (values abridged/illustrative, personal data removed)

RFP:

```json
{
  "id": "…", "title": "…", "customer": "…", "vertical": "…",
  "dueDate": "…", "status": "in_progress", "outcome": null, "brief": "…",
  "metadata": {
    "rfp_type": "…", "compliance": ["…"], "rfp_number": "…",
    "issuer_name": "…", "issuer_contact": "[redacted]",
    "estimated_value": "…", "evaluation_method": "…", "evaluation_weights": "…",
    "period_of_performance": "…", "submission_deadline_iso": "…", "submission_deadline_text": "…"
  },
  "openQuestions": ["…"],
  "requirementHighlights": [
    { "group_name": "…", "group_path": "…", "items_count": 0,
      "bullets": [ { "text": "…", "type": "mandatory | good_to_have" } ] }
  ],
  "requirementHighlightsUpdatedAt": "…",
  "keyDates": [ { "label": "…", "date_iso": "…", "date_text": "…" } ],
  "keyDatesUpdatedAt": "…",
  "extractStartedAt": "…", "createdBy": "…", "createdAt": "…", "updatedAt": "…",
  "lastExtractFileIds": ["…"], "extractFiles": ["…"],
  "sections": [], "attachments": [],
  "requirementsTotal": 271, "requirementsApproved": 0
}
```

Section:

```json
{
  "id": "…", "parentSectionId": "…", "path": "15.2.1.1.3", "depth": 5,
  "nodeKind": "group | leaf",
  "responseFormat": "prose | yesno | review | upload | grid | numeric | null",
  "nodeRole": "requirement | informational",
  "source": "extracted | manual",
  "name": "…", "requirement": "verbatim text", "requiredLevel": "mandatory | null",
  "sectionType": "scope | compliance | submission | admin | legal | technical | pricing | timeline | evidence | other",
  "ordinal": 0, "status": "pending | acknowledged | drafted | …", "confidence": 0,
  "assignee": "…",
  "assignees": [ { "userEmail": "[redacted]", "role": "owner | reviewer | contributor" } ],
  "targetDate": null, "targetDateSetBy": null, "targetDateSetAt": null, "updatedAt": "…"
}
```

Response:

```json
{
  "id": "…", "version": 1, "text": "…",
  "citations": [ { "snippet": "…", "source_kind": "corpus | …", "source_path": "…" } ],
  "confidence": 0, "createdBy": "…", "createdAt": "…",
  "parentResponseId": null, "isCurrent": true, "reviewState": "draft",
  "conflictWith": [], "seededFromLibraryEntry": null
}
```

Attachment:

```json
{
  "id": "…", "kind": "primary | supporting", "filename": "…", "fileKind": "…",
  "sizeBytes": 0, "pageCount": 0, "extractQuality": "…", "sourcePath": "…",
  "supersededAt": null, "supersededBy": null, "uploadedBy": "…",
  "explainer": "…", "explainerSource": "ai | human", "libraryDocument": null
}
```

Home counts: `{ "new": 0, "inProgress": 0, "approved": 0, "dueThisWeek": 0 }`.

Observed inconsistencies within the model: `nodeRole` live shows only requirement|informational while the bundle also has instruction|evaluation_criteria; `requiredLevel` live is mandatory|null while the Summary uses good_to_have; assignees keyed by email.

---

## 6. Gaps and inconsistencies found in Emplay

| ID | Finding | Evidence | Recommended improvement |
|---|---|---|---|
| G-01 | Usage & Impact and Win-Loss dashboards are hard-coded demo data (networking-vendor content) | [L]/[S] | Build real analytics from our own data; ban literal figures in front-end |
| G-02 | Generic industry vocabulary (no Oil & Gas / energy); Product L1/L2 empty | [L] | Seed Yokogawa vocabularies per domain |
| G-03 | No business-domain field or access partition anywhere (RFP, library, templates, criteria) | [L] | First-class `business_domain`, SHARED authorisation, SQL-level filters, leakage tests |
| G-04 | Permission matrix says Manager cannot "Approve RFP", but bulk-approve rule text says "Approval requires Admin, Manager, section Owner, or Reviewer" | [L] matrix / [B] text | Split `response.approve` (section) from `rfp.approve` (sign-off); one documented rule |
| G-05 | Manager approval ambiguous: matrix off, rule text on; actual server behaviour untested | [L]/[B] | Explicit matrix in our design; tests per role |
| G-06 | "Approver" role column exists but no user holds it; Approver has no Edit/Submit/Assign but can Export | [L]/[S] | Keep Approver as a real role with defined duties (sign-off) or drop it (OQ) |
| G-07 | Export gated on "all drafted" while "Ready to Export" means "all approved"; approval never enforced before export | [L]/[S] | Pre-export validation including approval, with audited override |
| G-08 | Assets semantics differ from the user's brief: Emplay Assets = the RFP's tender files, not evidence (datasheets/certificates) linked to requirements | [L] | Keep Emplay semantics; add Evidence links per requirement and "missing evidence" checks |
| G-09 | Compliance is AI-only and advisory; no human verification state; vocabulary not configurable; no customer-facing compliance codes | [S]/[B] | Two-layer compliance (AI assessment + verified customer statement), per-domain vocabulary mapping |
| G-10 | RFP creator becomes Owner of every section by default; adding an Owner replaces the existing one | [L]/[B] | Keep default but show it; explicit RFP Owner; reassignment audited; last-owner protection |
| G-11 | No domain, deadline, owner or template at RFP creation | [L] | Required domain; optional deadline/owner/template at creation |
| G-12 | Primary file locked; changing it requires deleting the RFP (snapshot); amendments not modelled | [S] | Controlled main-document revision with requirement diff |
| G-13 | No "changes requested" / send-back state in observed enums | [B] | Add `changes_requested` with mandatory comment |
| G-14 | Assignees and API paths keyed by email | [L] | Opaque user IDs; email is mutable PII |
| G-15 | Self-sign-up lands users as Manager (who can create RFPs and export) | [B] | SSO-only provisioning; least-privilege default (Team Member, no domains) |
| G-16 | Eval criteria have no visible consumer on any RFP screen | [S] | Define consumer (scorecard) or defer |
| G-17 | Assignments progress is RFP-wide, not per assignee | [I] | Per-assignee progress |
| G-18 | Placeholder `<<Yokogawa Ref>>`→`operator_review`; unfilled values left as literals (`[INSERT FULL NAME]`) in exports | [L]/[S] | Validation lists unresolved placeholders before export |
| G-19 | Response guidelines injected "verbatim" into every AI call | [L] | Inject as delimited, policy-checked section through the gateway |
| G-20 | No internal-only flag; risk of internal notes reaching customer exports (seen in Yokogawa material) | [I] | Internal note field + export scanner |
| G-21 | Library "Flush corpus" deletes all content tenant-wide | [S]/[B] | Per-domain, soft delete, Admin-only, two-person or typed confirmation + audit |
| G-22 | Route guards observed only client-side | [B] | Backend-only authority, deny by default |

---

## 7. Unverified items

| ID | Item | Why unverified |
|---|---|---|
| U-01 | Extraction behaviour, timing, re-extract restore flow | Not executed |
| U-02 | Drafting/refine/regenerate outputs, bulk draft batching ("batches of 3"), pause | Not executed; [S]/[B] |
| U-03 | Server-side enforcement of permission matrix and route guards | Only client code seen |
| U-04 | Whether Manager can approve sections in practice | Conflicting evidence (G-04) |
| U-05 | How "Submit for review" is performed (no submit endpoint in API list) | Not executed |
| U-06 | Allowed RFP status transitions and who may trigger them | Endpoint only |
| U-07 | "Needs re-approval": status value vs flag | [B] string only |
| U-08 | `reviewState` values other than `draft` | Only `draft` observed |
| U-09 | Compliance run: prompts, scoring per row, skip semantics, stale detection | Gated live; [S] results only |
| U-10 | Export generation: template filling algorithm, XLSX fill, PDF rendering, duration | Gated live; [S]/[B] |
| U-11 | Publish to Library metadata defaults and resulting item | [B] |
| U-12 | Chat retrieval scope and citation behaviour | No question sent |
| U-13 | Library ingest, auto-tag accuracy, dedup, connectors | Not executed |
| U-14 | Eval criteria pillar use and the "Proposal Evaluation app" | No consumer seen |
| U-15 | Notification emails (assignment, completion, review) | Setting only |
| U-16 | Outcome recording UI and effects | [B] |
| U-17 | Opportunity Finder, Tender Sources, Deals, Anomaly check, API usage behaviour | Flags off live |
| U-18 | Approver role behaviour (no user holds it) | No user to observe |
| U-19 | Section "Activity" audit content and retention | Not opened in detail |
| U-20 | Assets role "Knowledge-base" adding the file to the Content Library for Admins | [B] text only |

---

## 8. Open questions

| ID | Question |
|---|---|
| FA-01 | **Resolved (1 Dec 2026):** Scopewright is a reference only; no code reuse. The GPL `extract-msg` dependency is therefore not adopted. |
| FA-02 | Should flagged-off Emplay modules (Opportunity Finder/Tender Sources, Deals, Anomaly check) be committed to a later phase, given the workshop decks request "RFP Finder" and bid/no-bid? |
| FA-03 | Can we get a non-production Emplay tenant where we are allowed to create/upload/draft/approve/export to verify U-01..U-12? |
| FA-04 | Assets: confirm the proposal to keep Emplay's tender-file semantics and add per-requirement Evidence links with "missing evidence" checks. |
| FA-05 | Compliance: which vocabulary is the default per domain (house E/C/CC/V/A/N/NA vs customer), what does "CE" mean, and is "Noted" treated as comply? |
| FA-06 | Is the customer-facing compliance statement verified by the section Reviewer, the Approver, or a dedicated compliance role? |
| FA-07 | Eval criteria: what should consume them in MVP (bid-fit scorecard, none)? |
| FA-08 | Is Approver retained as a distinct app role (bid sign-off), and should approvals remain inside the platform (one workshop source says approvals stay outside and are only recorded)? |
| FA-09 | Should export be blocked until all mandatory requirements are approved, with override, or only warned (Emplay behaviour)? |
| FA-10 | DES intra-group quotes: produce the YEA-to-affiliate quote, the customer-facing document, or both? |
| FA-11 | Which commercial/pricing content (price summary, T&Cs, per-diem) is in MVP scope, and how are priced vs unpriced variants handled? |
| FA-12 | Hard isolation for RSBM vs DES (separate schemas/indexes) or row-level filters + per-domain partial index (current proposal)? |
| FA-13 | Which content is SHARED by default (ISO certificates, company profile, T&Cs), and who may request SHARED status? |
| FA-14 | Identity provider for production: Entra ID or Okta (OIDC)? |
