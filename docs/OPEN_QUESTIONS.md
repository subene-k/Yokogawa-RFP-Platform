# Open Questions

Consolidated from all Phase 0 documents (1 December 2026). Detailed wording is in the referenced document. **Blocking** questions must be answered, or explicitly deferred with an agreed default, before the phase listed.

Legend: **B** = blocking (phase noted) · **D** = proposed default applies if not answered · Owner: StratAgile (SA), Yokogawa RSBM (Y-R), Yokogawa DES (Y-D), Yokogawa IT/Security (Y-IT).

## 1. Blocking before Phase 1 (Foundation)

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-01 | **Scope and dates.** The Scopewright notes cite a pilot timeline (internal testing 2nd week of Dec 2026; results last week of Jan 2027). The phased plan needs ~24–30 weeks. What is the MVP cut and target date? | Follow phased roadmap; agree MVP = Phases 1–9 | SA | DEVELOPMENT_ROADMAP |
| Q-02 | **Identity provider:** Entra ID or Okta (OIDC)? JIT provisioning or SCIM; mapping of IdP groups to app roles and domains | OIDC generic; local login in dev only | Y-IT | FA-14, OQ-BR-13, RP-12 |
| Q-03 | **Model endpoint — resolved 1 Dec 2026 (user): Anthropic API (direct).** Only the AI Gateway holds the API key (in its own environment, never in chat or Git). Production hosting (Yokogawa Azure vs other private cloud) is still open. *Embedding model: self-hosted bge-m3 (user, 2 Dec 2026, D-048).* | Self-hosted embeddings until decided | User / Y-IT | OQ-BR-12 |
| Q-04 | ~~Data-use approval for AI processing of real tenders~~ **Resolved 1 Dec 2026 (user): yes.** Real tender text may be processed by AI through the AI Gateway (PII redaction, audit, approved endpoint). Repository, CI and test fixtures still use fictional data only. | — | User | OQ-BR-15, OQ-BR-08 |
| Q-05 | ~~Scopewright licence/IP: may code be reused?~~ **Resolved 1 Dec 2026:** Scopewright is a **reference only**. No code is copied or ported, so its licence/IP status no longer blocks us. | — | User | FA-01, SCOPEWRIGHT §6 |
| Q-06 | **Domain isolation strength:** row-level filters + RLS + per-domain vector index (proposed), or physically separate schemas/databases? | Row-level + RLS + leakage tests | SA / Y-IT | FA-12 |
| Q-07 | **Role model:** confirm two layers (app roles Admin/Manager/Team Member/Approver + section roles Owner/Contributor/Reviewer) + domain membership + explicit RFP Owner; need a read-only Viewer? affiliate staff access? | As proposed; no Viewer; internal users only | SA / Y | RP-01, RP-10, RP-11, OQ-RSBM-14, OQ-DES-15 |

## 2. Blocking before Phase 2–4

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-08 | **Workflow reconciliation.** Brief's 17 steps vs Emplay: in Emplay the domain is not chosen at creation, assignment is per section (not per RFP), there is no explicit submit endpoint visible, compliance runs only after everything is drafted, and export requires "drafted" but not "approved". Adopt brief's order with Emplay mechanics + explicit submit/approve? Include pre-bid TQ loop and post-bid clarification rounds? | Yes; TQ/clarification rounds as later enhancement | SA / Y | OQ-BR-01, G-07 |
| Q-09 | **Approvals:** in-app reviewer approval, or record external approval decisions only (Scopewright notes)? Is the Approver role used? May Admins approve? Self-approval ban with optional per-domain exception? | In-app approval; self-approval banned; Admin cannot approve by default | Y | FA-08, OQ-BR-06, RP-02–04 |
| Q-10 | *(Phase 9: default implemented, D-083)* **Export gate:** block until all approved (with audited override), or warn only (Emplay)? | Block + audited override | Y | FA-09 |
| Q-11 | **Revision handling:** spec revisions R0–R4 and addenda that supersede clauses — track per-clause changes and precedence? Labelling R0 vs Rev 0; per chapter or per package? | Flag changed sections on addendum upload | Y | OQ-RSBM-15, AI_WORKFLOW §4 |
| Q-12 | **Multilingual:** must Russian/Vietnamese/Korean sources be translated? Any non-English outputs? | Read/search multilingual; English outputs | Y-D / Y-R | OQ-BR-16, OQ-DES-10, OQ-RSBM-12 |
| Q-13 | **Drawings/scans:** extract content (I/O counts, interfaces) or keep as reference only? OCR/vision budget? | Reference + OCR; vision on demand | Y | OQ-RSBM-11, OQ-DES-09 |
| Q-14 | **Emplay sandbox:** can we get a test tenant to exercise create/extract/draft/approve/compliance/export without touching real data? | Rely on snapshots/bundle | SA | FA-03 |

