# Phase 13 plan: RSBM proposal sets (Control and Safety System), proposed and awaiting approval

Branch: `phase/13-rsbm-proposal-set` (from `main` f4e3876). Status: **plan only, no code written yet.**

> This plan and any code that follows from it are unverified drafts. The engineering team stays accountable for code review, static analysis (SAST) and sandbox testing before anything is merged to staging or production.

Phase 12 plan §6 gave the outline. This plan turns it into work packages, and adds the "learn from past bids" work the user suggested.

## 1. Inputs studied

### 1.1 RSBM RFQ Evaluation Checklist (pilot acceptance test)

`Docs\RSBM RFQ Evaluation Checklist.xlsx`, one sheet, **90 questions in 9 groups**:

| Group | Items | "By who" | Pilot mapping given in the sheet |
|---|---|---|---|
| Project Information (PI) | 9 | TSK 2, NTA 7 | A1.1 Proposal Basis & Assumptions |
| General Scope of Supply (GS) | 17 | TSK 10, NTA 7 | A1.1 (scope) |
| DCS / PAS / BPCS (DCS) | 20 | TSK 11, NTA 9 | A1.1 + A3 Proposed DCS (I/O summary, BOM) |
| Safety Instrumented System (SIS) | 15 | TSK 9, NTA 6 | A1.1 + A4 Proposed SIS (I/O summary, BOM) |
| Cybersecurity (CY) | 16 | NTA | Scope pick-up only (passed to the cybersecurity team) |
| Level 3 solution packages (L3) | 7 | NTA | Scope pick-up only (A5 solution packages) |
| Documentation (DOC) | 2 | NTA | A1.1 |
| Site Services (SS) | 2 | NTA | Scope pick-up only (A6 / commercial) |
| Training Services (TR) | 2 | NTA | Scope pick-up only (training) |

- The scoring columns are G–K: Status, Score, AI answer / extract, Source cited (doc, page/clause) and Reviewer notes.
- Status is a dropdown with the values Correct, Partial, Missed, Wrong and N/A. Score is a formula: Correct = 1, Partial = 0.5, Missed or Wrong = 0, N/A = blank.
- "By who" has two values. TSK covers 32 short factual questions and NTA covers 58 summary questions. We read these as two reviewers' question sets (to confirm, Q-73).

### 1.2 RSBM templates (`Docs\Templates& Technical specification…`)

