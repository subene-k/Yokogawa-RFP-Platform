# AI Workflow (Proposed)

Status: **Phase 0 proposal.** AI "skills" are modelled on the skills Emplay names in its UI (extract-rfp-requirements, derive-key-dates, derive-requirement-highlights, rfp-generator, rfp-refine-response, assess-compliance, chat, explainer note, auto-tag, template manifest analysis), adapted for Yokogawa's RSBM/DES needs. Unverified draft — prompts, thresholds and models must be validated with evals before release.

## 1. Principles

1. **All model calls go through the AI Gateway.** No other component holds model credentials or has model egress.
2. **Model proposes, code decides.** The model returns structured JSON validated against a schema; numbering, IDs, dates, statuses, permissions, scores and counts are computed deterministically.
3. **Grounded or flagged.** Every factual statement in a generated response must cite a retrieved passage (library chunk or RFP page). Unsupported content is marked as a gap, never silently asserted. Citations to passages that were not supplied are dropped and the response is flagged.
4. **Domain-scoped retrieval.** An RFP's domain (RSBM or DES) determines the retrieval scope: that domain + explicitly SHARED items only, enforced in SQL.
5. **Humans decide.** AI outputs are drafts. Approval, compliance verification and export are human actions with audit.
6. **Untrusted input.** Tender documents and library content are treated as untrusted data, wrapped and delimited in prompts; injection-style instructions inside documents are neutralised.
7. **Measure.** Each skill has an evaluation set and a regression threshold before changes ship.

## 2. AI Gateway

```mermaid
sequenceDiagram
  participant S as API / Worker (skill)
  participant G as AI Gateway
  participant P as Policy (PII + injection)
  participant M as Claude (approved endpoint)
  S->>G: POST /v1/complete {skill, tier, domain, rfp_id, user_id, messages, schema}
  G->>G: authenticate service identity, check egress allow-list, rate limit
  G->>P: redact PII (reversible placeholders), neutralise injection, wrap untrusted docs
  P-->>G: sanitised request + verdict
  G->>M: request (prompt caching on stable context)
  M-->>G: response
  G->>G: validate JSON schema, verify citation ids, restore placeholders if policy allows
  G->>G: meter tokens/cost, append content-free ai_calls record
  G-->>S: result + usage + policy verdict
```

| Gateway feature | Detail |
|---|---|
| Model tiers | **Decided (D-040):** `heavy` → Claude Opus 5.5, effort high (RFP summary, requirements extraction, compliance, drafting); `standard` → Claude Sonnet 5.5, effort medium (refine one response, chat, key dates); `light` → Claude Haiku 5.5, effort low (explainer notes, tagging, classification). The gateway maps each skill to its tier (`yrfp_gateway/models.py`); tier and per-skill overrides are configuration. Server-side refusal fallback only on Opus/Sonnet 5.5 (Haiku 5.5 has none). **Testing phase: mock provider only (D-039).** |
| Structured output | JSON schema per skill; retry once on schema failure; then fail the job item visibly |
| PII | Presidio + regex fallback; never-redact list (product names, model codes like CENTUM VP, standards); fail closed in prod if redaction unavailable |
| Injection defence | Normalisation, hidden-character strip, delimiter neutralisation, classifier/heuristic score → flag (not silently block) with review path |
| Metering | input/output/cached tokens, cost, latency per skill/user/RFP/domain → powers Usage dashboard (real data) |
| Logging | No prompt or document content in logs; content-free verdicts only |

## 3. Ingestion (RFP files and library documents)

| Step | Deterministic / AI | Detail |
|---|---|---|
| Validate & scan | Deterministic | Magic bytes, size, archive guards, ClamAV |
| Normalise | Deterministic | `.doc/.xls/.ppt` → OOXML in sandbox; `.zip/.msg/.eml` unpacked into child files |
| Parse | Deterministic | Layout-aware text, headings, tables, page map; OCR on image-only pages |
| Drawings / scans | AI (vision, on demand) | Describe architecture diagrams/P&IDs only when needed (cost control) |
| Explainer note | AI `light` | One-paragraph description of each tender file (Emplay "AI draft · Confirm · Edit") |
| Library: chunk | Deterministic | Structure-aware chunks (~800–1,200 tokens, 10–15% overlap), tables kept intact, heading path + page range kept |
| Library: embed | Embedding model via gateway | Multilingual model, fixed dimension, stored with model id |
| Library: auto-tag | AI `light` | Picks one value per dimension **from the vocabulary only** or leaves blank (Emplay rule) |

## 4. Requirement extraction (`extract-rfp-requirements`)

*Implemented in Phase 4 (`backend/src/yrfp/requirements/`): chunking and flat schema D-044, upsert D-042, automatic first run and deterministic completeness check D-041. Steps 1–6 below are in place; step 7 (addendum precedence) is not yet.*

