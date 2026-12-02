# Database Design (Proposed)

Status: **Phase 0 proposal.** Derived from Emplay's observed data model (live API shapes, 1 Dec 2026), Yokogawa requirements and a review of Scopewright's schema. Implemented in Phase 1+ via Alembic migrations from a clean baseline. Unverified draft — engineering validates before use.

## 1. Conventions

- PostgreSQL 16, extension `pgvector` (`pg_trgm` from Phase 2 if needed). *(Updated in Phase 1, decision D-009: no `citext` or `pgcrypto`. Email uniqueness uses a functional unique index on `(tenant_id, lower(email))`.)*
- Primary keys: `uuid` (v7, time-ordered) generated in the application.
- Every business table has `tenant_id uuid NOT NULL`, `created_at`, `updated_at`, `created_by`, `updated_by`. Soft delete (`deleted_at`) only where restore is a business need (RFPs, sections, library items, templates).
- Domain-scoped tables carry `business_domain_id uuid NOT NULL` (FK) — this is the RSBM/DES isolation key.
- Enumerations stored as `text` + `CHECK` constraint (easier to evolve than PG enums), mirrored as Python `StrEnum`.
- Optimistic concurrency: `version int` on editable rows (sections, responses, templates, settings).
- All FKs indexed. Composite indexes start with `tenant_id`/`business_domain_id`.
- Append-only tables (`audit_events`, `ai_calls`) protected by a trigger that rejects UPDATE/DELETE.
- Timestamps `timestamptz` UTC; display time zone per user.

## 2. Entity overview

```mermaid
erDiagram
  TENANT ||--o{ BUSINESS_DOMAIN : has
  TENANT ||--o{ USER : has
  USER ||--o{ DOMAIN_MEMBERSHIP : "belongs to"
  BUSINESS_DOMAIN ||--o{ DOMAIN_MEMBERSHIP : ""
  APP_ROLE ||--o{ ROLE_PERMISSION : grants
  USER }o--|| APP_ROLE : has
  BUSINESS_DOMAIN ||--o{ RFP : scopes
  RFP ||--o{ RFP_FILE : "assets"
  RFP_FILE ||--o{ DOCUMENT_PAGE : parsed
  RFP ||--o{ SECTION : "requirement tree"
  SECTION ||--o{ SECTION : children
  SECTION ||--o{ SECTION_ASSIGNEE : ""
  SECTION ||--o{ RESPONSE : versions
  RESPONSE ||--o{ CITATION : ""
  RESPONSE ||--o{ COMMENT : ""
  RESPONSE ||--o{ RESPONSE_ATTACHMENT : evidence
  SECTION ||--o{ REVIEW_ACTION : "submit/approve/return"
  RFP ||--o{ COMPLIANCE_RUN : ""
  COMPLIANCE_RUN ||--o{ COMPLIANCE_VERDICT : ""
  SECTION ||--o{ COMPLIANCE_VERDICT : ""
  RFP ||--o{ EXPORT : versions
  EXPORT_TEMPLATE ||--o{ EXPORT : renders
  EXPORT_TEMPLATE ||--o{ TEMPLATE_SECTION : manifest
  RFP ||--o{ CHAT_THREAD : ""
  CHAT_THREAD ||--o{ CHAT_MESSAGE : ""
  BUSINESS_DOMAIN ||--o{ LIBRARY_ITEM : scopes
  LIBRARY_ITEM ||--o{ LIBRARY_CHUNK : ""
  LIBRARY_ITEM ||--o{ LIBRARY_ITEM_TAG : ""
  TAG_DIMENSION ||--o{ TAG_VALUE : ""
```

## 3. Tables

### 3.1 Identity, access, tenancy