| File | What it fixes |
|---|---|
| `01_Proposal cover page with Table of Contents_R0_…docx` | **Package cover and master contents page.** The cover carries Customer, Project, Customer RFQ number, Proposal number, Date and Revision. The contents table has the columns *Chapter, Document Title, Revision, Submission Date* and is grouped into **A Technical / B Commercial / C Appendices**. There are two example sets: a small one (A1.1, A2.1, A3.1–A3.2 DCS, A4.1–A4.2 ESD, A5.1 Training, A6.1 Lifecycle, B1–B3, C1–C2) and a large ICSS one (A1.2 Deviation List, A3.1–A3.6 PCS, A4.1–A4.4 SIS, A5.1–A5.4 solution packages incl. cybersecurity and OTS, A6.1 PEP, A7.1 Training, A8 Others, B1–B5). The file also holds 20 section cover pages (Chapter, Document Title, RFQ no., Proposal no., Date, Revision) and a running header table. |
| `Ax.x_Words template_empty document_R0_…docx` | **Chapter shell:** chapter cover, contents, *Revision History* ("Summary of Revision / Changes" with a bullet list per Rev; a table of Rev, Date, Prepared by and Issued by), an *Instructions* section that is deleted before issue, and "End of This Chapter". Red text on cyan highlight is deleted; yellow highlight means "review and edit". |
| `A1.1_Proposal Basis & Assumptions_R0_2025-10-03.docx` | **A1.1 master, 36 numbered sections and 45 tables.** They cover: references, scope (base and optional), exclusions (equipment, cables, services, site works), installation environment, CI server, CENTUM VP DCS (scan time, I/O count and segregation, spares, redundancy, FIO/N-IO, FF), ProSafe-RS ESD/FGS (availability and pipe-to-pipe calculations), ProSafe-RS notes, functional safety management, Stardom/FA-M3 PLC, GM10, sub-system communication, cabinets, cables, control room, GPS, AMS (PRM), virtualisation, AD, anti-virus, endpoint security, cyber, historian, alarm management, MS Office, language, graphics and reports, documentation, FAT, IFAT, training and site services. This is newer and longer than the 25-section skeleton in `RSBM_REQUIREMENTS.md` §6.2. |
| `Ax.x_Table of Compliance_R0_…docx` | **Table of Compliance chapter.** It has a legend and one table per customer document, with a header of Document No., Rev and Dated. The columns are *Clause No., Enhancement, Complies, Alternatives, Noted, Exception, Comments / Clarifications*. **Exception** is in this template but not in the platform's RSBM vocabulary (C/N/E/A/V), see Q-70. |
| `Ax.x_Deviation List_R0_…xlsx` | **Deviation List.** Header: Project, Customer, Quotation no., Revision. Columns: S.N., Date, Document No., Section / Clause No., Project Requirement, Deviation. |
| `Project Name_TCR_001_…xlsx` | **TCR register** (sheet `TCR01_Internal`). Header: Project, Customer, Customer ref, Yokogawa ref, Issue date, Rev, TCR no. Columns: Item, Date, From, To, Doc. Ref. / Clause / Description, Clarifications, Status. Query and reply rows alternate, and each row is Open or Closed. |
| `GS32P01A01-00EN_053.pdf`, `GS32P51A01-00EN_019.pdf`, `GS33H01A00-00EN_017.pdf` | **Contents GS** (index documents) for ProSafe-RS, ProSafe-RS Lite and CENTUM VP R7. Each lists the GS numbers and model codes in its family, which makes them the entry point for citing the right GS. |
| `GS List.xlsx` | **GS register.** 10 product sheets (Exaquantum, Exaopc, Virtualisation, CI server, Dual redundant, Global PC, Switch, Security, PRM, VTS) and one empty sheet, about 160 rows. Each row gives document name, GS number, product/model, version and published date. |

### 1.3 Technical library material

- `Docs\DCS Resources only (2nd Nov) YEA website…` holds 364 files, 176 of them PDF. The content is customer-portal CENTUM GS and brochures, public-site CENTUM/DCS resources, a marketing demo selection, **scraper scripts, logs and an archive folder**.
- It matches the "DCS Resources" set inside `Docs\RSBM\Knowledge bank RSBM`, which Phase 0 analysed (RSBM_REQUIREMENTS §3).
- **Gaps found in Phase 0 are still open:** ProSafe-RS safety manuals, SIL/TÜV certificates, approved boilerplate, the exclusions list and the reference list (OQ-RSBM-05/07).
- The wider scope is the whole Control and Safety System range: DCS (CENTUM VP), SIS (ProSafe-RS, ProSafe-RS Lite) and other OpreX products (Exaquantum, Exaopc, PRM, virtualisation, CI server, security). The public page is read only after the user agrees (Q-67).

### 1.4 Past RSBM bids (`Docs\RSBM\Training Doc RSBM`, 15 projects)

Most submissions are PDF chapter files named `<Chapter> <Title>_R<n>`. Native Word survives only for GOE Sakarya. Folders follow `1_RFQ`, `2_TCR`, `4_Vendor` and `R0…Rn/Submission`.

| Candidate | Why it matters |
|---|---|
| **Advario Sprout (Rotary)** | The most complete pair. RFQ specs: automation, BPCS, safety control system and Vol 3.31. Full R0 technical set: contents, A1.1, **A1.2 Table of Compliance**, A2.1, A3.1–A3.3 I/O summaries, A4.2–A4.4 BOMs. Plus a TCR. Phase 0 already deep-dived it. **Proposed reference bid (Q-66).** |
| Kuraray KAP (SIS) | Shows **per-chapter revision**: the R3 contents page lists A3.1 at R2 while other chapters move on. It also has the client's I/O table as xlsx. This is the revision-control test case. |
| SPCIM HELM, Meranti OCGT | Test-pack bids with RFQ, A1.1/A3/A4 and a customer clarification sheet. **Proposed hold-out bid** for the regenerate-and-score test. |
| ADNOC Landing, MODEC, Long Son, Shell LNG | Larger ICSS bids (TCR rounds, customer comments, customer deviation templates, very large specs). These are kept for later rounds, not the first acceptance test. |

