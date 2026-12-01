# RSBM Domain Requirements (Phase 0)

| Item | Value |
|---|---|
| Domain | **RSBM** – control and safety system proposals (DCS / SIS / ICSS) |
| Status | Phase 0 discovery draft – priorities are proposals pending approval |
| Date | 1 December 2026 |
| Parent document | `YOKOGAWA_BUSINESS_REQUIREMENTS.md` (shared requirements BR-xxx, source key, vocabularies) |
| Confidentiality | Internal. No prices, personal names or verbatim customer passages. Project names are locators only. |

Sources use the key in the parent document: **RSBM-deck s.N**, **RSBM-data** (analysis of `Docs\RSBM\`), **SW-disc** (Scopewright discovery notes, workshop "W-B" ≈ RSBM – *needs Yokogawa confirmation*), **Brief**, **Architect** (proposed, no direct source).

---

## 1. Domain profile

| Aspect | Profile | Source |
|---|---|---|
| Products / solutions | CENTUM VP DCS (FIO and N-IO), ProSafe-RS SIS (ESD, FGS), integrated control and safety systems (ICSS); add-ons seen: OTS, AAM, ExaPilot, TuneVP, RMC, PRM/AMS, cybersecurity packages, consoles and workstations, cabinets | RSBM-data §2.2, §3 |
| Industries | Oil & gas (FPSO, LNG, terminals, NOCs), petrochemical/chemical, power (biomass, OCGT) | RSBM-data §2.2; RSBM-deck s.20 |
| Bid channel | Mostly EPC- or packager-issued RFQs (e.g. FPSO integrators, international EPCs), some direct end-user tenders; RFQs arrive as email + zip | RSBM-data §2.2, §5 |
| Proposal types | Budgetary and firm; technical (A) and commercial (B) parts; multiple revisions (R0–R5) | RSBM-data §3.1 |
| Deck focus | DCS-centric ("documents for DCS", "DCS stakeholders", replicate the DCS team's RBAC) | RSBM-deck s.13–14 |
| Volume | 150–200 RFPs/quarter including revisions; 50–70 net-new | SW-disc – needs Yokogawa confirmation |
| Pilot scope | DCS engineering-solution proposals (not product-only, not full project) | SW-disc – needs confirmation |
| Team roles | Admin, preparer, reviewer, approver, alert receiver, content repository owner, SME; SMEs see their sections; commercial restricted | RSBM-deck s.14; SW-disc §2 |
| Revision labels | Files use R0, R1 …; SW-disc records "Rev 0, Rev 1" and per-chapter revisions | RSBM-data §3.1; SW-disc §2 |
| Drafting style | Master template pruned per project; new content highlighted (blue) | SW-disc §2 – needs confirmation |

---

## 2. Domain-specific requirements

| ID | Requirement | Source | Priority | Acceptance criterion |
|---|---|---|---|---|
| RSBM-001 | Produce a clause-by-clause **Table of Compliance** per customer specification document, with header block (Project, Vendor, End User, Contractor, Document no./version), columns SRNO, Clause, Description, E/C/V/A/N, Remark, and "Header" rows mirroring the spec's own headings. | RSBM-data §3.3 | Must | For the Advario test case, every numbered clause of the BPCS spec appears once with one status and a remark where not "C". |
| RSBM-002 | Fill the **customer's own compliance workbook** in place (one sheet per spec, several hundred rows each, customer status list, Yokogawa comment column), preserving structure. | RSBM-data §4 (HammerHead) | Must | Exported workbook differs from the original only in Yokogawa response columns. |
| RSBM-003 | Produce the **A1.2 Deviation List** (Sr.No, Specification Number, Reference Clause, Requirement, Deviation Proposed, Justification, Response from Company, Impact (Cost/Schedule), Status Open/Closed) and fill customer deviation templates (e.g. Technip/POSCO xlsx, MODEC Supplier Deviation List). | RSBM-data §4 | Must | Each deviation links to its clause; both house and customer formats export. |
| RSBM-004 | Draft and track **Technical Clarification Requests (TCR)**: header (Project, Customer, refs, issue date, rev, TCR no.), columns S/N, Date, From, To, Doc Ref/Clause, Clarification, Status Open/Closed; alternating query/reply rows; multiple revisions. | RSBM-data §3.4 | Must | A TCR register can be generated from detected conflicts and exported in the house layout; Open/Closed counts are computed in code. |
| RSBM-005 | Respond to **customer TQ rounds** (e.g. "Technical Queries on Bidder Proposal", clarification requests with IO-count sheets), keeping round history and Open/Closed status. | RSBM-data §4 | Should | Response column for a new round can be drafted with citations; previous rounds are visible. |
| RSBM-006 | Generate **A1.1 Proposal Basis & Assumptions** from the stable master skeleton (§6.2), filling project-specific values: references table, scope of supply (base/optional), sizing basis (CPU scan time, I/O count, spare %), ProSafe-RS notes, FAT/IFAT, training, site services. | RSBM-data §3.2 | Must | Draft follows the skeleton; every project-specific value cites the RFQ or is marked "to confirm". |
| RSBM-007 | Maintain a **standard exclusions list** (system/equipment, cables, services, site works) and produce RFQ-specific exclusions. | RSBM-data §3.2; SW-disc (exclusions re-prioritised – needs confirmation) | Must | Exclusions chapter combines approved standard items and RFQ-driven items, each traceable. |
| RSBM-008 | Detect **requirement conflicts** typical of RFQs (e.g. spare % in BOQ vs spec, SIL rating of DCS vs SIS, relay SIL, workstation counts) and propose TCR items. | RSBM-data §3.4 | Should | Conflicts detected on the ADNOC test case are reviewed by an SME; precision reported. |
| RSBM-009 | Assemble the **per-chapter document package**: one document per chapter, standard cover (Project, Customer, refs, Revision, Section, Chapter, Title), running header, "End of This Chapter", master ToC (Chapter, Document Title, Revision, Submission Date), file naming `<Chapter> <Title>_R<n>`. | RSBM-data §3.1 | Must | Package export produces DOCX + PDF per chapter and a ToC consistent with chapter revisions. |
| RSBM-010 | Support the newer branded cover (proposal number, customer RFQ number, confidentiality note) driven by cover/ToC data as in the mail-merge sources. | RSBM-data §3.1 | Should | Cover and ToC fields are populated from RFP metadata without manual retyping. |
| RSBM-011 | **Per-chapter revisions** (R0→R5) with "Summary of Revision/Changes"; a chapter can be revised without revising others. | RSBM-data §3.1; SW-disc WS-N-10 | Should | Revising A1.2 only increments A1.2 and updates the ToC. |
| RSBM-012 | **Correction memory**: items corrected in response to customer comments are not reintroduced by regeneration. | SW-disc WS-N-11 – needs confirmation; RSBM-data (customer-commented proposals) | Could | Regeneration flags any reversion to previously corrected text. |
| RSBM-013 | **I/O summary assist**: pre-populate A3 I/O summary (type × redundancy × IS/non-IS × location) from customer IO lists (xlsx). | RSBM-data §3.5; SW-disc C14 | Should | I/O totals match the source IO list for one test project. |
| RSBM-014 | **BOM assist**: suggest model codes from GS documents and flag inconsistencies between I/O summary and BOM; no automatic quantities without rules. | RSBM-data §3.5; SW-disc EXP-01 | Could | Pending scope decision (OQ-RSBM-04). |
| RSBM-015 | **Functional safety claims** (SIL capability, certifications, safety notes) are drafted only from approved certificates/safety manuals; otherwise flagged. | Architect, based on RSBM-data §2.1 (no ProSafe-RS certificates in bank) | Must | Any SIL statement without a certificate citation is blocked from "ready" state. |
| RSBM-016 | **Product release awareness**: retrieval and drafting respect the agreed CENTUM VP / ProSafe-RS release (e.g. R6 vs R7) and exclude discontinued products. | RSBM-data §2.1, §7 | Must | Discontinued items are never cited; release is a bid-level parameter. |
| RSBM-017 | **Technical and commercial deviation tracks** separate (e.g. technical deviation/clarification list vs commercial deviation list, T&Cs exceptions log). | RSBM-data §2.2 (Long Son), §4; SW-disc WS-N-09 | Should | Two lists with separate owners; commercial list restricted. |
| RSBM-018 | **Deviation learning set**: paired specifications and submitted deviation/compliance lists used as examples for drafting positions. | SW-disc WS-N-08 – needs confirmation; RSBM-data (paired sets in training pack) | Should | Retrieval surfaces prior positions for similar clauses with customer name masked. |
| RSBM-019 | Handle very large RFQs (up to ~75 documents, single specs ~1,500 pages) without truncation of requirement extraction. | RSBM-data §2.2 | Must | Shell LNG pack processes end to end; extraction coverage report shows all documents. |
| RSBM-020 | Vendor quotations (.msg) and priced commercial files are ingested as restricted/reference only, never into the drafting index. | RSBM-data §6; BR-046 | Must | Search from a non-commercial user returns no vendor price content. |
| RSBM-021 | Identify commercial forms required by the tender (declarations of compliance, supplier quality questionnaire, T&Cs exceptions log) and list them in a submission checklist. | RSBM-data §4 | Could | Checklist lists required forms with source document references. |
| RSBM-022 | **Template-prune drafting**: start from master boilerplate, mark irrelevant parts for removal, highlight new content in a configurable colour in export. | SW-disc WS-N-17 – needs confirmation | Should | Export can show new content highlighted; pruned sections are listed. |
| RSBM-023 | **Source pinning**: restrict a bid or section to selected sources (e.g. regional resources). | SW-disc WS-N-04 – needs confirmation | Could | Pinned bid retrieves only from pinned items. |
| RSBM-024 | Role set: 7 roles; SMEs see only assigned sections; commercial sections restricted to listed members. | RSBM-deck s.14; SW-disc §2 | Must | Permission tests per role pass. |
| RSBM-025 | Architecture drawings: accept Visio/DWG/PDF as reference attachments; extraction of text labels where possible; diagram generation out of pilot unless confirmed. | RSBM-data §2.4; SW-disc C17, WS-N-22 | Could | Drawings are stored, classified and viewable; no requirements generated from them. |
| RSBM-026 | RFP Finder sources and classification for O&G (operator portals, aggregators, EPCs, procurement networks; DCS, SCADA, instrumentation, IIoT, MES, APM, OT security). | RSBM-deck s.20 | Could | Deferred (OQ-BR-03). |

---

## 3. Knowledge bank inventory and quality

### 3.1 Inventory

| Set | Content | Size | Quality / relevance |
|---|---|---|---|
| Customer-portal CENTUM harvest | 125 GS (CENTUM VP R7 hardware/software, FIO/N-IO, PSUs, cabinets, licences), 5 brochures, download report | ~97 MB | **High** – core for compliance answers and model codes; text PDFs with structured tables |
| Public-site CENTUM / DCS resources | ~29 PDFs + html: brochures, certificate, GS, media, references (~5), software, tech info, white papers, tech reports | small | Medium – background and thought leadership; few references |
| Prior marketing-LLM demo selection | 10 marketing PDFs + prompt library docx | small | **Low** – marketing demo, not proposal content; exclude or mark reference |
| RSBM-team supplied resource set (18 Nov) | Index xlsx (885 rows); "Original" 248 PDFs (brochure 30, drawing 83, GS 63, IM 63, TI 8, software 1); "Extra" 70 files (app notes, brochures, drawings, FAQ html, GS, IM, TI); "All" 303 files | ~1.4 GB incl. duplicate "All" | **Mostly low for ICSS proposals** – field instruments, analysers, recorders, some life-science; many discontinued items; "All" duplicates Original + Extra |
| Scraper scripts, logs, browser profile cache | `.py`, `.log`, ~140 extension-less cache files | — | Junk – exclude/delete |

Extraction: ~97 % of sampled knowledge PDFs have a text layer; a few image-only (one 166-page discontinued manual, 1-page drawings); instruction manuals up to 293 pages. Index sheet lists more documents than were downloaded.

### 3.2 Gaps versus what proposals actually use

| Missing content | Used in proposals for |
|---|---|
| ProSafe-RS GS, safety manuals, SIL/TÜV certificates | ESD/FGS chapters, SIL statements |
| ISO and quality certificates (only inside one training submission) | Qualification, supplier questionnaires |
| Proposal boilerplate masters: Basis & Assumptions, CENTUM VP and ProSafe-RS system descriptions, training course descriptions, project execution plan, lifecycle agreement, cybersecurity description, OTS description | A1.1, system description chapters |
| Standard exclusions list | A1.1 §5 |
| Project reference list by industry/region | References Matcher |
| CV repository (only one zip of resumes in a project folder) | Credentials Matcher |
| Price book / pricing rules, standard T&Cs | Commercial chapters (out of pilot) |

### 3.3 Curation needs

1. Ingest "Original + Extra" **or** "All", not both (Architect).
2. Decide in/out for field-instrument, analyser, recorder and life-science content (OQ-RSBM-06); exclude discontinued items by default.
3. Remove the browser cache, scripts and logs; confirm harvested portal content may be used (OQ-BR-11).
4. Extract approved boilerplate chapters from recent proposals into library items, reviewed by the content owner (Architect).
5. Tag every item: domain RSBM, product (CENTUM VP / ProSafe-RS / other), release, document type (GS, IM, TI, brochure, drawing, certificate, reference), status, validity date.
6. Obtain missing items listed in §3.2.

---

## 4. Training and test RFP inventory

Win/loss tags are not present for any project. Several projects are incomplete.

| Pack | Project | Scope | Notable artefacts |
|---|---|---|---|
| Training | ADNOC Landing Logistic Project (via Rotary) | BPCS + SCS + FGS | RFQ incl. C&E, cyber spec; TCR R1/R2; R0–R2 incl. customer-commented proposal |
| Training | Advario "Sprout" (via Rotary) | DCS + ESD terminal, budgetary | Full worked example (deep-dived) |
| Training | CIWE Biomass Power Plant | Power | RFQ email only + 3 submission PDFs |
| Training | GOE TP-OPC Sakarya Phase II | FPU ICSS + OTS | Native Word chapters, mail-merge cover/ToC templates, R0–R3, customer comments |
| Training | Kuraray KAP – SIS | SIS only (chemical) | Scanned C&E/P&IDs, IO table, R0–R3 |
| Training | Long Son Petrochemical (3 packages) | ICSS via EPCs | Customer deviation-list templates, declaration of compliance, technical and commercial deviation lists; contains a duplicate folder |
| Training | MODEC HammerHead ICSS | FPSO ICSS (largest) | Customer compliance workbook, A1.2 deviation list, TQs, cybersecurity proposal, R0–R5 |
| Training | MODEC Libra FPSO MV31 | FPSO ICSS | Vendor emails, TQ rounds, R2/R4 |
| Training | RFQ and Proposal Sample 1 (Phu Huu Terminal) | Terminal | Native .doc + Visio, PDF zips |
| Training | Shell LNG Canada ICSS (JV EPC) | LNG ICSS | 75 RFQ docs incl. 1,521-page spec; 60-file submission incl. qualification documents |
| Test | ADNOC FGS PLC | FGS | RFQ email, compliance reply, R0/R1 |
| Test | Meranti Power OCGT | Power | Customer clarification request with IO-count sheet, R0 |
| Test | MODEC MV32 | FPSO ICSS | Supplier deviation list, TQ rounds, final proposal (incomplete) |
| Test | RFQ and Proposal Sample 2 | — | ISO, submission |
| Test | SPCIM HELM | DCS | RFQ "DCS Cookbook" with comments, R0 |

Split is 10/5 (deck requested 80/20 with 10–15 projects and outcome tags; RSBM-deck s.13).

---

## 5. Inputs and outputs

| Input | Expected output | Pilot priority (proposed) |
|---|---|---|
| RFQ email + zip, specification PDFs, company standards | Requirement list with clause traceability; RFP summary | Must |
| Spec clauses | Table of Compliance / customer compliance workbook | Must |
| Gaps and conflicts | Deviation list (technical; commercial separate); TCR | Must |
| Customer TQ rounds, commented proposals | TQ responses; revised chapters | Should |
| Requirements + library | A1.1 Basis & Assumptions; system descriptions | Must |
| IO lists, C&E matrices | I/O summary assist | Should |
| GS library + I/O summary | BOM assist | Could |
| Drawings (P&ID, GA, architecture) | Reference only | Could |
| Commercial forms, price summary | Checklist only; no pricing | Could |

---

## 6. Proposal template skeleton

### 6.1 Package structure (YEA chapter numbering)

| Chapter | Title | Notes |
|---|---|---|
| — | Table of Content | Columns: Chapter, Document Title, Revision, Submission Date |
| A1.1 | Proposal Basis and Assumptions | Main generated narrative |
| A1.2 | Table of Compliance **or** Deviation List | Depends on tender |
| A2.1 | Proposed System Architecture | Drawing |
| A3.x | I/O Summary (per system / area / option) | Table |
| A4.x | Bill of Materials (per system, options, spares) | Table: SR NO, Description, Model, Make, qty per location, Total |
| B1 | Price Summary | Out of pilot |
| B2 | General Terms & Conditions of Sales | Boilerplate |
| B3 | Project Site Service Rates | Out of pilot (rates) |

Larger projects add chapters (e.g. cybersecurity proposal, OTS, system descriptions, training, lifecycle agreement, project execution plan, qualification documents).

### 6.2 A1.1 Proposal Basis & Assumptions – section skeleton

1 Revision History · 2 Introduction · 3 References · 4 Summary of Scope of Supply (4.1 Base Offer, 4.2 Optional Offers) · 5 Exclusions (5.1 System/Equipment, 5.2 Cables, 5.3 Services, 5.4 Site Works) · 6 Installation Environment · 7 Proposed CENTUM VP for DCS · 8 Proposed ProSafe-RS for ESD · 9 Important Note for ProSafe-RS · 10 Functional Safety Management · 11 Sub-system Communication · 12 Cabinets/Panels · 13 Cables · 14 Control Room Equipment · 15 GPS Time Sync · 16 AMS · 17 MS Office Licence · 18 Language · 19 Graphics & Reports Configuration · 20 Documentation · 21 FAT · 22 IFAT · 23 Training · 24 Site Services · 25 Project Management.

The same skeleton appears in a 2023 and a 2024 proposal (RSBM-data §3.2).

---

## 7. Compliance, deviation and TQ formats

| Format | Owner | Columns (headings only) | Status values |
|---|---|---|---|
| YEA Table of Compliance | Yokogawa | SRNO, Clause, Description, E, C, V, A, N, Remark | Enhancement, Comply, Variation, Alternate, Noted |
| Customer compliance workbook (MODEC) | Customer | Clause No, Compliance Status, Yokogawa Comment, Customer Reply, Contractor remarks | In Compliance, Noted, Alternative, Excluded, Not Applicable, Deviation |
| Cybersecurity compliance legend | Customer | Classification, Meaning | Comply, Deviation, Alternative, Noted, TBD |
| YEA A1.2 Deviation List | Yokogawa | Sr.No, Spec No, Reference Clause, Requirement, Deviation Proposed, Justification, Response from Company, Impact (Cost/Schedule), Status | Open / Closed |
| Customer deviation-list template (EPC) | Customer | No, Spec No, Rev, Clauses, Clause Title, Requirement, Deviations (Vendor), Verification (Contractor), Review (Owner), Final Resolution | Free text; revisions 0–5 |
| Supplier Deviation List (MODEC form) | Customer | Sl.No, Supplier Ref, Customer Doc/Clause, Deviation, Supplier Proposal | — |
| YEA TCR | Yokogawa | S/N, Date, From, To, Doc Ref/Clause, Clarifications, Status | Open / Closed |
| Customer TQ register | Customer | No, Technical Query, Bidder Response (dated), Meeting MOM (dated), Status | Query closed / still open |
| Customer clarification request | Customer | S.N, Date, Reference Document, Section, Query, Clarification from Customer, Status | OPEN |
| Customer comments on proposal | Customer | Section, Item, Description, Comment, Contractor Comment, Cost Impact | YES / No |
| Commercial forms | Customer | T&Cs exceptions log, declaration of compliance, compliance declaration, supplier quality questionnaire | — |

**Proposed mapping (Architect)** to the internal statuses in the parent document §9: E → Enhancement; C / In Compliance / Comply → Comply; N / Noted → Comply with clarification (subject to OQ-BR-05); A / Alternative → Alternative; V / Deviation → Deviation; Excluded → Exception; "Quoted as option" → Option; Not Applicable → Not applicable; TBD → Requires manual check.

---

## 8. Requirement taxonomy (proposed)

Derived from A1.1 sections, compliance remark patterns and validation dimensions (RSBM-data §3; Architect).

| # | Category | Examples |
|---|---|---|
| 1 | Scope of supply and battery limits | Base vs optional, by-others items |
| 2 | System architecture and networks | Control/safety network, redundancy, FO infrastructure |
| 3 | Controllers and I/O | Scan time, I/O types, conventional vs universal I/O, segregation |
| 4 | Sizing and spare capacity | Installed spare %, CPU load, expansion |
| 5 | Safety system and functional safety | SIL, SRS, MoFS, safety validation |
| 6 | HMI and control room equipment | Workstations, consoles, LSD, furniture |
| 7 | Sub-system interfaces and communications | Third-party links, protocols, GPS time sync |
| 8 | Cabinets, panels, power and environment | Area classification, IP rating, coating, PDUs |
| 9 | Cables | System cables, by-others cables |
| 10 | Cybersecurity | Endpoint security, IEC 62443 related requirements |
| 11 | Asset management and add-ons | AMS/PRM, OTS, advanced applications |
| 12 | Software licences | Project I/O licences, engineering server |
| 13 | Engineering, configuration, graphics and reports | Language, graphics count |
| 14 | Testing | FAT, IFAT, SAT |
| 15 | Documentation | Deliverables list |
| 16 | Training | Courses, locations |
| 17 | Site services and project management | Per-diem services, PEP, schedule |
| 18 | Spares and lifecycle support | Commissioning/operating spares, lifecycle agreement |
| 19 | Codes and standards | Customer standards, international standards |
| 20 | Commercial and contractual | T&Cs, declarations, payment (restricted) |
| 21 | Qualification | ISO, financials, quality questionnaire, references, CVs |

---

## 9. Retrieval and generation rules (proposed)

| Rule | Source |
|---|---|
| Retrieve only RSBM + SHARED items (domain filter in query). | BR-003 |
| Source precedence: approved boilerplate masters > current GS > TI/IM > brochures/white papers > past proposals (masked) – to be confirmed with Yokogawa answer rules. | RSBM-data §7 Q7; Architect |
| Exclude discontinued products and other-release documents unless the bid explicitly targets them. | RSBM-data §2.1 |
| Model codes and technical values only from GS documents with citation; never invented. | RSBM-data §3.5; Architect |
| SIL and certification claims only from certificates/safety manuals. | RSBM-015 |
| Past-proposal remarks and deviations reused only after masking other customers' names and SME review. | BR-036 |
| No-deviation tenders: route issues to TCR instead of deviation list. | Architect (pattern seen in DES; confirm applicability) |
| Unknown project values are inserted as visible "to confirm" placeholders, not guessed. | Architect |
| Vendor quotations, price summaries and site rates never enter drafting context. | RSBM-020 |
| Field-instrument/analyser content excluded unless the RFQ scope includes it. | RSBM-data §2.1 |

---

## 10. Open questions

| ID | Question |
|---|---|
| OQ-RSBM-01 | Provide workshop answers: volumes, TAT by complexity, man-days, reuse %, common review issues, Go/No-Go owner. |
| OQ-RSBM-02 | Win/loss/no-decision tag and final-submitted revision for each of the 15 projects; is the 10/5 split final? |
| OQ-RSBM-03 | Keep E/C/V/A/N as the internal house vocabulary? Is "Noted" treated as comply? |
| OQ-RSBM-04 | Are I/O summary, BOM and architecture in pilot scope, or only narrative, compliance, deviation and TCR/TQ? |
| OQ-RSBM-05 | Provide current Word masters (A1.1, system descriptions, mail-merge cover/ToC) and the standard exclusions list as approved boilerplate. |
| OQ-RSBM-06 | Is the field-instrument/analyser/recorder/life-science resource set in or out for RSBM? |
| OQ-RSBM-07 | Supply ProSafe-RS GS, safety manuals, SIL/TÜV and ISASecure certificates, ISO certificates, reference list and CVs. |
| OQ-RSBM-08 | Answer rules: source precedence, discontinued-product handling, default CENTUM VP/ProSafe-RS release, regional entity variations. |
| OQ-RSBM-09 | Commercial content (price summary, T&Cs, site rates, declarations): fully out, or checklist/boilerplate only? |
| OQ-RSBM-10 | Export expectations: per-chapter PDF plus native Word/Excel? Fill customer xlsx in place? Which cover branding? |
| OQ-RSBM-11 | Drawings (P&ID, GA, Visio/DWG): extract information or reference only? OCR/vision budget? |
| OQ-RSBM-12 | Are any RSBM RFQs in languages other than English? |
| OQ-RSBM-13 | RFP Finder for RSBM: confirm portals/EPC sources and provide logins, or defer? |
| OQ-RSBM-14 | Confirm the 7-role set and which roles may see commercial sections. |
| OQ-RSBM-15 | Revision labels: R0… or Rev 0…; are revisions per chapter or per package? |