| Table | Key columns | Notes |
|---|---|---|
| `tenants` | id, name, slug | Single row in Yokogawa deployment |
| `tenant_settings` | tenant_id PK, brand_name, responding_company ("Yokogawa"), logo_key, favicon_key, accent_color, sidebar_color, sender_name, sender_address, support_email, signup_domains text[], invite_only, notifications_enabled, feature_flags jsonb, version | Mirrors Emplay Tenant Settings (live) |
| `business_domains` | id, tenant_id, code (`RSBM`,`DES`), name, description, is_active | Yokogawa-specific |
| `users` | id, tenant_id, email (unique per tenant on lower(email)), display_name, version, app_role_id, is_active, is_verified, idp_subject, last_login_at | Emplay: name, email, role, isActive, lastLoginAt |
| `domain_memberships` | user_id, business_domain_id, PK(both) | Which domains a user can see |
| `app_roles` | id, tenant_id, key (`admin`,`manager`,`team_member`,`approver`), label | Emplay keys admin/creator/contributor/approver |
| `permissions` | id, key (`create_rfp`,`edit_sections`,`submit_for_review`,`approve_rfp`,`assign_sections`,`view_analytics`,`manage_users`,`export_rfp`, + Yokogawa additions), label, sort_order | |
| `role_permissions` | app_role_id, permission_id, enabled | Editable matrix (Emplay Permissions Matrix) |
| `sessions` | id, user_id, created_at, last_seen_at, expires_at, revoked_at, ip_hash, user_agent | Server-side sessions |

### 3.2 RFPs and files (Assets)

| Table | Key columns | Notes |
|---|---|---|
| `rfps` | id, tenant_id, business_domain_id, title, customer, vertical, reference_number, tender_type, brief, status, outcome, outcome_reason, due_at, due_text, owner_user_id, default_template_id, response_guidelines (≤2000), extract_started_at, version, deleted_at | Status CHECK: new, extracting, extracted, drafting, in_progress, in_review, approved, submitted. Outcome: won, lost, no_decision |
| `proposal_types` **[Phase 3 addition]** | id, tenant_id, business_domain_id, code UNIQUE(tenant, code), name, description, ai_context, sort_order, is_active | Report kinds: DES-BLENDING, DES-TMS, RSBM (D-035). Deactivated, never deleted |
| `rfp_proposal_types` | rfp_id, proposal_type_id (PK both), added_by, added_at | One or more per RFP; types may span domains (joint RFP, D-036). `rfps.business_domain_id` is the lead domain |
| `rfp_metadata` | rfp_id PK, solicitation jsonb (rfp_number, issuer_name, issuer_contact, estimated_value, evaluation_method, evaluation_weights, period_of_performance, submission_deadline_iso/text), executive_summary, compliance_requirements jsonb, open_questions jsonb, summary_generated_at | Emplay `metadata` + `brief` |
| `rfp_key_dates` | id, rfp_id, label, date_iso, date_text, source_citation jsonb, ordinal | Emplay keyDates |
| `rfp_highlights` | id, rfp_id, group_section_id, group_path, group_name, items_count, bullets jsonb [{text, type: mandatory\|good_to_have, citation}] | Emplay requirementHighlights |
| `rfp_files` | id, rfp_id, role (`main`,`tender_file`,`knowledge_base`,`reference_only`), filename, mime, size_bytes, sha256, storage_key, page_count, scan_status (`pending`,`clean`,`infected`,`failed`), parse_status, extract_quality (`ok`,`low`,`failed`), include_in_extraction bool, superseded_by_id, superseded_at, explainer, explainer_source (`ai`,`human`), explainer_confirmed_by/at, parent_file_id (zip/msg member) | Emplay Assets: main locked, tender files, roles, superseded, AI explainer |
| `document_pages` | id, file_id, page_no, text, tables jsonb, layout jsonb, ocr_used bool, tsv tsvector | Source traceability for requirements and chat |

### 3.3 Requirement tree, responses, review

*Implemented in Phase 4 (migration `0005_requirements`, additive). Differences from the proposal below: the comment table is `section_comments`; `sections` also has `number` (clause number as written), `section_type_overridden`, `needs_reapproval`, `citations` (jsonb), `extraction_anchor`, `changed_by_extraction_at`, `previous_text`, `deleted_by` and `tenant_id`; status is NULL for groups; `responses.body_text` is plain text for now (rich text with drafting in Phase 5) and review state is kept on the section; new table `rfp_extractions` (one row per RFP: status, model, counts); `extraction_snapshots.data` holds the added / changed / removed lists; `review_actions` is append-only (trigger); `response_attachments` and `citations` (response citations) arrive with Phase 5.*