1. Inputs: main document + files ticked "include in extraction"; RFP domain; response guidelines.
2. Chunk by document structure (≈25 pages per call with heading context carried over).
3. Model returns, per node: heading text, parent heading, verbatim requirement text, page refs, node role (requirement / informational / instruction / evaluation criteria), required level (mandatory / good-to-have, from "shall/must/should/may"), response format (prose/yesno/grid/numeric/upload/review), section type (category), confidence.
4. Code builds the tree, assigns paths (`3.1.12`), dedups, orders, computes `extraction_key`, assigns the RFP owner as default owner, auto-acknowledges informational leaves.
5. **Completeness check (deterministic):** scan parsed text for sentences containing shall/must/required not covered by any extracted requirement → findings list ("24 sentences may be missing — Show them"), user can add or dismiss.
6. **Re-extraction:** snapshot manual sections + responses → upsert by `extraction_key` → soft-delete vanished nodes → offer restore. Never duplicates.
7. Clarifications/addenda **[Y]**: a file marked as addendum can supersede clauses; affected sections are flagged "changed by addendum" for review (Emplay shows addendum explainer only; precedence logic is a Yokogawa need — see open questions).

## 5. Summary derivation

| Skill | Output | Rules |
|---|---|---|
| `derive-executive-summary` | 150–250-word bid-strategy summary | Cites pages; no invented facts |
| `derive-solicitation` | RFP number, issuer, contact, type, vertical, estimated value, evaluation method/weights, period, submission deadline (text + ISO) | Missing → "Not stated"; date parsing in code |
| `derive-key-dates` | List of milestones (label, date text, ISO if parseable) | Refreshable; timestamped |
| `derive-requirement-highlights` | Per L1 section: key requirement bullets with mandatory/good-to-have | Counts of sub-sections from code |
| `derive-compliance-requirements` | Certifications/standards/regulations bullets | Each with citation |

## 6. Response generation (`rfp-generator`) and refinement

*Implemented in Phase 5 (`backend/src/yrfp/drafting/`, `library/`): hybrid retrieval and embeddings D-048, guidelines D-049, grounded-or-flagged drafts D-052, retrieval scope D-053. Drafting uses the heavy tier (Opus 5.5) per D-040, refinement the standard tier. Assumptions and compliance hints in the output, and a separate reranker, are not implemented yet.*

```mermaid
flowchart LR
  A[Section requirement + context<br/>parent headings, format, guidelines] --> B[Query builder<br/>requirement + key terms + standards]
  B --> C[Hybrid retrieval<br/>domain-scoped FTS + vector, RRF]
  C --> D[Rerank + dedupe<br/>top-k passages, ≤2 per item]
  D --> E[Generate draft<br/>standard tier, JSON: body, citations, gaps, confidence]
  E --> F{Citation check<br/>code}
  F -->|ok| G[Save version N<br/>status drafted]
  F -->|unsupported claims| H[Save with gap flags<br/>'No sources — verify before approving']
```

- Inputs also include: RFP response guidelines (≤2000 chars, injected verbatim — Emplay), tenant "responding company" (Yokogawa), domain style guide, previous approved answers to similar requirements (library matches).
- Output JSON: `body` (rich text/markdown incl. tables), `citations[] {passage_id, snippet}`, `gaps[] {what_is_missing, suggested_source}`, `assumptions[]`, `confidence 0–100`, `compliance_hint` (suggested code).
- Format handling: `yesno` → explicit Yes/No + justification; `grid` → table; `numeric` → value + unit + basis; `upload` → checklist of required documents and matching library evidence; `review` → summary of acknowledgement.
- **Refine** (`rfp-refine-response`): instruction + current version → new version (current stays in history).
- **Bulk draft**: queue of pending leaves processed in batches (Emplay: batches of 3), pausable, per-item failure isolated.
- **Never** invent product features, certifications, project references or numbers; if retrieval returns nothing relevant, the draft states the gap.

## 7. Compliance assessment (`assess-compliance`)

*Implemented in Phase 6 (`backend/src/yrfp/compliance/`): two layers D-059, score and code rules D-060, vocabularies D-061, export D-062. Heavy tier (Opus 5.5) per D-040, batches of 6 requirements, small schema (D-038). Not yet: retrieval of extra evidence during assessment (the model sees the answer, linked evidence names and the citation count), the DES TMS-01 "no deviations" eval case, deviation-list generation into the customer's own template.*

- Gate: every requirement leaf has at least one response (Emplay rule); Admin override audited.
- Per section, the model compares requirement vs current response (+ cited evidence) and returns `status` (fully / partially / non-compliant / missing / requires_manual_check / not_applicable), `risk` (high/medium/low), `reason`, `suggested_fix`.
- Structural constraints (page limits, formats) → `requires_manual_check`.
- **Unsupported ≠ compliant:** a response with no evidence citation for a mandatory technical claim cannot be rated `fully_compliant` (code-enforced downgrade to `requires_manual_check`).
- Score and counts computed in code: score = (fully + 0.5 × partially) / assessable × 100 (Emplay formula); stale verdicts flagged when the response changes after assessment.
- **Customer-facing statement [Y]:** separately, the model suggests a code from the domain's compliance vocabulary (e.g. Yokogawa E/C/CC/V/A/N/NA or customer format) with remark; a human verifies (`pending_verification → verified`). Exported as the Table of Compliance / Deviation List.