The DES BAPCO pack (`Docs\DES\Training Pack DES\TMS - Training`) is the second "past pair" for the learning work. The tender, its final proposal and its compliance workbook are already studied in Phase 12.

### 1.5 Platform today (from `main`)

| Already there (reuse) | Missing for RSBM |
|---|---|
| `outline/` engine: a catalogue per proposal type (`CATALOGS`, `PROPOSAL_TYPE_CATALOG`), included sections and the reasons for them, order and buyer chapters, cross-reference table, owners by role, a renderer with internal and customer variants, a leak check, the never-generate guard, the compliance workbook and figure reuse with review gate (D-118–D-122, D-127) | A catalogue for RSBM: `PROPOSAL_TYPE_CATALOG` only knows DES-TMS |
| Proposal type RSBM, domain RSBM, vocabulary "YEA Table of Compliance (RSBM)" (C/N/E/A/V), the RSBM A1.1 sample export template (Phase 9) | **Several files per proposal.** The renderer writes one DOCX |
| Library: bulk folder ingest, proposal-type tagging, figures from Word files | **Revisions per chapter**, change detection, partial reissue, contents page |
| Extraction (Opus) with master-code tagging, compliance assessment (Opus), drafting (Haiku) | Checklist answering with sources, and storing those answers as **bid facts** |
| Export history, regenerate, publish to library | I/O summary and BOM chapters, the TCR register, the Deviation List in the RSBM format |
| | A **GS register** (latest version per GS), product/release awareness |
| | **Past tender and proposal pairs**, clause-to-answer precedents, and the regenerate-and-score run |

## 2. Proposed work packages

### WP1. RSBM chapter catalogue (extends `outline/catalog.py`)

- **New seed catalogue `outline/catalog/rsbm_v1.json`,** with `PROPOSAL_TYPE_CATALOG["RSBM"] = "rsbm"`. The catalogue gains one new level, **chapter**, which is one issued file. Sections sit under chapters, as before.
  - **Chapter fields:** code (A1.1 …), title, part (A, B or C), file kind (docx, xlsx or attached PDF), template asset, include rule and default owner role.
- **Default chapter set.** This is the large ICSS set from the contents template. It is pruned by rules:

  | Chapters | Rule |
  |---|---|
  | Contents, A1.1 | Always |
  | A1.2 | Table of Compliance, or Deviation List when the tender asks for deviations only |
  | A2.x | Always |
  | A3.x (DCS) | If GS-01 = yes |
  | A4.x (SIS) | If GS-02 = yes |
  | A5.x | One chapter per L3 package and cybersecurity that the checklist found |
  | A6 Project Execution, A7 Training | Present |
  | B1–B5 | Placeholders only (commercial is out of pilot) |
  | C | One appendix per cited GS |

- **A1.1 section catalogue.** The 36 sections of the A1.1 master, each with an include rule tied to checklist facts. For example:
  - ProSafe-RS sections 10–12 only if SIS;
  - Stardom/FA-M3 only if GS-03 (PLC);
  - virtualisation (22) only if GS-17;
  - AMS (21) only if GS-04;
  - historian (27) only if GS-05 or L3-01;
  - GPS (20) only if GS-09.
- **Master codes for RSBM.** The 21-category requirement taxonomy (RSBM_REQUIREMENTS §8) becomes the RSBM code legend. Tagging rides on the existing extraction call (D-119), and unknown codes are held as U1.
- **Template assets.** The client's RSBM templates are committed under `outline/assets/rsbm/`, as D-118 did for DES-TMS (confirm, Q-72). A builder script, `scripts/build_rsbm_catalog.py`, reads them from `Docs\…` (read-only) and writes the JSON.