| Table | Key columns | Notes |
|---|---|---|
| `sections` | id, rfp_id, parent_id, path text (e.g. `15.2.1.1.3`), depth, ordinal, node_kind (`group`,`leaf`), node_role (`requirement`,`informational`,`instruction`,`evaluation_criteria`), node_role_overridden bool, name, requirement_text, required_level (`mandatory`,`good_to_have`,null), response_format (`prose`,`yesno`,`grid`,`numeric`,`upload`,`review`), section_type (`scope`,`technical`,`compliance`,`commercial`,`legal`,`security`,`quality`,`safety`,`delivery`,`training`,`support`,`admin`,`submission`,`timeline`,`pricing`,`evidence`,`other`), status, confidence, target_date, source (`extracted`,`manual`), source_file_id, source_page_from/to, source_anchor jsonb, extraction_key text, version, deleted_at | Status CHECK: pending, queued, generating, drafted, submitted, changes_requested, approved, acknowledged, confirmed, failed. **UNIQUE(rfp_id, extraction_key)** prevents duplicates on re-extraction |
| `section_assignees` | section_id, user_id, role (`owner`,`contributor`,`reviewer`), assigned_by, assigned_at; PK(section_id,user_id,role) | Partial unique index: one owner per section |
| `responses` | id, section_id, version_no, parent_response_id, body (rich text JSON) , body_text, origin (`ai_draft`,`ai_refine`,`human`,`library_seed`), refine_instruction, confidence, is_current, review_state (`draft`,`submitted`,`approved`,`changes_requested`), created_by | UNIQUE(section_id, version_no); one `is_current` per section (partial unique) |
| `citations` | id, response_id, source_kind (`library_chunk`,`rfp_page`,`clarification`), library_chunk_id, document_page_id, snippet, locator jsonb | Every AI claim must cite |
| `comments` | id, response_id, section_id, author_id, body, parent_comment_id, resolved_by, resolved_at | Threads, resolve |
| `response_attachments` | id, response_id, file storage_key/metadata, library_item_id (nullable), uploaded_by | Evidence (Yokogawa "linking assets to requirements") |
| `review_actions` | id, section_id, response_id, action (`submit`,`approve`,`request_changes`,`reopen`,`override`), actor_id, comment, created_at | Review history; immutable |
| `extraction_snapshots` | id, rfp_id, created_by, manual_sections jsonb, responses_map jsonb, dismissed_at | Emplay "sections/snapshot" + restore after re-extract |
| `extraction_findings` | id, rfp_id, kind (`possibly_missed_sentence`,`open_question`), file_id, page_no, text, status (`open`,`dismissed`,`added`) | Emplay completeness banner |

### 3.4 Compliance

*Implemented in Phase 6 (migration `0007_compliance`, additive). Differences: the customer-facing statement and the skip flag live in `compliance_rows` (one per requirement: code, vocabulary, remark, impact, code source, set by / at, verification, verified by / at, verified response id, comment); `compliance_verdicts` keep history (latest per section is current; `response_id` = assessed answer, stale when it differs; `downgraded` marks the evidence rule); `compliance_runs` hold section ids / done / failed / override reason; `rfp_compliance` stores the RFP's vocabulary; vocabularies have `is_default` (one per domain), `is_active`, `is_system`. Evidence: `section_evidence` (library item or stored file, note, soft removal) instead of `response_attachments`; `sections.evidence_required` (null = automatic).*

| Table | Key columns | Notes |
|---|---|---|
| `compliance_runs` | id, rfp_id, status, started_by, started_at, finished_at, totals jsonb | Stats computed in code from verdicts |
| `compliance_verdicts` | id, run_id, section_id, response_id, ai_status (`fully_compliant`,`partially_compliant`,`non_compliant`,`missing`,`requires_manual_check`,`not_applicable`), risk (`high`,`medium`,`low`), reason, suggested_fix, is_skipped, is_stale | Emplay assessment |
| `compliance_statements` | id, section_id, vocabulary_id, code (e.g. `C`,`CC`,`V`,`A`,`N`,`E`,`NA`), remark, verification_status (`pending_verification`,`verified`,`rejected`), verified_by, verified_at, evidence_count | Customer-facing compliance/deviation statement (Yokogawa) |
| `compliance_vocabularies` | id, business_domain_id, name, codes jsonb [{code,label,maps_to_internal}] | E/C/V/A/N house set; customer-specific sets |

### 3.5 Content library

*Implemented in Phase 5 (migration `0006_content_library`, additive). Differences: approval (`draft/approved/outdated`) and indexing status are separate columns; versions use `root_id` / `superseded_by_id`; `library_pages` keeps page text for preview; `library_chunks.embedding` is `vector(1024)` (bge-m3) with one HNSW cosine index plus SQL domain filter; `tsv` is a generated `simple` tsvector; new tables `rfp_guidelines`, `domain_guidelines`, `draft_runs`, `response_citations`; `responses` gained AI columns (gaps, unsupported, confidence, model, refine instruction, guideline version, dropped citations, seed item); `sections.draft_error`. `ingestion_jobs` is covered by the generic `jobs` table.*

