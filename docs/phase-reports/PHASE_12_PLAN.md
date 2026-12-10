# Phase 12 plan: DES-TMS proposals on the Master Proposal TOC (proposed, awaiting approval)

Branch: `phase/12-master-toc-proposals` (from `main` f48d0ad). Status: **plan only, no code written yet.**

> This plan and any code that follows from it are unverified drafts. The engineer stays accountable for code review, static analysis (SAST) and sandbox testing before anything is merged to staging or production.

## 1. Inputs studied

| Input | What it gives us |
|---|---|
| Master Proposal TOC (final, 7 Dec 2026) | 73 entries. 50 are **Core** and 23 are **Conditional**, each conditional one with a trigger code. Each entry also has master codes, an owner role, a content source and evidence. The doc adds ten platform rules, a trigger matrix for T01–T14 and about 110 master codes (A–H, R, X, U). |
| Proposal Template (final) | The full internal draft. It has grey guidance boxes, "AI draft" instructions, purple engineering boxes, amber review notes, yellow "how to fill" rows and standard text tagged `[standard · n/12]`. It also fixes every section's table format (columns). |
| Proposal Template (customer view) | The same structure with all guidance, codes, notes and legends removed. Placeholders and tables stay. |
| Compliance Table Template | Sheets: Read me, Summary (deviations-allowed flag, counts per code, Unanswered, deviation flag), `Compliance - Doc 1` (one sheet per tender document) and Deviation List. A Doc sheet has Paragraph, Requirement (verbatim), tick columns E/C/CC/V/A/N/na, buyer-facing Clarification, Proposal ref, Check, then INTERNAL Master ID / Owner / Internal note, which are deleted before issue. The workbook sets 8 rules. |
| BAPCO pack (T01) | See the BAPCO findings below. |

### BAPCO findings that shape the design

- The BAPCO DOCX is an internal budgetary quote from YEA to YMA (prices are "Cost to YMA" and section 2.4 is "Internal Use Only"). We use it as the **structure and content base**, not for its commercial framing.
- Its own outline maps onto the master TOC: chapters 1–6 map to master 1–6 and chapter 7 to App. A.
- Master sections it lacks are 1.4 answer, 2.4.x, 2.5–2.8, 4.6, 5.4, 7, 8.2–8.4, 9 and App. B–D. The new template fills these.
- **The tender forbids deviations and assumptions.** FILE NO.2 App. A, Mandatory 1.2 says so. So 2.9 is removed and V/A must be zero. The one exception is cyber deviations under 5.23.5, which go to buyer review.
- Mandatory criteria M1.1 (OEM/licensor) and M1.3 (GCC office) feed 1.4 Mode A. Weighted criterion 2.1.3 asks for CVs in the buyer's App. C form, which feeds 8.2/8.3 and App. B.
- FILE NO.1 clause IDs are decimal with a trailing dot (`5.23.6.`). The body numbering, not the index page, is authoritative. Sub-items are kept as `5.10/3` and `5.23.7(b)`.
- The architecture is one PNG in 2.1, `word/media/image3.png`, with Purdue levels L4/L3.5/L3/L2. It carries site-area labels from the earlier customer ("TTLR & BDTL"). These are raster pixels and cannot be edited.
- The compliance workbook shows 205 BAPCO rows: C 152, N 15, CC 1, V 1, 36 uncoded. A further 45 stale rows come from another project (they hold the 2nd V), and seven hidden sheets belong to other customers. These are exactly the failures the new template's checks must catch.

### Platform today (gaps)

- Requirements have no master-code field. The only taxonomy is `section_type`.
- Answers land in a single "responses" chapter of an export template. There is no per-RFP proposal outline and no per-chapter owner.
- There is no internal/customer DOCX variant and no guidance-box rendering.
- The compliance XLSX is a single sheet, with no Summary sheet and no per-document sheets. Nothing records "tender forbids deviations".
- Images are not extracted from library DOCX files.
- Already in place:
  - The DES vocabulary already uses exactly E/C/CC/V/A/N/na.
  - `Section.number` keeps the original clause number.
  - `Section.source_file_id` lets us group rows by tender document.

## 2. Proposed work packages

### WP1. Master TOC catalogue (data, not code)

- Ship the TOC as versioned seed data `backend/src/yrfp/outline/catalog/des_tms_v1.json`, loaded into new tables `master_codes` and `master_toc_sections` (migration **0013**, additive).
- **Section fields:**
  - Structure: number, title, parent, core/conditional, trigger codes, master codes, removal rule.
  - Ownership and sourcing: owner role, content-source flags (standard / generated / engineering / bid-team / format / buyer-form).
  - Guidance: the guidance text, the AI-draft instruction and any engineering box.
  - Format: tables with column headers and example/"how to fill" rows.
  - Never-generate fields.