## 3. Blocking before Phase 5–6 (Library, AI, Compliance)

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-15 | **Shared content:** which content may be SHARED across RSBM and DES (company profile, ISO certificates, T&Cs)? Who approves and who may edit shared items? Library Curator as capability or role? | Admin approves; curator capability | Y | OQ-BR-04, FA-13, RP-05, RP-06 |
| Q-16 | **Knowledge-bank curation:** DES bank is ~2,000 words of website text; RSBM bank is dominated by field-instrument/analyser/life-science docs. Provide proposal boilerplate masters, ProSafe-RS GS/safety manuals/SIL-TÜV/ISASecure/ISO certificates, reference lists, CVs; confirm the definitive DES product list (RMS, ODMS, D365 SCM?) | Index approved subset only | Y-R / Y-D | OQ-RSBM-05–07, OQ-DES-01, OQ-DES-11 |
| Q-17 | **Answer rules:** source precedence, discontinued products, CENTUM/ProSafe release baseline, regional entities | Latest approved doc wins; discontinued excluded | Y-R | OQ-RSBM-08 |
| Q-18 | **Compliance vocabulary:** default per domain — Yokogawa house codes (E/C/CC/V/A/N/NA) or customer format? Meaning of "CE" (OCP table)? Does "Noted"/"CC" count as compliant? Who verifies customer-facing rows? | House codes + mapping table; Reviewer verifies *(applied in Phase 6 as the default, D-059 / D-061 — please confirm)* | Y | FA-05, FA-06, OQ-BR-05, OQ-RSBM-03, OQ-DES-04 |
| Q-19 | **Evidence assets:** keep Emplay "Assets" = tender files and add per-requirement Evidence links (library items + attachments) with missing-evidence tracking? | Yes *(applied in Phase 6, D-058)* | SA / Y | FA-04, OQ-BR-17 |
| Q-20 | **Training/eval data:** win/loss/no-decision tags and final submitted revisions for every training tender; confirm train/test split (decks: 80/20; folders ≈ 67/33) | Use folder split; outcome "unknown" | Y | OQ-BR-14, OQ-RSBM-02, OQ-DES-02 |
| Q-21 | **Quality targets:** extraction recall, compliance agreement, the ">80% accuracy on TMS samples" target and how it is scored | Targets in AI_WORKFLOW §10 | Y | OQ-BR-07, OQ-DES-16 |
| Q-22 | **Workshop answers:** volumes, turnaround, man-days per complexity tier, reuse %, review issues, Go/No-Go owner (decks contain questions only) | Use deck KPI targets | Y | OQ-BR-02, OQ-RSBM-01, OQ-DES-14 |

## 4. Blocking before Phase 9 (Export)

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-23 | *(Phase 9 proceeds on the default, D-080; still open, see Q-56)* **Templates:** provide Word masters — RSBM A1.1/system descriptions/cover+ToC and standard exclusions; DES TLS (TMS) / AMB (Blending) masters or confirm "clone latest proposal" | Use fictionalised copies of Emplay's two Yokogawa templates | Y-R / Y-D | OQ-RSBM-05, OQ-DES-05 |
| Q-24 | *(Phase 9: DOCX + PDF and Excel fill-in-place implemented, D-085/D-086; packages see Q-59)* **Output packaging:** single DOCX vs per-chapter documents + PDF package; fill customer XLSX questionnaires/compliance sheets in place; branding | DOCX first; XLSX fill-in-place in Phase 9 | Y | OQ-RSBM-10 |
| Q-25 | *(Phase 9: prices never generated; commercial chapters kept as in the template, D-082)* **Commercial/pricing:** fully out, or checklist/boilerplate only? Priced vs unpriced versions; restricted RSBM commercial sections | Out of scope; restricted section flag supported | Y | FA-11, OQ-RSBM-09, OQ-DES-08, RP-09 |
| Q-26 | *(Phase 9: customer-facing document; comments and instructions stripped, D-082)* **DES intra-group flow:** generate the Yokogawa (YEA) → affiliate internal quote, the customer-facing document, or both? Strip internal notes/responsibility matrix how? | Customer-facing document; internal-note flag stripped at export | Y-D | FA-10, OQ-DES-06, OQ-DES-07 |
| Q-27 | **Engineering artefacts:** I/O summary, BOM, architecture diagram in pilot scope (RSBM A2–A4; late-Nov re-prioritisation of architecture diagram and Basis & Assumptions)? | Out of MVP; Basis & Assumptions via template section | Y-R / Y-D | OQ-RSBM-04 |