| Table | Key columns | Notes |
|---|---|---|
| `library_items` | id, tenant_id, business_domain_id, is_shared, shared_approved_by/at, name, source (`upload`,`corpus`,`rfp_publish`), sub_folder, relative_path, kind, format, storage_key, sha256 UNIQUE(tenant, domain, sha256), size_bytes, status (`uploaded`,`processing`,`indexed`,`failed`,`outdated`,`archived`), version_no, supersedes_id, notes, rating, template_status, indexed_at, embedding_model | Emplay item fields + domain + versioning |
| `library_chunks` | id, item_id, business_domain_id (denormalised), is_shared, ordinal, heading_path, page_from, page_to, text, tsv tsvector, embedding vector(N) | **Partial HNSW index per domain**; GIN on tsv |
| `tag_dimensions` | id, tenant_id, key (`content_type`,`industry`,`product_l1`,`product_l2`,`usage_outcome`, + `solution_area`,`region`…), label, is_hierarchical | Emplay Tag Vocabulary |
| `tag_values` | id, dimension_id, business_domain_id nullable, parent_value_id, value, sort_order | L2 → L1 parent |
| `library_item_tags` | item_id, tag_value_id, source (`ai`,`human`) | |
| `library_item_proposal_types` (planned, Phase 5) | item_id, proposal_type_id | Items apply to one or more proposal types (e.g. Blending only); retrieval filters by the RFP's types (D-034) |
| `ingestion_jobs` | id, kind (`single`,`folder`,`retag`,`reindex`), status, counts jsonb, report_key | Emplay ingest jobs |

### 3.6 Export

| Table | Key columns | Notes |
|---|---|---|
| `export_templates` | id, tenant_id, business_domain_id, is_shared, family_id (versions of one template), version_no, supersedes_id, name, description, proposal_type_codes[], filename, size_bytes, sha256, storage_key, status (`needs_review`,`ready`,`failed`,`unsupported`), analysis_error, archetype (`skeleton`,`master`), styles jsonb (heading style per level, body, list, table), boilerplate jsonb ([{text, reason, strip}]), settings jsonb (chapter title, quote requirement, compliance, refresh TOC), warnings jsonb, is_active (one per family), is_default (partial unique per tenant + domain), analysed_at, accepted_by/at, archived_at/by, version | Emplay Export Templates + domain / version / activation *(Phase 9, migration 0011)* |
| `template_sections` | id, template_id, ordinal, heading_text, heading_level, style_name, body_chars, subheadings jsonb, guidance, guidance_source (`title`,`ai`,`human`), fill_mode (`synthesise`,`keep`,`placeholders_only`,`responses`), is_optional, is_excluded, requirement_types[], edited | Manifest; one row per top-level heading |
| `template_placeholders` | id, template_id, token (e.g. `<<Customer>>`, `sdt:<tag>`), label, binding (`rfp.title`,`rfp.customer`,`rfp.reference_number`,`rfp.vertical`,`rfp.due_date`,`rfp.owner`,`rfp.domain`,`today`,`actor.name`,`export.version`,`ask`,`constant`,`remove`), constant_value, occurrences, edited; unique (template_id, token) | |
| `exports` | id, tenant_id, rfp_id, kind (`proposal`,`questionnaire`), version_no (per RFP), template_id, template_name, template_version_no, template_sha256, source_file_id (questionnaire), status (`queued`,`rendering`,`ready`,`failed`), pdf_status (`none`,`pending`,`ready`,`failed`,`unavailable`), options jsonb, values jsonb (placeholder values used), validation jsonb, override_reason, override_by, docx_key, pdf_key, xlsx_key, output_sha256, stats jsonb, snapshot jsonb (requirements, answer ids / versions, codes, synthesis inputs), error, published_item_id, job_id, created_by/at, finished_at, deleted_at/by | Export versions + validation / override audit + input snapshot |

### 3.7 Chat, settings, analytics, audit