### WP2. RFQ evaluation: checklist answers become bid facts

- **New table `rfq_facts`** (migration 0014, additive). One row per checklist item per RFP:
  - the answer, with a type (yes/no, number, percent, list, text or "not stated");
  - the cited source (file, page, clause), with confidence and status (AI, confirmed or edited);
  - who confirmed it.
- **The checklist itself is seed data.** `rsbm_checklist_v1.json` holds the 90 items with Ref, group, question, "by who", answer type and the chapters or sections each item feeds.
- **New skill `evaluate-rfq-checklist`.** It runs per group over the tender's extracted clauses and summary, plus retrieval over pages. It answers only from the tender and must cite; a question with no answer in the tender is "Not stated", never a guess. Model: Opus, like extraction (confirm with the cost, Q-68).
- **A new "RFQ evaluation" panel** on the RFP lets the bid team see, edit and confirm each answer and open its source. Every edit is audited.
- **Facts drive the bid:**
  - the chapter and section include rules (WP1);
  - A1.1 values: spare %, CPU loading, area classification, warranty, SIL, documentation;
  - the I/O summary (WP4);
  - a **scope pick-up list** for the CY, L3, SS and TR groups, assigned to the cybersecurity or solution team owner through the Phase 7 assignments.
- **Export to the client's checklist file.** The run fills column I (AI answer) and column J (source) of the client's own workbook. G (Status) and H (Score) stay for the reviewer, so the client's own sheet is the measurement (§4).

### WP3. Proposal set, chapter revisions and partial reissue

- **New tables** (migration 0014):
  - `proposal_sets`: one per RFP. Proposal number, customer RFQ number, set revision.
  - `set_chapters`: chapter code, title, order, included, origin (standard or customer), current revision, revision date and the content hash of the last issue.
  - `chapter_issues`: chapter, revision, date, hash, file, summary of changes, issued by.
- **Issue revision R_n** (permission: export). The steps:
  1. Every included chapter is rendered.
  2. A **content hash** is taken from the chapter's document model: its text, tables and figure hashes, without timestamps or the revision fields themselves.
  3. Each chapter whose hash changed gets the next revision and today's date. The revision history also gets a "Summary of Revision / Changes" entry. Haiku drafts it from the difference between the two versions; the team edits it before issue.
  4. Each unchanged chapter keeps its revision and date, and **is not reissued**.
  5. The **contents page is always reissued**, carrying every chapter's own revision and date (the Kuraray pattern).
- **Files** are named `<Chapter> <Title>_R<n>.docx/.xlsx`, as the past bids do.
- **Downloads:**
  - "changed chapters + contents" as a zip;
  - "full set" as a zip;
  - each file on its own;
  - PDF optional (D-123).
- **First issue** is R0 for everything. Whether the label is "R0" or "Rev 0" is settled in Q-71.
- **Customer-prescribed structure.** When the RFQ prescribes its own order or chapter list (the A1.1 code, as in Phase 12), the AI proposes a chapter order and codes from that clause. The bid team confirms it, and a cross-reference table goes in the contents page (D-122 at chapter level). Otherwise the standard set is used.
- **Internal draft and customer files** are made per chapter, reusing the Phase 12 variants and the leak check. Instructions sections, red/cyan text and yellow review highlights are removed in the customer files.

### WP4. Chapter builders (extends `outline/render.py` and `outline/workbook.py`)