- Two client notes are built in:
  - **4.2.1 Third-Party Software and Licences** is added as a conditional sub-section, as BAPCO has it.
  - **Base Offer + Option Offers.** When the tender asks for alternative configurations, chapter 4 can be cloned per option.
- Settings gets a read-only **Master TOC** view for Admin/Manager.
- **Standard text and the exact DOCX styling stay out of git.** A script, `scripts/make_master_toc_template.py`, builds them from the client's *Proposal Template (final).docx* into git-ignored `customer-data/templates/` and uploads them, as D-091 did. The repo carries only the structure plus fictional fixtures for tests.

### WP2. Master-code tagging of tender requirements (rule 2, rule 7)

- Requirements get new columns, additive: `master_code`, `master_code_source` (ai/human), `master_code_confidence` and `master_code_reviewed`.
- **Tagging rides on extraction.** The existing Opus skill `extract-rfp-requirements` gains one `masterCode` string field, validated server-side against the catalogue. This adds no extra call, and the schema stays small (D-038).
- A backfill skill `tag-master-codes` re-tags RFPs that were already extracted, such as the staging BAPCO project, in batches of about 40 clauses. The model tier is an open question (Q-61).
- **Unmapped requirements (rule 7):**
  - Anything the model cannot place, or places with low confidence, is stored as **U1 (unmapped)** and flagged for review. It is never pushed into the nearest section.
  - X1–X4 are **adjacent scope** and go to section 9. U3 is out of pilot scope.
- **UI:** a master-code column, filter and inline override on the Requirements tab, an "Unmapped (n)" chip and a bulk re-assign action. Every override is audited.

### WP3. Proposal outline per RFP (rule 1)

New tables `proposal_outlines` and `outline_sections`. The outline is built from the catalogue and the RFP's tags.

**Which sections appear**
- **Core** sections always appear.
- **Conditional** sections appear only when a requirement carries a trigger code. Each shows its reason ("triggered by 5.17.1 (D17)").
- Numbering closes up when a section is left out.
- **2.4.x** sub-sections follow the order in which the tender first raises each functional area.

**Tender rules**
- Tender rules are stored on the RFP, additively: deviations allowed, assumptions allowed, separate commercial volume, and buyer-prescribed structure (A1.1).
- The AI proposes these rules from the A1/A4 clauses and a human confirms them.
- Their effects:
  - Forbidden assumptions remove 2.9.
  - Forbidden deviations force V/A to zero (WP6).
  - A separate commercial volume moves chapter 6 into its own DOCX, and the technical volume goes out unpriced.
- **1.4 Mode A or B:** Mode A when the tender's criteria are tagged A2/A6.x, Mode B (the standard statement plus a bid-team check) otherwise.

**Owners and editing**
- Each section's owner is assigned by role. Each RFP maps role to user; unmapped roles fall back to the RFP owner. Assignment uses the existing assignment and notification system (Phase 7).
- A new **Outline** tab on the RFP lets users include or exclude a section (with a reason), reorder sections, add buyer chapters and set owners.

**Buyer-prescribed structure (Phase 12 scope)**
- Users reorder the outline and insert buyer chapters by hand.
- The export then adds an automatic **cross-reference table** (buyer item → our section) so nothing is lost.
- Fully automatic restructuring is deferred (Q-62).

### WP4. Section content (rules 2, 3)

How each outline section gets its content:

- **Standard text** comes from the client template blocks, which are tagged by section.
- **AI draft:** a new skill `draft-outline-section` (Haiku, D-114) writes from the section's AI-draft instruction, the requirements mapped to it, approved answers and the library.
- **Clause-answer tables (2.4.x, 2.6, 1.4, 3.5, 5.4, 9):** one row per mapped clause, carrying:
  - the **original clause number**,
  - a requirement summary,
  - the approved answer (or a draft),
  - the compliance code.
- **Format always present (rule 3).** Every table in the catalogue is rendered with its columns even when empty.
- **Fields that are never generated:**
  - which fields: names, CVs, reference projects, years, counts, prices, rates, design figures and quantities;
  - how they are enforced: the catalogue marks them as bid-team fields, the drafting prompt forbids them, and a post-check strips digits, currency amounts and personal names from AI text in those slots and leaves `[to be filled by bid team]`;
  - how they are tested: a unit test.

### WP5. Architecture 2.1 (rule 5)

- **Library images.** Library ingestion extracts images from proposal DOCX files into a new `library_assets` table. Each asset keeps the item, media name, caption, nearest heading, size, OCR text and a kind guess (architecture if the caption or heading mentions architecture). A backfill covers existing library items.
- **Closest past diagram.** The export picks the closest past DES-TMS proposal by embedding similarity between the RFP's C1/C2/C9 clauses and summary and each proposal's architecture text. The past proposal's image goes into 2.1 with an internal-only note naming its source.
- **Other customers' names.** The image's OCR text is checked against the source proposal's customer and site names (from its metadata and cover table).
  - If any match, the internal draft lists them in an amber box.
  - **Customer export is blocked** until the solution engineer either uploads a corrected diagram or ticks "diagram reviewed".
  - Raster text cannot be cleanly removed automatically (Q-63).