## 8. Chat

- Scope: current RFP's parsed pages + sections/responses + domain library (+ SHARED). Never other RFPs.
- Retrieval: hybrid over `document_pages` (RFP) and `library_chunks` (domain), then answer with citations; if not found, say so.
- Tools (deterministic queries the model can request): list unanswered requirements, list mandatory requirements, list missing evidence, compliance gaps, key dates — answered from the database, not from model memory.
- Threads per user per RFP; history retained; access re-checked per message.
- *Implemented in Phase 8 (D-075–D-078):* labels `P` (tender pages, full text), `Q` (requirements), `L` (library, hybrid); no sources → "not found" without an AI call; invalid citations dropped, unsourced paragraphs flagged; quick actions unanswered / mandatory / gaps & missing evidence / key dates answered from the database; `chat` skill on Sonnet 5.5; answers returned whole (no streaming).

## 9. Export template analysis and rendering

1. **Analyse template (AI `light` + deterministic):** parse DOCX headings, styles, content controls, placeholders (`<<...>>`, `<...>`, `{{...}}`); model proposes section guidance and placeholder bindings; Admin reviews/edits manifest (Emplay "Review manifest → Save & Accept").
2. **Readiness validation (deterministic):** unanswered, pending review, unapproved, non-compliant mandatory, missing evidence, missing required template sections → report; blocking unless authorised override (reason + audit).
3. **Render (deterministic + AI only for `synthesise` sections):** fill placeholders; for each template section by fill mode — keep template content / placeholders only / synthesise from approved responses (AI, cited); append "Response to Customer Requirements" chapter (one heading per requirement, using the template's heading/body/table styles); optional compliance matrix; refresh TOC/fields; DOCX (+ PDF).
4. **Fidelity tests:** golden-file comparison of styles, headers/footers, numbering, section breaks, images on Yokogawa sample templates (fictionalised).

*Implemented in Phase 9 (D-080–D-086):* analysis is deterministic (headings by outline level, so custom heading styles work; placeholders `<<…>>`, `«…»`, `{{…}}`, `[[…]]` and tagged content controls in body, headers and footers; instructions to the author; binding suggestions); AI guidance per chapter is **on demand** (`template-analysis`, light tier). Readiness is deterministic and frozen in a snapshot. `synthesise` chapters use `export-synthesise` (standard tier, Sonnet 5.5) with only the RFP's **approved** answers of the mapped requirement types (all approved answers when none is mapped); no AI → template text kept and reported. Prices are never generated (commercial chapters default to "keep", optional). PDF: LibreOffice in the worker refreshes the table of contents first; the DOCX asks Word to refresh fields on opening. Golden tests run on three fictional masters (TMS, Blending, RSBM A1.1); the real Yokogawa masters are still needed (Q-23).

## 10. Evaluation plan

| Skill | Dataset (from training packs, anonymised where needed) | Metrics | Initial gate (proposed) |
|---|---|---|---|
| Extraction | 4 DES + 4 RSBM tenders with hand-checked requirement lists | Recall of mandatory requirements, precision, page-ref accuracy | Recall ≥ 0.90, page accuracy ≥ 0.95 |
| Summary | Same tenders | Field accuracy (deadline, issuer, RFP no.), "Not stated" correctness | ≥ 0.95 on hard fields |
| Retrieval | 50+ Q→passage pairs per domain | Recall@5, MRR, **cross-domain leakage = 0** | Recall@5 ≥ 0.8 |
| Drafting | Past Yokogawa answers (training split) | Human rubric (correctness, coverage, citation validity), unsupported-claim rate | Unsupported claims ≤ 2% |
| Compliance | BAPCO + other compliance tables (C/N/CC/V) | Agreement with Yokogawa's actual codes vs "always comply" baseline | Must beat baseline significantly |
| Chat | 30 questions per RFP | Answer correctness, citation validity, refusal when absent | ≥ 0.85 |

Workshop decks request an 80/20 train/test split of past RFPs; actual folders are ~67/33 and lack win/loss tags — see `OPEN_QUESTIONS.md`.

## 11. Local model, routing and token use (D-089, D-090, D-093)

- **Where each task runs (gateway provider `hybrid`)**: light and standard skills on the local model (Qwen3 4B in the
  `ollama` service); heavy skills on Claude with fallback to the local model when Claude cannot answer. Images and
  prompts larger than the local context (16k tokens) go to Claude.
- **Claude models**: profile `dev` (Claude Haiku 5.5 for every tier) in dev / test, `production` (D-040) in staging /
  prod; each tier configurable by environment.
- **Tests**: backend tests use an in-process fake gateway; browser tests that need AI use the mock provider with
  realistic fictional fixtures. No test calls a paid API.
- **Token savings**: local first; gateway response cache for deterministic tasks; Claude prompt caching of documents;
  medium thinking effort for heavy tasks except extraction; tight output caps; local thinking off.
- **Visibility**: Settings → AI Usage (tokens, cost, provider, task, model, day, budget).