| Chapter | How it is built |
|---|---|
| Contents and cover | Built from the contents template. The table rows come from `set_chapters`, and the cover and header fields come from the proposal set. |
| A1.1 Basis and Assumptions | Built from the A1.1 master: sections are pruned by WP1 rules, the standard text is kept, and project values come from facts. In the internal file each value has a source note; an unknown value is a yellow "to confirm". AI drafting (Haiku) is used only for scope, exclusions and references, from facts plus library plus precedents (WP6). The never-generate guard is kept: prices, names, quantities and design figures that are not in the facts are not written. |
| A1.2 Table of Compliance | Built from the compliance rows in the RSBM vocabulary, as **one table per customer document** with that document's number, revision and date. Headings are kept. |
| A1.2 Deviation List | Built in xlsx from the V/A rows (and Exception rows, if Q-70 adds it). "No deviations" when there are none. |
| TCR register | Built in xlsx from requirements marked "clarification needed" and from fact conflicts (for example, spare % differing between spec and BOQ, RSBM-008). Every item starts Open. |
| A2.1 System Architecture | Reuses Phase 12 figure selection, OCR name flags and the review gate. Engineering can upload its own drawing (PDF or image). |
| A3.x / A4.x I/O Summary | **From the customer's I/O list** (xlsx) when one is supplied. The bid team maps columns once; the sums by system, I/O type, redundancy, IS/non-IS and location are deterministic code, and the installed spare % comes from facts. Without an I/O list, the table format is produced with the counts the facts give, and the rest is left blank. |
| A3.x / A4.x Bill of Materials | **Format plus suggested model families** from the GS register (CENTUM VP, ProSafe-RS, ProSafe-RS Lite), each with its GS number. Quantities and final model codes are engineering fields: left blank and never generated (scope confirmed in Q-69). |
| A5–A7 | Standard text per chapter from the library, drafted with Haiku per section. |
| B1–B5 | Title and cover only, marked "commercial, prepared outside the platform". |
| C appendices | The cited GS documents from the library, attached as PDF. |

### WP5. Technical sources: Control and Safety System library and GS register

- **Bulk-ingest** the GS PDFs, templates and the DCS folder into the RSBM library through the existing library ingest (Phase 5), from a copy in git-ignored `customer-data/`:
  - remove duplicates by content hash;
  - **skip** the scraper scripts, logs, `XX_archive` and the browser cache;
  - tag the marketing demo set as "reference only" (RSBM_REQUIREMENTS §3.3).
- **Product tags** cover the whole Control and Safety System: CENTUM VP (DCS), ProSafe-RS / ProSafe-RS Lite (SIS), Stardom / FA-M3 (PLC), Exaquantum, Exaopc, PRM, virtualisation, CI server and security. Each tag carries a release where known, such as CENTUM VP R7.
- **New table `gs_register`** (migration 0014), loaded from `GS List.xlsx` and the three contents GS. It holds the GS number, title, product, model, version and published date.
  - Retrieval prefers the current version and flags a library GS older than the register.
  - Drafting and BOM suggestions cite GS numbers only from the register (RSBM-016).
- **Public Yokogawa pages.** Only after the user's go-ahead (Q-67): the Control and Safety System pages are read in the built-in browser. The product list and short descriptions are stored as a "public reference" library item. There is no crawling past those pages.

### WP6. Learn from past bids (no training; Claude through the gateway only, D-114)

1. **Past-bid import.** A script and an Admin upload register one past bid: the tender files, the submitted chapter files (latest revision), and the compliance, deviation and TCR files.
   - It becomes an archived "reference bid" RFP in its domain.
   - Vendor quotes, prices and `.msg` vendor mail are excluded (RSBM-020).
   - Files come from git-ignored `customer-data/` locally and are uploaded on staging.
2. **Clause-to-answer alignment.**
   - The tender is extracted as usual (Opus, one-time cost).
   - The submitted compliance answers are parsed from the A1.2 table or the customer workbook. Each answer has a clause number, a code and a remark.
   - Answers are joined to tender clauses by document number and clause number. Rows that do not match exactly are matched by text similarity, and any unmatched rows are listed.
   - The result is the **answer precedents**: clause text, code, remark, chapter/section used and bid. Customer and site names are masked (BR-036).