## 5. Later-phase scope decisions

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-28 | RFP Finder / Opportunity Finder + Tender Sources (decks list it; flagged off in Emplay reference) — pilot or later? Sources, logins, DES keywords | Later phase | Y | FA-02, OQ-BR-03, OQ-RSBM-13, OQ-DES-13 |
| Q-29 | Deal review / Go/No-Go criteria (DES draft criteria) | Later phase | Y-D | OQ-DES-17 |
| Q-30 | Anomaly / contradiction check across tender files | Later phase | SA | FA-02 |
| Q-31 | What do RFP Eval Instructions (criteria & pillars) drive in the MVP? (Emplay: "used to generate AI evaluation metrics… shared with Proposal Evaluation app" — not visible on any RFP screen) | Stored + used as drafting guidance only | SA / Y | FA-07 |
| Q-32 | Enterprise integrations (approval system, CRM, ERP, SharePoint) | None in MVP | Y-IT | OQ-BR-10 |
| Q-33 | **Resolved 3 Dec 2026 (user: "Admin and Manager only required", D-117):** analytics, Win-Loss and AI usage / cost are visible to Admin and Manager only; Team Members see no analytics and cannot download exports. Analytics visibility: may Managers see AI cost? may Team Members see analytics? download exports? | Managers yes; Team Members no | Y | RP-07, RP-08 |

## 6. Data handling and retention

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-34 | Retention: soft-deleted RFPs, deactivated users' data, audit events, AI usage logs | RFP 2 yrs after close; audit 3 yrs | Y-IT | RP-13 |
| Q-35 | CVs: consent and retention | Exclude until consent confirmed | Y | OQ-BR-08, OQ-DES-11 |
| Q-36 | `.msg` threads and competitor tender queries: retention, redaction, permitted use | Redact contacts; exclude competitor TQs from library | Y | OQ-BR-09, OQ-DES-12 |
| Q-37 | Harvested customer-portal content and scraper artefacts: may they be used or deleted? | Exclude | Y | OQ-BR-11 |
| Q-38 | Hidden spreadsheet sheets with other customers' projects (BAPCO compliance table): strip on ingest? | Strip hidden sheets + flag | Y-D | DES_REQUIREMENTS |
| Q-39 | `.msg` parsing library: approve a permissive alternative or an isolated converter service (GPL `extract-msg` rejected) | Isolated converter; legal review | SA | SCOPEWRIGHT §6 |

## 7. Housekeeping (StratAgile)

| ID | Item |
|---|---|
| H-01 | The Emplay reference credentials were pasted into the chat during discovery. Rotate that password. They were not stored in any file. |
| H-02 | An empty stray file `D:\tmpq.py` was created by a discovery helper script, and the safety check blocked deleting it. Please delete it manually. |
| H-03 | The Scopewright CI file is named `ci-wm.yys` and never runs. Inform the owner if that repository is still in use. |

## 8. Raised in Phase 3

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| ~~Q-40~~ | **Resolved 1 Dec 2026 (user):** cheaper models for simple tasks (Claude Haiku 5.5 for light, Claude Sonnet 5.5 for standard), Claude Opus 5.5 for critical tasks (summary, requirements extraction, compliance, drafting). Configurable per skill in the gateway. See D-040. | — | — | D-025, D-040 |
| Q-41 | **Data retention with Anthropic:** do Yokogawa's confidentiality rules require a Zero Data Retention agreement or a specific inference region (`inference_geo`) for tender text sent to the Anthropic API? | Standard Anthropic API terms; masking of e-mails/phones/IBANs in the gateway | Y-IT | D-021, D-026 |
| ~~Q-42~~ | **Resolved 1 Dec 2026 (user):** person names are **not** masked in reports or AI calls. The platform must keep a record of who entered each piece of data (author, time; audit trail). See D-037. | — | — | D-026, D-037 |

## 9. Raised in Phase 4

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-43 | *(Partly resolved 1 Dec 2026: one live extraction check allowed and passed — D-046. Full live use still waits for your confirmation.)* **Live AI go-ahead:** when testing is complete, confirm that the Docker stack may switch to `YRFP_GW_PROVIDER=anthropic`. The new requirements-extraction schema then needs one live check (D-038). | Mock only until you confirm (D-039) | Y / SA | D-039 |
| ~~Q-44~~ | **Resolved 1 Dec 2026 (user):** the section owner and the RFP owner may approve their own answer; contributors need someone else. See D-045. | — | — | D-043, D-045 |

