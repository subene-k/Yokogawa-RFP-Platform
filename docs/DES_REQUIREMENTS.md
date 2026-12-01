# DES Domain Requirements (Phase 0)

| Item | Value |
|---|---|
| Domain | **DES** – Digital Solutions: terminal/logistics management and blending solution proposals (called "DS" in the workshop deck) |
| Status | Phase 0 discovery draft – priorities are proposals pending approval |
| Date | 1 December 2026 |
| Parent document | `YOKOGAWA_BUSINESS_REQUIREMENTS.md` (shared requirements BR-xxx, source key, vocabularies) |
| Confidentiality | Internal. No prices, personal names or verbatim customer passages. Project names are locators only. |

Sources use the key in the parent document: **DS-deck s.N**, **DES-data** (analysis of `Docs\DES\`), **SW-disc** (Scopewright discovery notes, workshop "W-A" ≈ DES "Digital Solutions" – *needs Yokogawa confirmation*), **Brief**, **Architect** (proposed, no direct source).

> The DS deck was cloned from the RSBM deck and still says "DCS" on several slides (knowledge assets, pilot team, RBAC, resource landscape, Finder taxonomy). DES-specific asks are therefore not finalised (DES-data §2).

---

## 1. Domain profile

| Aspect | Profile | Source |
|---|---|---|
| DS portfolio | 10 solution categories; **Supply Chain Management** (supply-chain planning, terminal automation, inventory and movement monitoring) is the DES pilot slice | DS-deck s.11–12, s.36–37 |
| Products | TLSVP / TAS / TMS (truck, rail, pipeline, jetty loading; weighbridge, RFID, ANPR gates; bay allocation, seal tracking, BoL); VisaOM / mPower movement monitoring; PETRO planning; ODMS; D365 SCM; mcframe; FLEXSCHE; ERP-to-TAS integration; on-line blending (Blend Property Control, ratio control on CENTUM VP); route management (RMS) seen in one tender | DS-deck s.11; DES-data §3, §6 |
| Proposal families | **TLS-** (Terminal Logistics Suite / TMS) and **AMB-** (blending) reference prefixes | DES-data §4.2, §6 |
| Bid chain | Often **intra-group back-to-back**: YEA (Singapore centre) quotes to a local Yokogawa affiliate, which bids to the customer; responsibility matrix split by affiliate/YEA roles | DES-data §4.2, §11 |
| Customers | NOCs and terminal operators, airport fuel farms, refineries, via EPCs in some cases | DES-data §1 |
| Volume | ~50 proposals/year; ~50 % formal tenders, ~50 % informal briefs | SW-disc – needs Yokogawa confirmation |
| Team roles | Deck lists the generic 7 roles (copied); SW-disc records a 3-level hierarchy: initiator → contributor → reviewer, no approver | DS-deck s.18; SW-disc §2 – needs confirmation |
| Drafting style | Copy-paste of standard sections (50–60 % standard); owner vs service terminal variants | SW-disc §2 – needs confirmation |
| Go/No-Go | No checklist today; draft criteria: complexity, volume, technical capability, standards; Finder not applicable (sales finds tenders) | SW-disc §2 – needs confirmation |

**Terminology clash:** "TMS" means *Terminal Management System* in DES tenders but *Transportation Management System* in D365 (DES-data §2.9).

---

## 2. Domain-specific requirements

| ID | Requirement | Source | Priority | Acceptance criterion |
|---|---|---|---|---|
| DES-001 | Generate a **TLS (TMS/TAS) technical proposal** in the TLS template skeleton (§6.1), including cover tables, revision history and revision sheet. | DES-data §4.2 | Must | A draft for a test tender follows the skeleton; cover and revision tables are populated from RFP metadata. |
| DES-002 | Select and tailor **module-library chapters** (Master Data, Order, Terminal Operation, Inventory, System Integration, Document, Reports, Security, Audit Trail, User Interface, Multiple Language, Shipment, Commercial option, Log and Alarm) according to requirement coverage. | DES-data §4.2 | Must | Every included module is linked to at least one requirement; modules without requirements are proposed for removal. |
| DES-003 | Generate **AMB blending proposals** in both forms: full proposal (7 chapters) and short quotation letter (5 sections). | DES-data §6 | Should | Both forms can be produced from one blending tender; process-data tables are cited. |
| DES-004 | Produce the **house Table of Compliance** (E / C / CC / V / A / N / na + Clarification column, outline-level paragraph columns, "Heading" rows) and re-join paragraph-number-only rows to the specification text. | DES-data §4.3 | Must | For BAPCO, every paragraph row shows its spec text and one status; counts are computed in code. |
| DES-005 | Fill **customer/EPC formats**: EPC TBE (Compliance Code + Remarks), Statement of Deviations (commercial and technical sheets with sign-off block), Purchaser Deviation Lists (cost/schedule impact), Clarification & Deviation List, Technical Clarification List. | DES-data §5 | Must | Each training-pack template exports with only response columns changed; sign-off blocks preserved. |
| DES-006 | Detect **no-deviation tender rules** in evaluation criteria and route all issues to pre-bid TQs instead of a deviation list; warn when a deviation is drafted for such a tender. | DES-data §4.1 | Must | For BAPCO, the platform flags the rule and blocks deviation export without override. |
| DES-007 | Draft **pre-bid TQs** in the house pattern (understanding statement + request to confirm) with clause reference, and track them in the portal register format (Query Id, Posted Date, Clause Reference, Query Type, Query, Reply). | DES-data §4.4 | Must | Each TQ cites the clause; register exports to xlsx; dates normalised in code. |
| DES-008 | Handle **post-bid CRS / comment-resolution rounds**: one column per round, draft the next Yokogawa response with the thread history visible. | DES-data §4.4 | Should | A new-round column can be drafted with citations for BAPCO rounds 2–3. |
| DES-009 | Apply **tender amendments and specification revisions** (e.g. R0→R4) as a clause-level delta and refresh the compliance table. | DES-data §1 (Gulf MTP), §4.4; BR-018 | Must | Delta lists changed clauses and affected compliance rows. |
| DES-010 | Support the **intra-group bid chain**: affiliate vs YEA responsibility matrix marked internal-only; owner/assignee columns and internal routing notes stripped from customer exports. | DES-data §4.2, §4.3, §10 | Must | Customer export of a BAPCO-style proposal contains no internal matrix, owner columns or internal notes. |
| DES-011 | Option to produce **two outputs**: YEA-to-affiliate quote and the affiliate's customer-facing technical document. | DES-data §11 | Could | Pending OQ-DES-06. |
| DES-012 | **Eligibility and evaluation parsing**: mandatory pass/fail criteria (OEM status, full compliance, local presence), weighted technical/commercial scoring, CV criteria, financial soundness. | DES-data §4.1; DS-deck (Eligibility Checker) | Should | Summary lists every mandatory criterion with page reference. |
| DES-013 | **References matching**: select TMS references (list since 2000) by industry, region and solution. | DES-data §4.2; DS-deck (References Matcher) | Should | Reference chapter cites library reference items only. |
| DES-014 | **CV / credentials matching** against tender criteria (e.g. role and number of similar projects), with consent controls. | DES-data §4.1, §4.2 | Could | Matches shown for review; CV content only from the restricted credentials store. |
| DES-015 | **Terminology disambiguation**: TMS (Terminal Management) vs TMS (Transportation Management, D365); glossary per domain. | DES-data §2.9 | Must | Retrieval for a terminal tender does not return D365 transportation content. |
| DES-016 | **Multilingual sources**: deduplicate parallel EN/VN specifications; translate Russian technical requirements; handle Korean internal notes and filenames. | DES-data §9 | Should | Long Thanh EN/VN pairs indexed once; Taneco requirements extracted in English with original retained. |
| DES-017 | **Brief-only starts** (~50 % of volume): hygiene check confirming which modules the brief asks for and mandatory sizing/metadata fields. | SW-disc C1, WS-N-01 – needs confirmation | Must | A brief-only bid cannot proceed to drafting until mandatory fields are filled. |
| DES-018 | **Sizing parameters** extracted and editable: loading bays, tanks, jetties, named licences per role, performance targets (GUI/report/alert response times, utilisation), spare capacity. | DES-data §4.1; SW-disc C14 | Should | Sizing panel populated for BAPCO with citations; values feed scope text. |
| DES-019 | **Blending process data** (recipes, product specs, giveaway, component data, IDS/ILS datasheets) handled as structured tables. | DES-data §6 | Could | Tables extracted and viewable; values cited in drafts. |
| DES-020 | **Base vs option offers** (e.g. perpetual vs subscription licence; Option 1/2). | DES-data §4.2 | Should | Scope of supply can carry base and option blocks. |
| DES-021 | **Warranty, AMC and support SLAs** (severity levels, 24x7 coverage) answered from approved service content. | DES-data §4.1, §4.2 | Should | SLA requirements map to the Warranty & AMC chapter. |
| DES-022 | **Architecture overview** (ISA-95 levels, IEC 62443 zones, DMZ interface server) and **RFQ-specific Basis & Assumptions and exclusions**. | DES-data §4.2; SW-disc (re-prioritised, >80 % accuracy target on TMS samples – needs confirmation) | Should | Reviewer scores accuracy on TMS test tenders against agreed target. |
| DES-023 | **Hidden-sheet and contamination control** for compliance workbooks: hidden sheets from other projects detected, quarantined and never exported; reused clarifications from other customers flagged. | DES-data §4.3 | Must | BAPCO workbook import reports 7 hidden sheets; export contains none. |
| DES-024 | **Knowledge fallback** to public-website content for areas outside the trained portfolio, clearly marked "not yet trained". | SW-disc WS-N-03 – needs confirmation | Should | Citations from the general base carry a distinct tier badge. |
| DES-025 | **Unpriced variant** removes prices, per-diem rates and cost tables; T&C inclusion configurable. | DES-data §4.2 | Must | Unpriced export contains no rate or price values. |
| DES-026 | Role set: 3-level initiator → contributor → reviewer, configurable. | SW-disc §2 – needs confirmation | Must | Role tests pass for the DES role catalogue. |
| DES-027 | **Variant tag** on library content: owner terminal vs service terminal. | SW-disc §2 – needs confirmation | Could | Library filter and retrieval honour the variant. |
| DES-028 | **Tolerant parsing of past proposals**: custom heading styles (inherited from other projects), cover and revision tables. | DES-data §4.2, §9 | Must | All five TLS DOCX proposals parse into correct chapter trees. |
| DES-029 | RFP Finder taxonomy for DES (TAS, TMS, terminal automation, truck/rail/marine loading, tank farm, inventory, movement, blending, LPG/LNG terminal, aviation fuel farm, depot). | DES-data §11 | Could | Deferred; SW-disc says Finder not applicable for DES (needs confirmation). |

---

## 3. Knowledge bank inventory and quality

| Item | Content | Quality |
|---|---|---|
| Content library (4 folders, md + docx) | Off-site & Terminal Management; Terminal Automation; Movement Monitoring (VisaOM); Supply Chain Planning (PETRO) | Public marketing text, ~2,000 words; typos kept verbatim |
| Summary docx | Summary of the four pages | Derivative |
| Scraper script | Public-page scraper | Junk – exclude |

**Assessment:** the knowledge bank is **thin**. It contains no GS, brochures, manuals, reference list, CVs, standard answers, service descriptions or pricing. The real reusable content today is the boilerplate inside the TLS and AMB proposals (solution overview, module descriptions, execution steps, warranty/AMC).

**Gaps:** no blending content (despite 3 blending tenders); no ODMS or RMS content (RMS appears in OCP); no reference list document; no CV store; no approved house compliance positions.

**Curation needs (proposed):**
1. Extract module descriptions, solution overview, execution plan, warranty/AMC and responsibility-matrix templates from the latest TLS proposals into approved library items, reviewed by the content owner.
2. Do the same for blending (AMB) technical overview and system description.
3. Build a house **standard positions** set from the BAPCO and other compliance tables, with customer names masked.
4. Obtain TLSVP/VisaOM/blending GS, brochures, the TMS reference list and service descriptions.
5. Tag items: domain DES, product family (TAS/TMS, VisaOM, PETRO, Blending, RMS), module, variant (owner/service terminal), status, validity.
6. Remove scraper artefacts and Thumbs.db.

---

## 4. Training and test RFP inventory

No outcome tags; folder numbering has gaps (some tenders presumably withheld); no test split defined.

| # | Tender | Family | Yokogawa output present | Compliance / TQ material |
|---|---|---|---|---|
| TMS-01 | BAPCO Sitra Marketing Terminal TAS | TMS | DOCX (unpriced) | House ToC reply; 3 TQ rounds (portal register, CRS, emails, amendment) |
| TMS-02 | TBBM Maumere TAS | TMS | DOCX | None |
| TMS-03 | Gulf MTP LNG Truck Loading TAS | TMS | Customer-commented PDF only | Spec revisions R0–R4 |
| TMS-06 | Son My LNG Terminal | TMS / ICSS | None | Purchaser deviation form |
| TMS-07 | YHP Refrigerated LPG Terminal | TMS | PDF only | Purchaser deviation form |
| TMS-09 | YTLP / PetroSeraya Oil Storage Inventory System | TMS / inventory | DOCX | Customer-annotated proposal, queries |
| TMS-10 | Jurong Rock Cavern TMS | TMS | DOCX | Statement of deviations/compliance forms; scanned TQ |
| TMS-11 | Qastalani Terminal Truck Loading | TMS | PDF only | None |
| TMS-13 | Long Thanh Airport fuel farm | TMS (aviation) | DOCX | Technical clarification list (questions only) |
| TMS-15 | OCP SPH&PSA TMS & RMS (via EPC) | TMS + RMS | DOCX | EPC TBE compliance table + TQ, clarification list |
| BL-03 | Pavlodar Refinery Blending (via EPC) | Blending | PDF only | Clarification & deviation list, EPC TBE |
| BL-04 | Taneco Gasoline Blending | Blending | PDF only | None (Russian-origin requirements) |
| BL-05 | Rompetrol Petromidia Inline Blending | Blending | PDF only (quote letter + earlier revision) | None |

Complete input/output/compliance sets exist only for BAPCO and OCP (partly Jurong and Pavlodar). Proposed (architect) test candidates: BAPCO and OCP as gold-standard cases, plus one blending tender; to be confirmed (OQ-DES-02).

---

## 5. Inputs and outputs

| Input | Expected output | Pilot priority (proposed) |
|---|---|---|
| Tender pack (SOW, MR, datasheets, ITB, evaluation criteria, forms, BOQ) | Bid summary, mandatory criteria, evaluation weights, key dates | Must |
| Spec clauses | Requirement list with traceability; Table of Compliance (house or customer format) | Must |
| Ambiguities and gaps | Pre-bid TQ list with clause references | Must |
| Unresolvable gaps (where permitted) | Deviation / exception list with cost/schedule impact | Must |
| Requirements + library | TLS/AMB technical proposal DOCX | Must |
| Post-bid comments (CRS, TBE) | Draft responses per round | Should |
| Amendments, spec revisions | Delta and refreshed compliance table | Must |
| BOQ, schedule of rates | Out of pilot (pricing) | — |
| Outcome | Library update, win/loss | Should |

---

## 6. Proposal template skeletons

### 6.1 TLS (TMS/TAS) proposal – reference: BAPCO, consistent across Maumere, YTLP, Jurong, OCP

Front matter: cover tables (budgetary/firm, customer, end user, Yokogawa ref TLS-yy-nn-nnn, internal ID, validity) · revision history (Rev, Date, Status, Prepared/Checked/Approved – role labels only in exports) · revision sheet (No, Page, Section, Change log, Rev).

| # | Chapter | Sub-sections |
|---|---|---|
| 1 | Executive Summary | Introduction; Abbreviations and Definitions; Reference Documents; Project Execution Team |
| 2 | Proposed Solution Overview | System Architecture Overview (ISA-95, IEC 62443, DMZ); Proposal Basis and Assumptions; Customer Responsibility; Responsibility Matrix (**internal use only**) |
| 3 | Project Execution | Project Timeline; Execution Steps (kick-off, design-data freeze, functional design freeze, …) |
| 4 | Scope of Supply | Hardware; Software; Third-party Software; Engineering Services; Site Services (per diem); End-user Training |
| 5 | Software Warranty & Annual Maintenance Contract | Covered / not covered |
| 6 | Commercial | Price Summary; Optional Items; Per-diem Rates; Terms and Conditions (out of pilot drafting) |
| 7 | TMS Solution Overview (appendix) | Module library chapters (see DES-002) |
| opt. | About Yokogawa / Company Profile; Project Organisation; Required Inputs from Customer; Project Reference; Service after Delivery / Preventive Maintenance; Compliance to Specifications; Resumes (appendix) | Present in some proposals |

The reference product's tenant already holds a TMS template with 10 H1 sections and a Blending template with 7 (context only; Ref-product).

### 6.2 AMB blending – full proposal (reference: Taneco)

1 Executive Summary · 2 On-line Blending System Technical Overview · 3 Proposed On-line Blending System (architecture, basis & assumptions) · 4 Scope of Supply (software, hardware, engineering & services, training, support/AMC) · 5 Project Execution (methodology, schedule, responsibilities matrix, organisation) · 6 Commercial · 7 Introduction to Yokogawa On-line Blending System (order management, ratio control, property control).

### 6.3 AMB blending – quotation letter (reference: Rompetrol)

Cover (To, Ref, Subject, Final User, payment milestones, delivery, validity) · 1 Basis & Assumptions · 2 Engineering Services · 3 Scope of Supply · 4 Per-diem Rate · 5 Terms & Conditions.

---

## 7. Compliance, deviation and TQ formats

| Format | Owner | Columns (headings only) | Codes |
|---|---|---|---|
| YEA house Table of Compliance | Yokogawa | List1–3, outline levels 1–6, Paragraph, Description, E, C, CC, V, A, N, na, Clarification | E Enhancement, C Comply, CC Comply with Comments, V Variation, A Alternate, N Noted & Understood, na Not Applicable |
| EPC TBE (OCP) | EPC | S.No, Description, Compliance Code, Remarks, internal owner column; TQ sheet: S.No, Document, Description, Clarification, Reply | C, N, CE (undefined), A |
| Statement of Deviations (Jurong) | Customer | Tender Document Reference, Statement in Tender, Clarification by Bidder, Deviation, Employer's Reply, Remarks + sign-off | Free text |
| Statement of Compliance (Jurong) | Customer | PDF form | — |
| Purchaser Deviation List (Son My, YHP) | Customer | Item No, Reference Document, Description of Exception & Deviation, Effect on Base Quotation (Cost/Schedule) | Free text |
| Clarification & Deviation List (Pavlodar) | EPC | No, Document (Spec No & Clause), Subject, Deviation or Clarification, Remark | Free text |
| EPC TBE / clarification record (Pavlodar) | EPC | No, Description, Unit, Specification, Yokogawa, Engineer's Remarks, Evaluation | A Acceptable, X Not acceptable, S To be specified, NA; Yokogawa column "Confirmed", "V" |
| Technical Clarification List (Long Thanh, OCP) | Yokogawa | SN, Clarification, Reply by EPC/End User | — |
| Portal TQ register (BAPCO) | Customer portal | Query Id, Posted Date, Posted By, Clause Reference, Query Type, Message, Reply | — (contains other bidders' queries) |
| CRS (BAPCO) | Customer | SI No, Reference, Customer Query, Vendor Response (dated), Customer Response (dated), Yokogawa Response (dated) | Multi-round |

**Proposed mapping (Architect)** to internal statuses (parent §9): C → Comply; CC → Comply with clarification; N → Comply with clarification or Noted (OQ-BR-05); E → Enhancement; A → Alternative; V → Deviation; Exception → Exception; na/NA → Not applicable; CE → Requires manual check until defined (OQ-DES-04). Reviewer-side codes (A/X/S/NA) are stored as customer evaluation status, separate from Yokogawa's own status.

---

## 8. Requirement taxonomy (proposed)

From DES-data §7, with 18 categories:

| # | Category |
|---|---|
| 1 | Functional TAS operations (access/gate, order and trip, loading validations, batch control, BoL/e-FAN, split loads, manual fallback, marine and rail, tank transfers) |
| 2 | Master data and order management, multi-owner, ERP order and result |
| 3 | Inventory, reconciliation, loss/gain, custody metering, bonded storage |
| 4 | Interfaces (ERP, payment, tank gauging, historian, presets/batch controllers, card readers, ANPR, OPC DA/UA, REST/ODBC, DCS/SIS) |
| 5 | Architecture (ISA-95 levels, DMZ, redundancy, HA/DR, virtualisation, sizing, performance, spare capacity) |
| 6 | OT cybersecurity (IEC 62443, AV, backup, patching, hardening, MFA, firewalls) |
| 7 | Reports, dashboards, KPIs, alarms and events |
| 8 | HMI and UI, multi-language |
| 9 | Hardware, cabinets, labelling, power, environment |
| 10 | Codes and standards |
| 11 | Testing (FAT/IFAT/SAT), commissioning, training |
| 12 | Documentation deliverables |
| 13 | Warranty, maintenance, support SLAs, spares |
| 14 | Project execution (schedule, kick-off, organisation, responsibilities, customer scope) |
| 15 | Commercial and contractual (restricted) |
| 16 | Qualification and evaluation (OEM status, local presence, CVs, financials, local-content programmes, references) |
| 17 | HSE, code of conduct, supplier codes |
| 18 | Blending-specific (recipes, ratio and property control, analysers, giveaway, blend header, product specs) |

---

## 9. Retrieval and generation rules (proposed)

| Rule | Source |
|---|---|
| Retrieve only DES + SHARED items (domain filter in query). | BR-003 |
| Source precedence: approved module/boilerplate library > approved standard positions > product GS/brochures > past proposals (masked) > public-website general base (marked "not yet trained"). | SW-disc WS-N-03 (needs confirmation); Architect |
| Filter by product family (TAS/TMS, VisaOM, PETRO, Blending, RMS) confirmed for the bid; disambiguate "TMS". | DES-015; SW-disc C3 |
| For no-deviation tenders, compliance answers must be Comply/Noted; issues go to pre-bid TQs. | DES-006 |
| Never reuse clarifications from another customer's compliance table without masking and review. | DES-023; BR-036 |
| Internal-only content (responsibility matrix, owner columns, internal notes) excluded from customer exports. | DES-010 |
| Performance, sizing and licence figures only from the tender or approved sizing rules; otherwise "to confirm". | Architect |
| Parallel-language documents indexed once; English used for drafting, original language retained for citation. | DES-016 |
| Prices, rates and cost-to-affiliate tables never enter drafting context. | DES-025; BR-046 |
| Competitor queries from portal TQ exports excluded from drafting retrieval. | Parent §8 |

---

## 10. Open questions

| ID | Question |
|---|---|
| OQ-DES-01 | Definitive DES pilot product list: TAS/TMS, VisaOM, PETRO, Blending? Are RMS, ODMS and D365 SCM in or out? |
| OQ-DES-02 | Win/loss/no-decision tags per tender; which tenders form the test set? |
| OQ-DES-03 | Can editable sources be provided for missing or PDF-only outputs (Gulf MTP, Son My, YHP, Qastalani, blending)? |
| OQ-DES-04 | Default compliance format (house vs customer); meaning of code "CE" in the OCP TBE. |
| OQ-DES-05 | Is there a master TLS/AMB template and curated module library, or is the latest proposal cloned? |
| OQ-DES-06 | Generate the YEA-to-affiliate quote, the customer-facing document, or both? Who owns the compliance table? |
| OQ-DES-07 | How are internal notes, owner columns and internal responsibility matrices to be flagged and stripped? |
| OQ-DES-08 | Is any pricing/BOQ assistance in scope; how should priced vs unpriced versions differ (per-diem rates, T&C)? |
| OQ-DES-09 | Drawings and scanned documents: extract I/O counts and interfaces, or reference only? |
| OQ-DES-10 | Must Vietnamese and Russian sources be translated; are non-English outputs needed? |
| OQ-DES-11 | Provide the TMS reference list and CV repository; is consent in place for CV use? |
| OQ-DES-12 | Retention and sanitisation policy for .msg threads and competitor TQ data. |
| OQ-DES-13 | Is an RFP Finder needed for DES at all (many tenders arrive via affiliates/EPCs by email)? If so, which sources and keywords? |
| OQ-DES-14 | Baselines: man-days and turnaround per complexity tier; current proposal volume per year. |
| OQ-DES-15 | Confirm the DES role set (3-level, no approver) and the slides still referring to DCS. |
| OQ-DES-16 | Confirm the >80 % accuracy target for architecture, Basis & Assumptions and exclusions on TMS samples, and how accuracy is scored. |
| OQ-DES-17 | Draft Go/No-Go criteria for DES (complexity, volume, technical capability, standards) – needed in pilot? |