3. **Worked examples when drafting.** For compliance remarks and for the A1.1 sections, the **closest 3–5 precedents** from other bids are put into the Haiku/Opus prompt as examples. Closeness is measured by clause embedding, proposal type and product. Each draft notes internally which precedents it used.
4. **Regenerate and score (backtest).** The past tender is run as a new RFP, **without its own precedents** (leave-one-out). The scores:
   - **Checklist score:** the reviewer grades the AI answers against what the submitted A1.1 and I/O chapters say.
   - **Chapter set match:** our contents page against the submitted contents page.
   - **A1.1 section set match:** which sections were kept or pruned, compared with the submission.
   - **Compliance code agreement:** our code against the submitted code, per clause.
   - All four are written to a backtest report (XLSX, with the checklist columns filled).
5. **DES too.** The BAPCO pair (tender, final proposal, compliance workbook) is imported the same way, so DES-TMS drafting also gets precedents. The Phase 12 outline acceptance stays as it is.

### WP7. Acceptance runs

The runs use the reference bid (Q-66). Locally they use git-ignored fixtures; on staging they run once the user approves the cost (Q-68).

**Acceptance criteria** (targets to confirm, Q-73)
- **Checklist:** every one of the 90 items has an answer or "Not stated", with a source for every answer.
  - Score at least 85% over applicable items, and at least 90% on the TSK items.
  - No "Wrong" on the scope-defining items GS-01, GS-02, GS-03 and SIS-01.
- **Chapter set:** the contents page matches the submitted chapter list (code and title), allowing for chapters the platform leaves as placeholders (B).
- **Revision test:** after R0, one A1.1 fact is changed and R1 is issued. **Only A1.1 and the contents page are reissued.** A1.1 shows R1 with a change summary, and every other chapter keeps R0 and its date.
- **Customer files:** contain no internal content (leak check per file).
- **Backtest report:** produced for the reference bid and the hold-out bid.

### WP8. Tests, docs, report

- **Backend:** catalogue and rules (tables driven by fictional facts), checklist seed and fact API (permissions, audit, IDOR sweep), content hash stability and partial reissue, file naming, I/O summary sums, the GS register, precedent alignment, the leave-one-out filter, the leak check per chapter, and migration 0014 up and down.
- **Gateway:** `evaluate-rfq-checklist` and `summarise-chapter-changes`, with mocks and fixtures.
- **Web:** RFQ evaluation panel, Proposal set tab (chapters, revisions, issue, downloads) and I/O list mapping. Vitest covers these, plus `rsbm-set.spec.ts`, which runs mock and live.
- **Suites run one at a time:** backend, gateway, web, live E2E, then mock E2E. All test data is fictional.
- **Docs:** D-128 onwards, `RSBM_REQUIREMENTS.md` (answered OQs), RUNBOOKS (catalogue build, past-bid import), roadmap row and `PHASE_13_REPORT.md`.

**Effort:** about 3–4 weeks. Order: WP1 → WP2 → WP3 → WP4 (contents, A1.1, A1.2 first) → WP5 → WP6 → WP7 → WP8. WP5 ingestion can start in parallel with WP1.

## 3. Checklist item map: how the platform meets and measures each item

**Every item** is answered by `evaluate-rfq-checklist`. It is stored in `rfq_facts` with a source, confirmed in the RFQ evaluation panel, and measured by the reviewer's Status/Score in the client's sheet. The columns below show where each answer **goes** and what it **switches**.