## 10. Raised in Phase 5

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-45 | **Library curation rights:** should Managers keep `manage_library` (approve and curate library content in their domains), or should it be Admin + a dedicated "Library Curator" capability only (Phase 0 proposal)? | Managers keep it (current matrix); Admins can switch it off in Manage Users | Y | D-051, USER_ROLES §4.3 |
| Q-46 | **Live drafting check:** the drafting and auto-tag schemas have not been checked against the live Anthropic API (mock only, D-039). Allow one live draft + one live auto-tag call on fictional content? | *Resolved 2 Dec 2026: one live draft + one live tag call passed (D-054).* | Y / SA | D-038, D-039 |
| Q-47 | **Real library content:** which document sets (GS, brochures, certificates, past proposals) should be loaded first for each domain, and who curates them? | Start with a small approved set per proposal type *(2 Dec 2026: DES and RSBM training packs and knowledge banks loaded, only Yokogawa's own proposals / replies / knowledge banks approved — D-056; please confirm what else to approve and who curates)* | Y-R / Y-D | M12 |

## 11. Raised in Phase 6

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-48 | **Who may verify compliance statements?** The Phase 0 matrix gives Admins no verify right by default ("cfg N"); Managers, Team Members (as section reviewer) and Approvers may verify, never the person who set the code. Should Admins verify too, and is four-eyes always required (unlike answer approval, where owners may self-approve, D-045)? | As implemented; Admins can enable it in Manage Users | Y | D-059 |
| Q-49 | **Live compliance check:** the `assess-compliance` schema has not been checked against the live Anthropic API (mock only, D-039). Allow one live call on fictional content? | Mock only until you confirm | Y / SA | D-038, D-039 |
| Q-50 | **Noted / CC:** "N" and "CC" count as "comply with clarification" (not plain comply) in the matrix and deviation logic. Confirm, and should "N" ever appear on the deviation list? | As implemented (not on the deviation list) | Y | Q-18, OQ-BR-05 |

## 12. Raised in Phase 7

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-51 | ~~E-mail preferences~~ **Resolved 2 Dec 2026: yes** — per-user opt-out per kind and for reminders (no digest). | — | — | D-071 |
| Q-52 | ~~Due-date reminders~~ **Resolved 2 Dec 2026: yes** — daily scheduler, due soon (2 days) and overdue. | — | — | D-072 |
| Q-53 | ~~Production mail relay~~ **Resolved 2 Dec 2026: Mandrill** (HTTP API). Still needed at deployment: API key, verified sender domain (SPF/DKIM) and sender address. | — | Y-IT | D-073 |

## 13. Raised in Phase 8

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-54 | ~~**Chat answer quality on real tenders**~~ **Resolved 2 Dec 2026: yes — run done**: 30 questions on the TBBM TAS and Rompetrol tenders, Claude Sonnet 5.5, marking sheet `customer-data/q54/results.xlsx` (git-ignored). Engineer's first read: about 25 right, 3 partly, 2 wrong; all 4 questions the tenders do not answer were answered "not found". Your marking decides. the CI evaluation checks retrieval only (fictional tender, recall@3). Should we run the 30-question answer evaluation (AI_WORKFLOW §10) on two real DES tenders with live AI (cost about $1–2), with you marking answers right / wrong? | Yes, on two tenders you pick | Y | D-075 |
| Q-55 | **Chat privacy:** threads are private; nobody (not even Admin) can read others' chats unless `view_all_chat_threads` is switched on. Keep this default? | Keep | Y | D-077 |

## 14. Raised in Phase 9

| ID | Question | Proposed default | Owner | Refs |
|---|---|---|---|---|
| Q-56 | *(Partly answered 2 Dec 2026: templates now follow TLS-20-14-016 and AMB-15-13-018, D-091)* **Real Word masters** (Q-23 is still open): please provide the current DES TLS (TMS) and AMB (Blending) masters and the RSBM A1.1 / chapter masters, so the fidelity tests can run on them (fictionalised copies are enough). Phase 9 uses three fictional masters modelled on the training-pack proposals. | One master per proposal type | Y-R / Y-D | D-080, Q-23 |
| Q-57 | ~~**AI-written chapters**~~ **Resolved 2 Dec 2026:** AI writes chapters from approved answers, training proposals and the content library (D-092). Original question: **AI-written chapters in customer documents:** chapters marked "write from answers" (e.g. Executive Summary, Scope of Supply) are written by AI from approved answers only, and the bid team reviews the document before sending it. Keep this, or allow only human text in exports? | Keep (the template manager decides per chapter) | Y | D-084 |
| Q-58 | **PDF rendition:** the PDF is produced with LibreOffice; fonts and line breaks can differ slightly from Word. Acceptable for the pilot, or must the PDF come from Word (for example a Microsoft 365 conversion service)? | Acceptable for the pilot; final PDFs saved from Word | Y-IT | D-086 |
| Q-59 | **Per-chapter packages** (RSBM: one document + PDF per chapter, zipped) and **priced / unpriced variants** (Q-24, Q-25) are not built in Phase 9. Needed for the pilot? | Later; one document per export | Y-R | Q-24, Q-25 |