- **Requirements checklist.** The tender's architecture requirements (C1, C2, C9) go into a checklist table for the engineer.

### WP6. Compliance table in the client's template format (rule 4)

- **New XLSX builder** based on the client's workbook, which is kept in customer-data. A fictional equivalent is used for tests.
  - **One sheet per tender document** (grouped by `source_file_id` and named after the document). Rows follow tender order and include headings marked "Heading" with no code.
  - Each row has tick columns E..na, a buyer-facing clarification, the **proposal reference** (the outline section that answers the clause's master code), and Check formulas.
  - The **INTERNAL** columns are Master ID, Owner and Internal note.
  - **Summary** sheet with the deviations-allowed flag and count formulas.
  - **Deviation List** built from the V/A rows.
- **Two variants:**
  - **Internal** keeps the INTERNAL columns and the Read me sheet.
  - **Customer** deletes them, plus any sheet not belonging to this RFP.
- **Checks, in readiness and in the sheet:**
  - exactly one code per non-heading row (blank is not allowed);
  - when deviations are forbidden, zero V/A and the Deviation List reads "No deviations";
  - no internal markers ("to confirm", "TBC", "YMA") in buyer-facing clarifications;
  - every V/A row has a Deviation List entry.
- The proposal's section 7 carries the code legend plus a pointer to the separate file. App. D carries the TQ register from A4.3 clauses.

### WP7. Two outputs (rule 6)

- **A new outline renderer.** It sits alongside the existing template renderer, which stays for DES-Blending and RSBM. Both variants come from one document model:
  - **Internal draft:** grey guidance boxes, master codes, "AI draft" notes, purple engineering boxes, amber review notes, yellow "how to fill" rows, the unmapped-requirements annex and the architecture provenance.
  - **Customer export:** the same content without any of those. A DOCX scan in tests asserts that no master code, guidance or internal marker remains.
- **Styling** follows the client template: cover, revision table, TOC, header/footer and numbered headings, with BAPCO-like page setup.
- **Readiness gates for the customer variant:**
  - unmapped requirements are resolved;
  - the architecture is reviewed;
  - the compliance checks pass;
  - no bid-team placeholder is left in a non-optional field (a warning, which can be overridden by Manager).
- The Export tab gets "Internal draft" and "Customer export", each producing DOCX and PDF plus the compliance XLSX.

### WP8. BAPCO as the acceptance reference

We re-run tagging and outline generation on the BAPCO tender. Locally, it uses a git-ignored fixture of the extracted clauses. On staging, it uses the "01. BAPCO TMS Project" RFP, and only after live checks are approved (Q-64).

**Acceptance criteria**
- The outline matches the client's T01 row.
  - **Included:** 2.3, 2.4.2, 2.4.6, 2.4.8, 2.4.9, 2.4.13, 2.4.16, 3.5, 3.7, 3.8, 4.6, 5.4, 6.2, 8.2, 8.3, 9 and App. B.
  - **Excluded:** 2.4.4, 2.4.5, 2.4.15, 3.6, App. C and App. D.
  - **Rule effects:** 2.9 is removed by rule and 1.4 is in Mode A.
- At least 80% of a hand-checked sample of 60 clauses is tagged correctly at the master-code group level. Every miss lands in U1 rather than a wrong section.
- The compliance XLSX has every FILE NO.1 clause in order, with zero V/A and zero uncoded rows after review.
- The customer DOCX has no internal content.

### WP9. Tests, docs, report

- **Backend tests:**
  - the catalogue loader;
  - trigger and rule logic, table-driven against the trigger matrix with fictional tenders;
  - tagging validation and U1 fallback;
  - the outline API and authorisation (covered by the IDOR/OpenAPI sweeps);
  - the renderer variants;
  - the never-generate post-check;
  - the compliance workbook checks;
  - image extraction.
- **Gateway:** mock branches and fixtures for the new skills.
- **Web:** vitest tests for the Outline tab and the master-code filter.
- **E2E:** an `outline.spec.ts` that runs mock and live, plus updated export and compliance specs.
- **Suites run one at a time:** backend, gateway, web, live E2E and mock E2E.
- **Docs:** D-118 onwards in DECISIONS, the roadmap row, RUNBOOKS (template build script), and `PHASE_12_REPORT.md`.

**Effort:** about 2–3 weeks. Order: WP1 → WP2 → WP3 → WP6 → WP4 → WP7 → WP5 → WP8 → WP9.

## 3. Out of scope for Phase 12

- Fully automatic restructuring to a buyer's prescribed TOC (Phase 12 has manual reorder plus a cross-reference table).
- Editing text inside raster diagrams.
- A CV or reference-project library (the fields stay blank by rule).
- Price calculation.
- DES-Blending and RSBM master TOCs, which can reuse the same catalogue mechanism later.

## 4. Questions for the user (needed before or during coding)

- **Q-60 Files.** I read all four documents in the browser, but building the templates needs the original files.
  - Please export *Master Proposal TOC (final).docx*, *Proposal Template (final).docx*, *Proposal Template (customer view).docx* and *Compliance Table Template.xlsx* into `customer-data/phase12/`.
  - Alternatively, allow me to download them there through the built-in browser.
- **Q-61 Tagging model.** Tagging inside extraction uses Opus at no extra call. For the backfill of already-extracted RFPs, should it use Opus (more accurate; about US$1–2 for BAPCO) or Haiku?
- **Q-62 Buyer structure.** Is manual reorder plus an automatic cross-reference table acceptable for Phase 12, with automatic restructuring later?
- **Q-63 Architecture names.** Raster labels from another customer cannot be cleanly removed. Is "flag them and block the customer export until the engineer replaces or approves the diagram" acceptable? The alternative is to auto-cover the detected text with white boxes.
- **Q-64 Live checks.** May I run the live BAPCO check on the staging RFP, re-tagging plus one export, at an estimated US$3–6 of Anthropic credit? Or should it run on the laptop stack only?
- **Q-65 Standard text in git.** The client's standard text and template styling stay in git-ignored `customer-data`, and the repo holds only structure and fictional fixtures. Is that OK?

## 5. User answers (10 Dec 2026) — plan approved

| Q | Answer | What it means for the build |
|---|---|---|
| Q-60 | Files in `Docs\Ref File` | The four client files are used as the source. The generator scripts read them from there. |
| Q-61 | Opus | Tagging uses Opus both inside extraction and in the backfill skill `tag-master-codes`. |
| Q-62 | Best method | Manual reorder plus buyer chapters, and an automatic cross-reference table (buyer item → our section). Automatic restructuring is deferred. |
| Q-63 | Best method | Flag the OCR-detected names of other customers or sites. Block the customer export until the engineer replaces the diagram or confirms it is reviewed. No pixel masking, because masking hides labels the engineer must check. |
| Q-64 | Proceed | The live BAPCO check runs on staging after the branch is deployed there. |
| Q-65 | Must reach the server too (CI/CD) | Git-ignored files never reach the server, so the client's **template files are committed as seed assets** under `backend/src/yrfp/outline/assets/`. They are Yokogawa's own approved templates, not tender material. They are loaded automatically on every server (D-118). Tender files stay in `customer-data`. |

## 6. RSBM material received with the approval (proposed Phase 13, not part of Phase 12)

The RSBM evaluation checklist, the GS documents and templates, and the wider Control and Safety System scope belong to **RSBM**. Phase 12 is DES-TMS, so under strict phase gating they become the proposed **Phase 13**. Phase 12 builds its engine so RSBM can reuse it:

- the catalogue is per proposal type;
- the outline is per RFP, with reorder and buyer chapters;
- the renderer works per section.

Answers to the RSBM team's three questions (to be delivered in Phase 13):

1. **One file per chapter plus a master contents page: yes.**
   - Each RSBM chapter (A1.1, A2.1, A3.x …) becomes its own DOCX/XLSX, built on the RSBM chapter templates (`Ax.x_Words template`, `A1.1 Proposal Basis & Assumptions`, `Ax.x Table of Compliance`, `Ax.x Deviation List`, TCR).
   - The cover-and-contents file (`01_Proposal cover page …`) lists every chapter with its own revision and date.
2. **Reissue only changed chapters: yes.**
   - Every chapter keeps its own revision letter and date.
   - A content hash on export detects which chapters changed. Only those get a new revision and file.
   - The contents page is reissued with the updated revision table.
3. **Per-bid structure: yes.** The default is the standard RSBM chapter set; when an RFQ prescribes its own order, the bid follows it. This uses the same outline mechanism as Phase 12 (reorder, add or remove chapters, cross-reference table).

**The RSBM RFQ Evaluation Checklist becomes the Phase 13 acceptance test.**
- Each checklist question is answered from the tender with a cited source.
- The answers feed A1.1 Basis and Assumptions and the A3/A4 DCS/SIS I/O summary and bill of materials.
- The sheet's Status and Score columns record the run.

The GS documents and the Control and Safety System pages (DCS, SIS/ProSafe, other OpreX) go into the library as the technical source. The public site is fetched only with the user's go-ahead.