| Ref | Answer type | Feeds / switches |
|---|---|---|
| PI-01, PI-02, PI-04 | text | Cover, header and contents page fields (customer, project); A1.1 §3 Introduction |
| PI-03 | text (company, address, contact) | A1.1 §3, cover "Proposal for". The contact is shown internally only; personal data is not exported to customer files unless the field is confirmed. |
| PI-05 | text | A1.1 §7 Installation Environment; feeds SS-02 |
| PI-06 to PI-09 | text / list | A1.1 §3 Introduction (owner, main contractor, operator, awarded parties) |
| GS-01 | yes/no | **Switches A3 (DCS) chapters** and A1.1 §9 |
| GS-02 | yes/no | **Switches A4 (SIS) chapters** and A1.1 §§10–12 |
| GS-03 | yes/no | Switches A1.1 §§13–15 (Stardom, FA-M3, GM10) |
| GS-04 | yes/no | Switches A1.1 §21 AMS (PRM) |
| GS-05 | yes/no | Switches A1.1 §27 Historian; A5 package |
| GS-06 | text | A1.1 §7.1 Area Classification; I/O summary IS/non-IS |
| GS-07 | yes/no | A1.1 §19.2 Furniture; A3 consoles/furniture BOM chapter |
| GS-08 | yes/no | A1.1 §17.8 Power Distribution Board |
| GS-09 | yes/no | A1.1 §20 GPS Time Synchronisation |
| GS-10 | text (period) | A1.1 scope note; B placeholder note for commercial |
| GS-11, GS-12 | list | A1.1 §5.1 Base Offer and §5.2 Optional Offers; optional chapters (e.g. A3.3 "Optional") |
| GS-13 | list by Purdue level | A1.1 §5 and A2.1 architecture checklist (L2, L3, L3.5, L4) |
| GS-14 | list (brand → purpose) | A1.1 §16 Sub-system Communication / §5; TCR candidate when it conflicts with Yokogawa supply |
| GS-15 | choice | A1.1 §3; brownfield/revamp adds a migration note for the bid team |
| GS-16 | yes/no + list | Internal note to the bid team (AVL compliance) |
| GS-17 | yes/no + purpose | Switches A1.1 §22 Virtualisation |
| DCS-01 | percent | A1.1 §9.1 CPU Scan Time / loading statement |
| DCS-02 | yes/no | A1.1 §9.4 Redundancy; I/O summary redundancy column |
| DCS-03 to DCS-05 | percent | A1.1 §9.3 System Spares; I/O summary spare rows; BOM sizing note |
| DCS-06 | yes/no + base/option | A1.1 §9.3; spares BOM chapter in base or optional |
| DCS-07, DCS-08 | yes/no + qty | A1.1 §9.7 I/O Signal Related Components; BOM lines (quantity is an engineering field) |
| DCS-09, DCS-13 | list (sub-system, protocol, layer, location, soft tags) | A1.1 §16 Sub-system Communication table |
| DCS-10, DCS-11 | number | A1.1 §31 Process Graphics & Reports Configuration |
| DCS-12 | list | A1.1 §§9.5–9.6 I/O modules (FIO/N-IO) with GS citation |
| DCS-14 | text | A1.1 §5 scope; A2.1 checklist |
| DCS-15 | list | A1.1 §16; A2.1 L3/L4 interfaces |
| DCS-16 | list (HART, FF, Profibus …) | A1.1 §9.8 Foundation Fieldbus / I/O selection |
| DCS-17 to DCS-19 | number + location | A1.1 §19.1 Workstations/Servers; BOM station lines; area classification per location |
| DCS-20 | text | A1.1 §9.2 I/O Count & Segregation |
| SIS-01 | SIL level | A1.1 §11.3 SIL Classification. A SIL claim needs a certificate in the library (RSBM-015); otherwise it is flagged. |
| SIS-02 | percent | A1.1 §10.1 |
| SIS-03 | yes/no | A1.1 §10.4; I/O summary (SIS) |
| SIS-04 to SIS-06 | percent | A1.1 §10.3 System Spares |
| SIS-07 | yes/no + base/option | A1.1 §10.3; spares BOM |
| SIS-08, SIS-09 | yes/no + qty | A1.1 §10.7 |
| SIS-10 | yes/no + count | A1.1 §10.10 Pipe-to-pipe Reliability Calculation (kept or pruned) |
| SIS-11 | list | A1.1 §10.6 I/O selection |
| SIS-12 | list (ESD, PSD, FGS …) | A4 chapter titles per SIS type; A1.1 §10 heading |
| SIS-13 | table (type × location) | A4.1 I/O Summary (SIS) |
| SIS-14 | text | A1.1 §10.2 |
| SIS-15 | yes/no + text | A1.1 §10.7; TCR candidate (relay SIL conflict, RSBM-008) |
| CY-01 to CY-16 | yes/no / summary | **Scope pick-up list** assigned to the cybersecurity owner. Switches A5.x "Cybersecurity Proposal" placeholder and A1.1 §§23–26 (AD, anti-virus, endpoint, cyber). |
| L3-01 to L3-07 | yes/no / summary | Scope pick-up list for the solution team; one A5.x chapter per package found (historian, alarm rationalisation, AAM, APC, OTS, MPA, TAS) |
| DOC-01, DOC-02 | yes/no, list | A1.1 §32 Documentation |
| SS-01, SS-02 | yes/no, location | A1.1 §36 Site Services; B placeholder note (lump sum is commercial) |
| TR-01, TR-02 | summary, yes/no | A1.1 §35 Training; A7.1 Training Description; B note |