| Table | Key columns |
|---|---|
| `chat_threads` | id, rfp_id, user_id, title, created_at *(Phase 8, migration `0010`: + tenant_id, updated_at, deleted_at)* |
| `chat_messages` | id, thread_id, role (`user`,`assistant`), content, citations jsonb, ai_call_id *(implemented: status ok/not_found/failed, tool, paragraphs, citations, unsupported, items (tool rows), dropped_citations, model, error, created_by — metering stays in `ai_calls`)*. Migration `0010` also adds `document_pages.tsv` (generated, GIN). |
| `eval_criteria_sets` | *(Phase 10, migration `0012`)* id, tenant_id, business_domain_id, version_no, is_current (partial unique: one current set per domain), note, created_by, created_at |
| `eval_criteria` | id, set_id, name, description, weight numeric(5,2), min_score, max_score, color, sort_order |
| `eval_pillars` | id, criterion_id, name, description, sort_order |
| `rfp_scorecards` | *(Phase 10)* rfp_id PK, set_id (criteria version scored on), scores jsonb {pillarId: {score, rationale, source human/ai}}, total, decision (undecided/bid/no_bid), notes, ai_model, version, updated_by, updated_at. `rfps` gains outcome_reason_code, outcome_competitor, outcome_price_position |
| `jobs` | id, type, status, progress, payload jsonb, result jsonb, error, idempotency_key UNIQUE, rfp_id, created_by, started_at, finished_at |
| `ai_calls` (append-only) | id, request_id, task (skill name), model, tier, input_tokens, output_tokens, cache_read_tokens, cost_usd, latency_ms, status, rfp_id, user_id, business_domain_id, redaction_count, policy_verdict — **no prompt/response content** |
| `notifications` | id, user_id, kind, payload jsonb, read_at, emailed_at | *Implemented in Phase 7 (migration `0008`): tenant_id, kind (6 values), title, body, link, rfp_id, section_id, actor_id, created_at, read_at, email_status (pending/sent/skipped/failed), emailed_at, email_error. Migration `0009`: kinds + due_soon / overdue, email_message_id (Mandrill id); new tables `notification_preferences` (user_id PK, email_enabled, email_kinds_off text[], reminders_enabled) and `due_reminders` (section, user, kind, due_on — unique, so a reminder is sent once).* |
| `audit_events` (append-only) | id, tenant_id, actor_id, action, entity_type, entity_id, business_domain_id, before jsonb, after jsonb, ip_hash, request_id, created_at |
| `feedback` | id, user_id, category, rating, body, page |

## 4. Key constraints and invariants

1. `sections.rfp_id` and `rfps.business_domain_id` define the domain of everything beneath an RFP; queries join through `rfps` and filter by the user's domains.
2. `UNIQUE (rfp_id, extraction_key)` — `extraction_key` = hash(source file sha256 + normalised path + normalised heading + requirement text fingerprint). Re-extraction upserts by key, so no duplicates; removed requirements are soft-deleted and their responses retained in a snapshot (Emplay "restore").
3. Exactly one current response per section (partial unique index on `(section_id) WHERE is_current`).
4. Exactly one owner per section (partial unique on `section_assignees(section_id) WHERE role='owner'`).
5. Library chunk `business_domain_id` must equal its item's (trigger or application check + test).
6. RFP status transitions validated by a deterministic state machine in code; invalid transitions → 409.
7. Compliance and dashboard figures are computed by SQL aggregates, never stored as AI output.

## 5. Indexes (initial)

- `sections (rfp_id, parent_id, ordinal)`, `sections (rfp_id, status)`, `section_assignees (user_id)`.
- `responses (section_id) WHERE is_current`.
- `library_chunks USING hnsw (embedding vector_cosine_ops) WHERE business_domain_id = '<RSBM>'` and one for DES (created per domain by migration/seed), plus `GIN (tsv)`.
- `document_pages USING GIN (tsv)` for RFP-scoped chat retrieval.
- `audit_events (entity_type, entity_id, created_at)`, `ai_calls (created_at)`, `ai_calls (rfp_id)`.
- `rfps (tenant_id, business_domain_id, status, due_at)`.

## 6. Migration and data safety policy

- Clean Alembic baseline in Phase 1; one migration per change; reviewed SQL; reversible where practical.
- **No destructive migrations (drop/rename column/table, data rewrites) without explicit approval.** Expand → migrate → contract pattern.
- Seed data: domains RSBM/DES, app roles + default matrix (Emplay values), permissions, tag dimensions with Yokogawa-relevant values, eval criteria — all fictional/test content in dev.
- No real customer tender documents in fixtures or repository.
