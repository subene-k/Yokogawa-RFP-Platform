# Yokogawa AI RFP Management Platform – Business Requirements (Phase 0)

| Item | Value |
|---|---|
| Status | Phase 0 discovery draft – **all priorities and decisions are proposals pending approval** |
| Date | 1 December 2026 |
| Companion documents | `RSBM_REQUIREMENTS.md`, `DES_REQUIREMENTS.md` |
| Confidentiality | Internal. Contains no prices, personal names or verbatim customer passages. Customer/project names appear only as locators. |

### Source key

| Code | Source |
|---|---|
| **RSBM-deck** | `RSBM_Workshop_Proposal_AI-15 October 2026.pptx` (31 slides) – cited as "RSBM-deck s.N" |
| **DS-deck** | `V4 DS_Workshop_Proposal_AI-15 October 2026.pptx` (37 slides, workshop 19 Oct) – cited as "DS-deck s.N" |
| **RSBM-data** | Analysis of `Docs\RSBM\` (knowledge bank + training/test packs) |
| **DES-data** | Analysis of `Docs\DES\` (knowledge bank + training pack) |
| **SW-disc** | Scopewright repository discovery notes (`docs/discovery/workshop-requirements.md`, `change-requests-v3.md`). **Secondary source: per Scopewright discovery notes – needs Yokogawa confirmation.** |
| **Brief** | User brief / lead architect decisions brief (Phase 0 proposed decisions) |
| **Ref-product** | Reference product (Emplay) behaviour observed – context only, not a Yokogawa requirement |
| **Architect** | Proposed (architect) – no direct source; a design proposal |

Priority: **Must** (pilot cannot succeed without it), **Should** (expected in pilot, can be descoped), **Could** (later phase or stretch).

---

## 1. Purpose and scope of the pilot

**Purpose.** Prove that an AI-assisted platform can reduce the effort and turnaround of preparing Yokogawa technical proposals while keeping humans in control of every decision ("Agents prepare the work. Your team makes every decision." – RSBM-deck s.6, DS-deck s.6).

**Pilot scope as stated in both decks (s.3):**

| Module | Scope |
|---|---|
| RFP Finder | Monitor tender portals, summarise scope and deadlines, recommend bid/no-bid |
| Proposal Builder | Build a proposal from an RFP **or a brief (emails, notes)**; extract and classify requirements; check fit against knowledge assets; draft from approved content only; route sections for review/approval; assemble in the Yokogawa (or customer) template; approved proposals feed the next bid |

**Proposed MVP scope for this platform (Brief):** the Proposal Builder end to end. The RFP Finder and bid/no-bid (Deals) are feature-flagged off in the reference product and are proposed as a later phase (see §11, OQ-BR-03).

**Timeline (RSBM-deck s.17, DS-deck s.21):** October 2026 – January 2027, 16 weeks, RSBM and DS/DES as parallel tracks: initiation → discovery workshops → configure/customise (agents, templates, fit-gap criteria, RAG build, training-run tuning, UAT and InfoSec) → pilot execution → results and rollout recommendation. SW-disc additionally records internal testing in the 2nd week of December 2026, BU testing 2–3 weeks later and results in the last week of January 2027 (needs Yokogawa confirmation).

**Pilot validation dimensions (RSBM-deck s.31, DS-deck s.35):**
1. RFP understanding, requirement extraction and traceability
2. Use and governance of approved proposal and engineering content
3. Engineering understanding: architecture, interfaces, end-to-end workflows
4. Customisation and revision as requirements change
5. Clarifications, compliance, assumptions, exclusions and risk
6. Review and QC
7. Integration with Yokogawa commercial and enterprise systems
8. Productivity: time, effort, accuracy, consistency

---

## 2. Stakeholders

| Stakeholder | Role in the pilot | Source |
|---|---|---|
| Yokogawa Engineering Asia (YEA) – RSBM team | Pilot business unit 1: control and safety system (DCS/SIS/ICSS) proposals | RSBM-deck; RSBM-data |
| YEA – Digital Solutions (DS) team, here **DES** | Pilot business unit 2: terminal/logistics and blending solution proposals | DS-deck; DES-data |
| Yokogawa local affiliates (e.g. Middle East & Africa, Europe, Russia entities) | Customer-facing bidders for many DES bids; YEA quotes back-to-back to them | DES-data (BAPCO, Rompetrol, Taneco proposals) |
| End customers / EPC contractors | Issue RFQs, compliance templates, TQs and comments; never platform users | RSBM-data; DES-data; SW-disc C9 |
| Pilot role holders | Admin, preparer, reviewer, approver, alert receiver, content repository owner, SME | RSBM-deck s.14, DS-deck s.18 |
| Yokogawa InfoSec / IT | UAT and InfoSec gate, SSO at commercial go-live, hosting approval | RSBM-deck s.17, s.21–23 |
| Stratagile | Facilitator/vendor of the pilot, author of both workshop decks | Decks |
| Approval authorities (management, legal, margin approval) | Approve outside the platform; decision recorded only | SW-disc C8 (needs Yokogawa confirmation) |

---

## 3. The two business domains and why they must be separated

| Dimension | RSBM | DES |
|---|---|---|
| Product focus | CENTUM VP (DCS), ProSafe-RS (SIS/ESD/FGS), ICSS packages, OTS and add-ons | Terminal automation / TAS / TMS (TLSVP), VisaOM, PETRO planning, on-line blending |
| Typical bid | EPC- or packager-issued ICSS RFQ, engineering-heavy (I/O, BOM, cabinets) | Software/application solution, often an intra-group quote to a Yokogawa affiliate |
| Proposal format | Per-chapter PDF package (A1.1 … B3) | Single Word document (TLS-/AMB- skeleton) |
| Compliance format | E/C/V/A/N, customer workbooks | E/C/CC/V/A/N/na, EPC TBE forms |
| Volume (SW-disc, unconfirmed) | 150–200 RFPs/quarter incl. revisions; 50–70 net-new | ~50 proposals/year; ~50 % informal briefs |
| Roles (SW-disc, unconfirmed) | 7 roles incl. approver; commercial restricted | 3 levels: initiator → contributor → reviewer; no approver |

**Why separation is required:**
1. **Confidentiality:** each domain handles different customers' confidential RFQs; content from one domain must not appear in the other (DES-data §10; Brief).
2. **Retrieval quality:** DCS General Specifications are irrelevant (and misleading) for a TMS proposal and vice versa; mixed retrieval produces wrong product claims (Architect).
3. **Different templates, vocabularies, roles and metrics** per domain (SW-disc §2; RSBM-data; DES-data).
4. **Decks run the domains as separate tracks** with separate workshops (RSBM-deck s.17).

Overlap exists at interfaces (TAS integrates with DCS/SIS; blending uses CENTUM VP). Corporate boilerplate (company profile, ISO certificates, quality policy) may be marked **SHARED** by an Admin (Brief).

---

## 4. Shared (cross-domain) requirements

### 4.1 Domain, access and governance

| ID | Requirement | Source | Priority | Acceptance criterion |
|---|---|---|---|---|
| BR-001 | Every RFP, library item, export template, evaluation-instruction set and response-guideline default belongs to exactly one business domain (RSBM or DES) or is explicitly marked SHARED by an Admin (audited). | Brief; RSBM-deck s.17 | Must | Creating an RFP or library item without a domain is rejected; marking SHARED writes an audit event. |
| BR-002 | Users hold domain memberships (RSBM, DES or both); the backend returns only RFPs and library items of their domains. | Brief | Must | API test: a DES-only user receives 403/empty for every RSBM RFP, library item, export and search result. |
| BR-003 | Retrieval applies the domain filter inside the query (domain X + SHARED only); automated cross-domain leakage tests exist. | Brief | Must | Leakage test suite passes: zero RSBM chunks returned for any DES RFP query and vice versa. |
| BR-004 | Role sets are configurable per domain (RSBM 7-role set; DES 3-level set) on top of the app-role / section-role model. | RSBM-deck s.14; SW-disc §2 (needs confirmation); Brief | Must | Admin can configure each domain's role catalogue; effective permission = app role AND section role AND domain membership, enforced server-side. |
| BR-005 | Human-in-the-loop: agents never submit, approve or send; every AI action is tied to a user. | RSBM-deck s.6, s.22 | Must | No endpoint lets an AI job change status to approved/submitted; audit log shows the initiating user for every AI call. |
| BR-006 | Approvals can be recorded as external decisions (decider, date, external reference) rather than an in-app chain. | SW-disc C8 – needs Yokogawa confirmation | Should | An approval record with external reference can be captured and is shown on the RFP and in the audit log. |
| BR-007 | Restricted commercial sections: only listed members see/edit them. | SW-disc C10, CR 19 – needs confirmation | Must | A user not on the list cannot read restricted sections via UI, API, search, chat or export. |
| BR-008 | Append-only audit trail of uploads, AI calls, edits, approvals, exports and permission changes; versioned prompts. | RSBM-deck s.22 | Must | Audit table rejects updates/deletes; each AI output records prompt version and model. |

### 4.2 Intake and understanding

| ID | Requirement | Source | Priority | Acceptance criterion |
|---|---|---|---|---|
| BR-010 | A bid can start from a formal RFP package or from an unstructured brief (emails, notes, meeting minutes). | RSBM-deck s.3; DS-deck s.3; SW-disc C1 | Must | A bid can be created from a brief only, and requirements/outline are produced from it. |
| BR-011 | Ingest PDF (text, scanned, up to ~1,500 pages, large vector drawings), .docx, legacy .doc, .xlsx/.xlsm/.xls, .msg with attachments, nested .zip, .pptx, images; Visio/DWG accepted as attachments. | RSBM-data §2.4; DES-data §9; RSBM-deck s.30 ("PDF, Word, Excel and scanned files") | Must | Every file type in the training packs is accepted; unsupported content is stored and flagged, never silently dropped. |
| BR-012 | Detect image-only/low-text pages and drawings; apply OCR or vision, or classify as "drawing / reference only" and exclude from requirement extraction. | RSBM-data §2.3; DES-data §9 | Must | Each page carries an extraction-quality flag; drawings do not produce spurious requirements. |
| BR-013 | Tolerant parsing: broken external links/custom properties in Excel, legacy BIFF failures, non-standard Word heading styles, Cyrillic code pages. | RSBM-data §2.3; DES-data §4.2, §9 | Must | All training-pack workbooks and documents open (with fallback conversion) without manual repair. |
| BR-014 | Exclude junk on ingestion (Thumbs.db, scripts, logs, browser caches, inline email images) and deduplicate files (hash, "Copy" folders, cumulative snapshots). | RSBM-data §2; DES-data §9 | Must | Ingestion report lists excluded and duplicate files; no duplicate chunks in the index. |
| BR-015 | RFP summary: scope, buyer/EPC/end user, key dates, submission rules, evaluation criteria and mandatory pass/fail conditions, each with page citation. | RSBM-deck s.24 (RFP Summariser, Eligibility Checker); DES-data §4.1 | Must | Summary fields are populated with citations for the BAPCO and one RSBM test tender; reviewer confirms correctness. |
| BR-016 | Requirement extraction with clause-level traceability (document, clause number, page) and classification by the domain taxonomy. | Decks s.25/s.29 (Requirements Analyst); validation dimension 1 | Must | Each requirement links to source document, clause and page; recall measured on test pack (target agreed in OQ-BR-07). |
| BR-017 | Anomaly/clarification digest on upload (unclear, conflicting or open-ended requirements, with page references). | Decks (Clarification Drafter); SW-disc C2 | Should | Digest generated automatically after extraction; each item cites page(s). |
| BR-018 | Tender amendments and specification revisions update the requirement baseline; a delta (added/changed/removed clauses, affected sections) is shown and owners alerted. | Validation dimension 4; DES-data §8; SW-disc C5/C6 | Must | Uploading a revised spec produces a clause-level delta; only affected sections are marked for regeneration. |
| BR-019 | RFP Q&A chat over tender documents and drafts with exact page references. | Decks (RFP Q&A Assistant) | Should | Answers cite document and page; citations resolve to the cited text. |
| BR-020 | Translation of non-English source documents (Vietnamese, Russian, Korean seen) for understanding; English output. | Decks (Translator agent); DES-data §9 | Should | A Russian or Vietnamese specification can be extracted with requirements shown in English and original text retained. |

### 4.3 Drafting, compliance and clarification

| ID | Requirement | Source | Priority | Acceptance criterion |
|---|---|---|---|---|
| BR-030 | Draft from approved content only, with citations to library or tender sources; uncited claims flagged. | Decks s.3; Draft Writer | Must | Every generated paragraph has at least one citation or an "unsupported" flag. |
| BR-031 | Source provenance tiers shown on every citation (approved library → general base such as public website → inferred from tender); per-domain allow-list. | SW-disc WS-N-03 – needs confirmation | Should | Citation badge shows tier; a domain can disable the general base. |
| BR-032 | Per-requirement compliance statement using a **configurable, per-domain vocabulary** mapped to the internal assessment status (see §9). | RSBM-data §4; DES-data §5; Brief | Must | Admin can define codes/labels per domain and per customer template; every code maps to one internal status. |
| BR-033 | Fit & gap: each requirement rated against knowledge assets; gaps produce draft deviations/clarifications for expert confirmation. | Decks (Fit & Gap Checker) | Must | Gap items appear in a review queue; none reach export without human confirmation. |
| BR-034 | Clarification/TQ drafting with clause reference, human approval before sending, and a multi-round register with Open/Closed status. | Decks (Clarification Drafter); RSBM-data §3.4; DES-data §4.4 | Must | TQ register exports to xlsx with clause references and round history. |
| BR-035 | Separate technical and commercial deviation/compliance tracks with separate owners. | RSBM-data §4 (technical vs commercial deviation lists); SW-disc WS-N-09 | Should | A bid can hold two lists with different assignees and access rules. |
| BR-036 | Cross-customer contamination guard: content reused from another customer's bid is flagged for review; customer names/references from other projects are detected. | DES-data §4.3 (hidden-sheet leakage); RSBM-data §6 | Must | Draft containing another customer's name or project-specific remark is flagged before approval. |
| BR-037 | Internal/external flag on content (internal notes, owner/assignee columns, "internal use only" sections) excluded from customer exports. | DES-data §4.3, §10 | Must | Customer export contains no internal-flagged content; test with BAPCO-style workbook. |
| BR-038 | Answer checks (faithfulness, grounding, relevance) before a draft is shown as ready. | Decks s.22/s.26 | Should | Each draft carries a grounding score; low scores are flagged. |
| BR-039 | Evidence links (datasheets, certificates) per requirement, with missing-evidence and expired-certificate flags. | Brief; SW-disc WS-N-15 | Should | Requirement view lists linked evidence; export validation lists requirements with missing evidence. |

### 4.4 Collaboration, assembly and export

| ID | Requirement | Source | Priority | Acceptance criterion |
|---|---|---|---|---|
| BR-040 | Proposal planner: outline in the selected template, requirement → section → owner mapping. | Decks (Proposal Planner) | Must | Every requirement maps to at least one section; unmapped requirements are listed. |
| BR-041 | Section assignment to owners/contributors/reviewers with due dates; SME collaboration; send back for rework with reason. | Decks s.7 steps 4–5; SW-disc WS-N-19; Brief | Must | Assignment, rework and approval history are recorded per section. |
| BR-042 | Template-faithful assembly: fill the uploaded Yokogawa or customer template in place (cover page, numbered ToC, styles, placeholders); never a generic document. | Decks s.3; RSBM-data §3.1; DES-data §4.2; Brief | Must | Exported DOCX opens in Word with the template's styles, numbering, cover and ToC intact (checked on one RSBM and one DES master). |
| BR-043 | Export the compliance/deviation list both in the Yokogawa house format and **into the customer's own workbook/form**, preserving its columns and sign-off blocks; hidden legacy sheets removed. | RSBM-data §4; DES-data §5; SW-disc C11 | Must | Export of a training-pack customer template round-trips with only response columns changed. |
| BR-044 | Proposal revisions (R0, R1 … / Rev 0 …) with revision history and change summary; label scheme per domain. | RSBM-data §3.1; DES-data §4.2; SW-disc §2 | Should | Two revisions can be compared; revision table updates automatically. |
| BR-045 | Pre-export validation: unanswered, pending review, unapproved, non-compliant mandatory, missing evidence, missing template sections; authorised override with audit. | Brief | Must | Export blocked with a list of issues; override requires permission and reason. |
| BR-046 | Priced and unpriced variants; pricing data excluded from drafting in the pilot. | SW-disc C10 – needs confirmation; DES-data §4.2 | Must | Unpriced export contains no price, rate or cost fields. |
| BR-047 | Knowledge capture: final submitted proposal (and its compliance/TQ lists) can be published to the domain library with outcome tag. | Decks s.3, s.7 step 7 | Should | Published items appear in the library with domain, customer, revision and outcome metadata. |
| BR-048 | Post-submission ("hypercare") stage: bid stays open for buyer queries; answers cite the submitted version. | SW-disc C13 – needs confirmation | Could | Status "submitted" still allows Q&A and TQ responses. |

### 4.5 Library, analytics and platform

| ID | Requirement | Source | Priority | Acceptance criterion |
|---|---|---|---|---|
| BR-050 | Content library with domain, content type, product/solution (L1–L4), industry, region, customer, outcome, status (approved/draft/discontinued), validity date. | Decks (Library Curator, Freshness Checker); SW-disc C16, CR 23 | Must | Library items are filterable by all listed tags; discontinued items excluded from retrieval by default. |
| BR-051 | Library curation workflow: owner, approval state, freshness review. | Decks (Library Curator, Freshness Checker); RSBM-deck s.14 (content repo owner) | Should | Only approved items are used for drafting; stale items flagged. |
| BR-052 | Win/loss/no-decision outcome and reason captured per RFP. | Decks s.13/s.17 (inputs), Win/Loss Analyst; SW-disc WS-N-20 | Should | Outcome mandatory before an RFP can be archived. |
| BR-053 | Usage and productivity metrics: token use and cost per period and per RFP; effort and turnaround indicators aligned to the KPIs in §6. | Decks s.15–16; SW-disc CR 24 | Should | Dashboard shows real (not demo) figures from the platform's own records. |
| BR-054 | Security baseline: no public internet exposure (VPN/company network), RBAC, key vault, encryption in transit (TLS 1.2+) and at rest, private database and vector search, outbound allow-list, new features off until approved, pen-test tracking. | RSBM-deck s.5, s.21–23; DS-deck s.25–27 | Must | InfoSec checklist signed off at UAT. |
| BR-055 | All model calls through a safety gateway (content filter, PII removal, prompt-injection defence, audit, cost metering). | RSBM-deck s.21–22 | Must | No service other than the gateway holds model credentials; redaction verified by test. |
| BR-056 | SSO (SAML/OIDC) at commercial go-live; pilot may use local accounts. | RSBM-deck s.21; SW-disc C19 | Should (go-live: Must) | Identity provider integration documented and testable before go-live. |
| BR-057 | RFP Finder (tender discovery, classification, enrichment, scoring). | Decks s.3, s.20 / s.9 | Could | Deferred; see OQ-BR-03. |
| BR-058 | Go/No-Go assistant using a configured eligibility checklist; recommendation explained; a person decides. | Decks (Eligibility Checker, Bid Qualifier); SW-disc C18 (on hold until criteria shared) | Could | Deferred until checklists are provided. |
| BR-059 | Integration with Yokogawa commercial/enterprise systems (approval system, CRM/ERP references). | Validation dimension 7 | Could | Requirements to be defined; see OQ-BR-10. |

---

## 5. Target workflow

The decks define a 3-step Finder flow and a 7-step Builder flow (RSBM-deck s.7, DS-deck s.7). The table below is the proposed target workflow, validated against those steps.

> **Reconciliation with the brief's 17-step workflow** (create RFP → select domain → upload → AI processing → summary → extract requirements → review requirements → assign → library search → AI suggested responses → contributors submit → reviewers approve → link assets → compliance → owner review → select template → generate DOCX):
> - Brief steps 1–17 map onto target steps 3–15 below; the order is consistent.
> - **Not in the brief but evidenced in the material:** tender discovery and Go/No-Go (target 1–2, deferred), pre-bid clarification/TQ drafting (8), post-bid TQ/CRS rounds and proposal revisions (16), outcome and knowledge capture (17).
> - **Emplay ordering differences:** Emplay runs compliance assessment once every requirement is *drafted* (before approval), and gates export on *drafted*, not *approved*. Emplay chooses no domain at creation, and assigns per section rather than per RFP. Proposed: keep Emplay mechanics, add the domain at creation, and block export until approved, with an audited override (see `OPEN_QUESTIONS.md` Q-08, Q-10).

| # | Target step | Deck stage (s.7) | Evidence in material | Differences / notes |
|---|---|---|---|---|
| 1 | Tender discovered or received (portal, email + zip, affiliate/EPC brief) | Finder 1 | RFQs arrive mostly as .msg + zip (RSBM-data, DES-data) | Finder deferred (BR-057); email/affiliate intake is the dominant real path |
| 2 | Qualification and Go/No-Go | Finder 2–3 | Eligibility checklists not shared (SW-disc) | Deferred; record decision manually |
| 3 | Create RFP in a business domain; assign owner | Builder 1 | Domain separation not in decks; required by Brief | Domain selection is a Yokogawa addition |
| 4 | Upload tender files / brief; classify main vs supporting vs reference | Builder 2 | Many files per RFQ (up to 75) | — |
| 5 | Parse, OCR, deduplicate, translate | Builder 2 (Document Reader, Translator) | Scans, drawings, multilingual | — |
| 6 | Summary, key dates, evaluation and mandatory criteria | Builder 2 | BAPCO no-deviation rule | — |
| 7 | Requirement extraction and classification; anomaly digest | Builder 2 | Clause-numbered specs | — |
| 8 | Draft clarification questions (pre-bid TQ/TCR); human approves and sends outside the platform | Builder 2 (Clarification Drafter) | TCR/TQ registers in most tenders | Pre-bid TQ loop is evidenced in data but not an explicit Builder step in the decks; verify presence in user list |
| 9 | Plan outline in template; map requirements to sections and owners | Builder 2 | Templates per domain | — |
| 10 | Fit & gap and compliance pre-assessment | Builder 3 | E/C/V/A/N, customer vocabularies | User list uses Compliant / Partially / Non-compliant / N/A / Pending Verification – needs mapping (§9) |
| 11 | Draft sections from approved content with citations; link evidence | Builder 3 | Boilerplate chapters dominate | Evidence linking is from the user brief, not the decks |
| 12 | SME collaboration, contributor edits, send back for rework | Builder 4 | Email-based requests to engineers (DES .msg) | — |
| 13 | Review: compliance, fact and style checks; reviewer approval | Builder 5 | — | Final approval may be external (SW-disc C8) |
| 14 | Pre-export validation | Builder 5 | — | From user brief / Brief |
| 15 | Assemble and export (template, per-chapter package, customer compliance workbook) | Builder 6 | Per-chapter PDFs (RSBM), single DOCX (DES) | — |
| 16 | Submission (outside the platform) and post-bid TQ/CRS rounds; tender revisions → new proposal revision | Builder 6 | R0–R5 revisions, multi-round CRS | Post-bid rounds and revisions are heavily evidenced; may be under-represented in the user list |
| 17 | Outcome capture and knowledge capture to library | Builder 7 | No outcome tags in data | — |

---

## 6. KPIs and success criteria

From RSBM-deck s.15–16 and DS-deck s.19–20 (identical in both). Figures are the decks' **illustrative** targets, not baselines; Yokogawa baselines have not been provided.

| Module | Metric | Illustrative target | Measurable in pilot |
|---|---|---|---|
| Finder | Sources monitored | +X % coverage | Yes |
| Finder | Monitoring effort | e.g. 20 h/month → automated | Yes |
| Finder | Relevant RFPs identified | e.g. 750 in FY27 (+350 %) | No |
| Finder | Qualification effort | 2 h → 45 min per RFP (−62.5 %) | Yes |
| Finder | Discovery delay / missed opportunities | 0 / vs FY27 actuals | Yes |
| Builder | Proposal volume | +Y % | Yes |
| Builder | On-time completion rate | not given | Yes |
| Builder | Development effort (man-days) | Low −70 %, Medium −50 %, High −40 % | Yes |
| Builder | Turnaround time | Low −90 %, Medium −60 %, High −50 % | Yes |
| Builder | QC issues per proposal | TBD | Yes |
| Builder | Final proposal format quality | Qualitative scoring vs 2–3 historical proposals | Yes |

Revenue attribution is explicitly excluded (open for discussion). SW-disc C20 records that both BUs regard metrics as indicators rather than hard KPIs (needs confirmation). SW-disc also records a target of >80 % accuracy on terminal-management samples for architecture, Basis & Assumptions and RFQ-specific exclusions (needs confirmation).

**Proposed (architect) pilot quality measures:** requirement-extraction recall and precision on the test pack; compliance-status agreement with the submitted proposal; citation validity rate; cross-domain leakage = 0; PII leakage in exports = 0.

---

## 7. Data inventory summary

| Item | RSBM | DES |
|---|---|---|
| Files / size | 1,971 files, ~3.1 GB (knowledge bank ~1.6 GB, training ~1.5 GB) | 278 files, ~437 MB |
| Main formats | pdf 1,394; msg 115; xlsx 107; docx 57; doc 52; zip 13; vsd 12; xlsm 8; xls 4; pptx 1; dwg 1 | pdf 135 (3,468 pp); docx 57; jpg 36; xlsx 22; xls 10; msg 5; doc 4; md 4; pptx 1 |
| Knowledge bank | ~780 PDFs (with duplicates): CENTUM VP GS (125), field-instrument GS/IM/drawings/brochures, few references, 2 certificates | ~2,000 words of public marketing text (4 SCM pages) |
| Training / test tenders | 10 training + 5 test projects | 13 tenders (10 TMS, 3 blending); test split not defined |
| Languages | English | English, Vietnamese (parallel EN/VN), Russian, Korean (notes, filenames) |
| OCR / vision needs | KB sample ~97 % text layer; drawings (P&ID, GA, cabinets) vector/sparse text; specs up to 1,521 pages; some huge vector PDFs fail standard parsers | 28 of 135 PDFs low-text or failing (scanned TQ, P&IDs, CAD exports) |
| Noise | Browser profile cache, scraper scripts, logs, Thumbs.db, duplicate "All" vs "Original/Extra" sets, "Copy Copy" folder | Thumbs.db, "- Copy" files, cumulative TQ snapshots, identical files across spec revisions |
| Win/loss tags | None | None |

SW-disc records ~18 % of training PDFs without a text layer (domain not specified).

---

## 8. Confidentiality and data-handling requirements

| Data class | Where found | Risk | Recommended handling | Priority |
|---|---|---|---|---|
| Prices, per-diem rates, cost-to-affiliate, BOQ/Schedule of Rates, vendor quotations | RSBM B1/priced zips, vendor .msg; DES Rompetrol/Taneco PDFs, "Unpriced" BAPCO still holding per-diem rates | Commercial leakage | Exclude from retrieval index by default; classify on ingestion; restricted commercial sections; redact in unpriced exports | Must |
| CVs / resumes | RSBM HammerHead zip; DES YTLP/Jurong appendices | PII, consent | Separate credentials store, restricted access, explicit consent confirmation before use (OQ-BR-08) | Must |
| Contacts (names, emails, phones) | .msg headers/signatures, revision tables, cover letters, forms | PII | Strip at ingestion and through gateway PII removal; keep only role labels | Must |
| Banking and financial statements | RSBM Shell submission (banking info, financials) | Financial data | Exclude from ingestion entirely unless explicitly approved | Must |
| Hidden sheets from other projects | DES BAPCO compliance workbook (7 hidden sheets, other customers) | Cross-customer leakage | Detect and quarantine hidden sheets; never export them; review before reuse | Must |
| Competitor TQs | DES BAPCO portal TQ export (other bidders' queries) | Sensitive competitive data | Tag "competitor data"; exclude from drafting retrieval; restricted access; retention rule (OQ-BR-09) | Must |
| Internal notes and owner columns | DES compliance and CRS workbooks, "Internal Use Only" responsibility matrix | Internal content exposed to customer | Internal/external flag; stripped on export (BR-037) | Must |
| Customer RFQ content and infrastructure details (OT network, cyber) | All tenders, marked confidential | Leakage across bids/domains | Per-RFP and per-domain access; no verbatim reuse across customers without review (BR-036) | Must |
| Harvested portal content and scraper artefacts | RSBM knowledge bank (customer portal harvest, browser cache) | Terms of use, junk | Confirm Yokogawa permits use; delete browser cache (OQ-BR-11) | Should |
| Yokogawa proprietary proposals | All outputs carry confidentiality notes | IP | Private hosting, no public exposure; gateway with approved model endpoint | Must |

---

## 9. Compliance status vocabularies and mapping

Vocabularies differ by domain and by customer. The deck's generic "met / partly met / not met" (Fit & Gap Checker) is insufficient.

| Vocabulary | Codes | Domain |
|---|---|---|
| YEA house Table of Compliance (RSBM) | E Enhancement, C Comply, V Variation, A Alternate, N Noted | RSBM |
| YEA house Table of Compliance (DES) | E, C, **CC** Comply with Comments, V, A, N Noted & Understood, **na** Not Applicable | DES |
| Customer compliance workbook (MODEC) | In Compliance, Noted, Alternative, Excluded, Not Applicable, Deviation; "Quoted as option" | RSBM |
| Cyber-security compliance legend | Comply, Deviation, Alternative, Noted, TBD | RSBM |
| EPC TBE (JESA) | C, N, CE (undefined), A | DES |
| EPC reviewer codes (Pavlodar) | A Acceptable, X Not acceptable, S To be specified by bidder, NA | DES |
| TQ / TCR / deviation list status | Open / Closed; Query closed / still open; YES/No cost impact | Both |
| Reference product (AI assessment) | fully_compliant, partially_compliant, non_compliant, missing, requires_manual_check, not_applicable | — |
| User brief | Compliant, Partially, Non-compliant, N/A, Pending Verification | — |

**Requirements:**
- **BR-060 (Must):** a configurable vocabulary per domain and per customer template, each code mapped to one internal status. *Source: RSBM-data §4; DES-data §5; Brief.* Acceptance: Admin creates a vocabulary, maps codes, and exports use the customer's codes.
- **BR-061 (Must):** the AI suggestion and the human verification state (pending_verification → verified) are stored separately. *Source: Brief.* Acceptance: no export marks an item verified unless a human verified it.
- **BR-062 (Must):** compliance statistics are computed in deterministic code. *Source: Brief.*

**Proposed (architect) canonical internal statuses:** Comply · Comply with clarification (Noted / CC) · Enhancement · Alternative · Deviation / Variation · Exception / Excluded · Option · Not applicable · Requires manual check. Whether "Noted" counts as compliant is an open question (OQ-BR-05).

---

## 10. Proposal document structures (summary)

| Domain | Structure | Detail |
|---|---|---|
| RSBM | Per-chapter PDF package: Table of Content; A1.1 Proposal Basis & Assumptions; A1.2 Table of Compliance or Deviation List; A2 System Architecture; A3 I/O Summary; A4 Bill of Materials; B1 Price Summary; B2 General T&Cs; B3 Site Service Rates. Mail-merge cover and ToC per chapter. | `RSBM_REQUIREMENTS.md` §6 |
| DES – TMS/TAS (TLS-) | Single DOCX: Executive Summary; Proposed Solution Overview; Project Execution; Scope of Supply; Warranty & AMC; Commercial; TMS Solution Overview (module library); optional References, Compliance to Specifications, Resumes | `DES_REQUIREMENTS.md` §6 |
| DES – Blending (AMB-) | Full DOCX/PDF (7 chapters) or short quotation letter (5 sections) | `DES_REQUIREMENTS.md` §6 |

Both domains reuse heavily templated boilerplate (RSBM: A1.1 skeleton stable across years; DES: module-description library), so template-prune drafting (start from master, remove irrelevant parts, fill project-specific values) is a strong fit (SW-disc WS-N-17, needs confirmation).

---

## 11. Out of scope or unclear

| Item | Status | Source |
|---|---|---|
| Pricing generation and price data in drafting | Out of pilot (restriction still needed) | SW-disc C10 – needs confirmation |
| In-app approval chains | Out; external decision recorded | SW-disc C8 – needs confirmation |
| External users (customers, vendors) | Out; internal users only | SW-disc C9 – needs confirmation |
| RFP Finder / tender discovery | Deferred (decks include it; reference product has it off) | Decks; Brief |
| Go/No-Go recommendation | Deferred until checklists provided | SW-disc CR V3 – needs confirmation |
| Architecture drawings | Unclear: low priority (SW-disc C17) vs later re-prioritised for DES TMS samples | SW-disc – needs confirmation |
| BOM / I/O sizing automation (RSBM) | Unclear; proposed as assist only | RSBM-data §3.5 |
| Integration with Yokogawa enterprise systems | Unclear; no system named | Validation dimension 7 |
| SaaS multi-tenant operator console | Out | Brief |
| SSO | Pilot: out; go-live: required (Okta named by SW-disc; Entra ID possible) | Decks; SW-disc |

---

## 12. Gaps – not verifiable from available material

1. **Workshop answers / minutes not provided.** Both decks contain questions only; volumes, turnaround times, man-days, reuse ratios, review issues and Go/No-Go owners are unknown. SW-disc reports minutes with numbered requirements (WS-A-01…40, WS-B-01…68) but these were not available to us.
2. **Win/loss/no-decision tags** are missing for all training and test tenders.
3. **Train/test split:** RSBM is 10/5 (deck asked 80/20); DES has no defined test set.
4. **Baselines** for KPIs (current effort, turnaround, proposal volume) are not given.
5. **Go/No-Go and eligibility checklists** not shared.
6. **Master templates** (current Word masters) not provided; only past proposals.
7. **Answer rules** (preferred sources, reuse vs generate, treatment of missing information) requested in decks but not supplied.
8. **Governance approval** for using real proposals: SW-disc reports it was still pending at the customer (needs confirmation).
9. **Feature-request deck V3.1** and minutes cited by SW-disc are not in the material we hold.
10. **DES deck** still contains DCS-specific slides copied from RSBM; DES-specific asks are not finalised.
11. The brief's 17-step workflow has been reconciled at a high level (§5). Line-by-line confirmation with Yokogawa is pending (OQ-BR-01 / Q-08).

---

## 13. Open questions

| ID | Question |
|---|---|
| OQ-BR-01 | Reconcile the user's 17-step workflow with the target workflow in §5 (step numbering, pre-bid TQ loop, post-bid rounds). |
| OQ-BR-02 | Can Yokogawa provide the workshop minutes/answers (volumes, TAT, man-days, reuse %, review issues, Go/No-Go owner)? |
| OQ-BR-03 | Is the RFP Finder (and Go/No-Go) in pilot scope or a later phase? |
| OQ-BR-04 | Which items may be marked SHARED across RSBM and DES (company profile, ISO certificates, T&Cs)? |
| OQ-BR-05 | Canonical compliance vocabulary: is "Noted"/"CC" counted as compliant? Approve the proposed internal status set and mapping. |
| OQ-BR-06 | Are approvals recorded as external decisions only, or is an in-app reviewer approval required? |
| OQ-BR-07 | Agreed quality targets for the pilot (extraction recall, compliance agreement, >80 % accuracy claim). |
| OQ-BR-08 | Consent and retention policy for CVs used in proposals. |
| OQ-BR-09 | Retention and handling policy for .msg threads and competitor TQ data. |
| OQ-BR-10 | Which Yokogawa enterprise systems (approval, CRM, ERP) must the pilot integrate with, if any? |
| OQ-BR-11 | Is use of harvested customer-portal content permitted; may the scraper artefacts be deleted? |
| OQ-BR-12 | Approved model endpoint and hosting (Yokogawa Azure vs vendor private cloud) for pilot and go-live. |
| OQ-BR-13 | Identity provider for go-live: Okta or Entra ID? |
| OQ-BR-14 | Win/loss/no-decision tags and final-submitted revision for every training/test tender. |
| OQ-BR-15 | Has Yokogawa governance approved use of real proposals and customer RFQs in the pilot? |
| OQ-BR-16 | Is translation required for output, or only for understanding source documents? |
| OQ-BR-17 | Should "evidence assets" (datasheets, certificates linked to requirements) be a separate concept from the RFP's own tender files? |