**Measurement.**
- Each acceptance or backtest run exports the client's checklist with columns I and J filled. The reviewer sets G (Status), and the sheet's own formula gives H (Score).
- The platform reads the graded file back (upload) and reports the score by group and by TSK/NTA. It also lists "Missed" and "Wrong" items so they can be fixed and checked again.

## 4. Out of scope for Phase 13

- Pricing, rates and the commercial chapters' content: B1–B5 are placeholders only.
- Automatic BOM quantities and final model codes, which stay engineering fields (unless Q-69 says otherwise).
- Model training or fine-tuning. Learning is retrieval of precedents only (D-114).
- Generating architecture diagrams. Reuse and upload only (D-121).
- Customer TQ rounds and the customer-comment correction memory (RSBM-005, RSBM-012), which are a later phase.
- Filling a customer's own compliance workbook in place (RSBM-002), unless it is a hold-out bid's format.

## 5. Questions for the user (needed before or during coding)

- **Q-66 Reference bid.** Which past RSBM tender is the reference, as BAPCO was for DES? The proposal is **Advario Sprout** (full RFQ spec set plus the complete R0 technical chapters, Table of Compliance and TCR). **SPCIM HELM** or **Meranti OCGT** would be the hold-out for the regenerate-and-score test. Kuraray would be used for the revision test (fixtures only).
- **Q-67 Public pages.** May I read the public page `yokogawa.com/solutions/products-and-services/control/control-and-safety-system/` and its direct product sub-pages in the built-in browser? The product list and short descriptions would be stored as a "public reference" library item.
- **Q-68 Cost of live checks.** Estimates in Anthropic credit:
  - **Advario reference run on staging**: Opus extraction and checklist, plus Haiku drafting and one issue, about **US$6–12**.
  - **Each extra past bid for the learning work**: about US$4–10 (mostly the one-time Opus extraction).
  - **Hold-out backtest**: about US$5–10.
  - **The proposed first round** (Advario + hold-out + BAPCO precedents) is about **US$20–35** in total.
  - Should these run on staging, the laptop only, or with a cap?
- **Q-69 I/O and BOM scope.** The proposal is that the I/O summary is computed from the customer's I/O list, and the BOM is produced as a format with GS-cited model families, while quantities and final model codes are left to engineering. Is that the pilot scope (OQ-RSBM-04)?
- **Q-70 Compliance codes.** The RSBM Table of Compliance template has an **Exception** column. The platform's RSBM vocabulary is C/N/E/A/V, and the template has no Variation column. Should we follow the template (E, C, A, N, Exception), and where do V rows go: Exception, or the Deviation List?
- **Q-71 Revision rules.**
  - Should labels read "R0, R1…" (file names) and "Revision: 0" (cover), as in the templates?
  - Does the contents page take the set's revision while each chapter keeps its own?
  - Does a re-issue with no content change, such as a date-only resubmission, count as a revision?
- **Q-72 Templates in git.** May the client's RSBM templates (cover/contents, chapter shell, A1.1, Table of Compliance, Deviation List, TCR) be committed as package assets, as D-118 did for DES-TMS, so the server receives them through CI/CD? Tender files and past bids would stay in `customer-data/`.
- **Q-73 Checklist targets.**
  - Are TSK and NTA two reviewers' question sets?
  - Are the targets right: at least 85% overall, at least 90% on TSK, and no "Wrong" on GS-01, GS-02, GS-03 and SIS-01?
  - Who grades the run: the RSBM team or the project lead?
