# Phase 5 — Content Library & AI Drafting: Completion Report

| | |
|---|---|
| Date | 2 December 2026 |
| Branch | `phase/5-content-library` (pushed to the private GitHub repository). Phase 4 is frozen on `main`, tag `phase-4-frozen`. |
| Status | **Delivered — awaiting your testing and approval.** Phase 6 has not been started. |
| AI usage | Drafting, refinement and tagging ran on the **mock provider only** (D-039); no billed calls in this phase. Embeddings use the **self-hosted bge-m3** model (your choice; no external service, no cost per call). |

> All code and configuration are unverified structural drafts. The engineering team stays accountable for validation, SAST and sandbox testing before any merge to staging or production.

## 1. Before Phase 5: Phase 4 open cases (closed, Phase 4 frozen)

See `PHASE_4_REPORT.md` §12. In short: one live extraction check passed (schema accepted, 11/11 obligations found, US$0.052); owners may approve their own answers (D-045); removing a team member releases their section assignments; the 2,000-row grid now renders in 0.39 s (was 1.3 s). Phase 4 was then merged to `main` and tagged `phase-4-frozen`.

## 2. Features implemented

| Area | Delivered |
|---|---|
| **Embeddings (D-048)** | New **`embedder` service** runs **BAAI bge-m3** (MIT, multilingual, 1024 dimensions) on CPU. Only the AI Gateway can call it (`/v1/embed`, service token); text is masked like other AI calls. The 2.2 GB model is downloaded once into a Docker volume. Tests use a deterministic mock embedder (refused in production). |
| **Content Library** | **Upload** single files, **folders** (structure kept) or **ZIP archives** into one of your domains, optionally for specific **proposal types** (DES - Blending / DES - TMS / RSBM; no type = the whole domain). Files are validated, virus-scanned, read (OCR for scans, LibreOffice for legacy Office), split into passages (~3,500 characters, overlap, page range and heading kept), embedded and **AI-tagged** (light tier, Haiku 5.5) from the vocabulary only. Identical files in a domain are skipped. **Approval states** draft → approved → outdated; **versions** (new upload supersedes the old one); **archive / restore**; **re-index / re-tag**; **preview** pages; download. **Share with all domains** (Admin, reason required, audited). Every list, search and retrieval is filtered by domain in SQL. |
| **Search** | **Hybrid**: Postgres full-text (works for any language) + bge-m3 vector similarity, fused by reciprocal rank, at most two passages per item. "Search content" tab in the library; "Approved only" shows what drafts may use. |
| **Tag vocabulary (D-050)** | Seeded for Yokogawa (content type, industry, product/solution with RSBM- or DES-only values, outcome, region). Settings → **Tag Vocabulary** page: add values (all domains or one) and deactivate them. AI suggestions outside the vocabulary are discarded; human tags are never overwritten. |
| **AI drafting (D-052, D-053)** | **Draft with AI / Regenerate** on a requirement (heavy tier, Opus 5.5): retrieves only **approved, current** library content of the RFP's domains you belong to plus shared content, matching the RFP's proposal types; passages are labelled L1…Ln and the model must cite them per paragraph. Code **drops citations to passages that were not supplied** (counted) and **flags paragraphs without a source** ("No sources — verify before approving"). With nothing to go on, the draft states the **gap** — no invented content. Each draft shows its references, gaps, confidence, model and the guideline version used. Runs in the worker; the page shows "Queued / AI is drafting…" and updates itself; a failure is shown on the section and the previous status is kept. |
| **Refine** | "Ask AI to refine, expand or rephrase" (standard tier, Sonnet 5.5), Ctrl+Enter; keeps or updates the citations; new version. |
| **Library matches** | "Relevant library content" on each requirement (past answers first) with **Use as starting point** (a new, fully cited version). |
| **Publish to library** | An approved answer can be published as a library **draft** (kind "answer", typed like the RFP) for curators to approve. |
| **Bulk draft** | **Draft all pending (N)** on the Requirements grid, one section after another, with progress and **Pause / Resume**; one failing section never stops the others. |
| **Response guidelines (D-049)** | RFP **Settings** tab: up to 2,000 characters with quick-add snippets, versioned, sent to every later draft and refine as a separate `<guidelines>` section. **Default guidelines per domain** (Tenant Settings) are copied into new RFPs of that domain only. |

## 3. Files created

- **Embedder:** `embedder/pyproject.toml`, `embedder/src/yrfp_embedder/app.py`, `embedder/tests/test_embedder.py`, `infra/docker/embedder.Dockerfile`
- **Gateway:** `gateway/src/yrfp_gateway/embeddings.py`
- **Backend:**
  - `src/yrfp/models/library.py`, `alembic/versions/0006_content_library.py`
  - `src/yrfp/library/{__init__,ingest,search,service,schemas,router}.py`
  - `src/yrfp/drafting/{__init__,service,router}.py`
  - `tests/test_library.py`, `scripts/docker_library_check.py`
  - `scripts/seed_large_tree.py` (Phase 4 open case: grid performance data)
- **Web:**
  - `src/pages/library/{ContentLibraryPage.tsx,library.api.ts}`
  - `src/pages/admin/LibrarySettingsCards.tsx` (Tag Vocabulary page, default guidelines)
  - `src/pages/rfps/RfpSettingsTab.tsx`
  - `src/test/drafting.test.tsx`, `e2e/library-drafting.spec.ts`, `e2e/grid-performance.spec.ts`
- **Docs:** this report

## 4. Files modified (dependency check done first)

| File | Change | Impact on frozen phases |
|---|---|---|
| `gateway/src/yrfp_gateway/{app,providers,schemas,policy}.py`, `gateway/pyproject.toml` | `/v1/embed`, embedder settings, mock draft / refine / auto-tag, `httpx` declared | Additive. Drafting skills may restore masked contact details in their output, like the summary (policy list extended) |
| `backend/src/yrfp/ai/client.py` | `embed()` through the gateway, metered in `ai_calls` (skill `embed`) | Additive |
| `backend/src/yrfp/models/requirements.py` | Nullable / defaulted AI columns on `responses`; `sections.draft_error` | Phase 4 tables, additive columns (migration 0006) |
| `backend/src/yrfp/requirements/{schemas,service,router}.py` | Answer versions expose citations, gaps, unsupported paragraphs, confidence, model, guideline version; section shows draft errors; detail says whether AI is on | Additive fields; all Phase 4 tests pass unchanged |
| `backend/src/yrfp/rfps/service.py` | New RFPs copy their domain's default guidelines | Frozen Phase 2 `create_rfp`: one additive call. Phase 2 tests pass |
| `backend/src/yrfp/iam/catalog.py`, `seed.py` | Tag vocabulary seed (idempotent) | Additive |
| `backend/src/yrfp/summary/processing.py`, `worker/tasks.py` | Library indexing, section draft and bulk draft tasks | Additive |
| `backend/src/yrfp/main.py`, `models/__init__.py`, `tests/conftest.py` | Routers, models, test cleanup | Additive |
| `infra/docker/compose.yml`, `.env.example` | `embedder` service + `models` volume; gateway embed settings | — |
| `.github/workflows/ci.yml` | Embedder job (lint, types, tests) | — |
| Web: `RfpDetailPage`, `RequirementsTab`, `SectionDetailPage`, `requirements.api.ts`, `TenantSettingsPage`, `navigation.ts`, `router.tsx`, `api/types.ts`, `schema.d.ts` | Settings tab live; Draft all pending + progress; AI panel on the section page; Content Library and Tag Vocabulary pages live | **Phase 1 browser test updated**: it checked that Content Library showed "Scheduled for Phase 5"; it now checks Assignments ("Phase 7") |
| `docs/*` | Decisions D-048…D-053, open questions Q-45…Q-47 (Q-03 embedding hosting resolved), API / DB / AI workflow / permissions / architecture notes, roadmap status, README | — |

## 5. Database changes

Migration **`0006_content_library`** is additive and was applied to the Docker database, which already held 45 RFPs (backup taken first), with no issues:
- New tables:
  - `library_items` (one owning domain NOT NULL, SHARED flag, approval, index status, versions, file or answer text; unique SHA-256 per domain);
  - `library_item_proposal_types`, `library_pages`;
  - `library_chunks` (text, generated full-text vector, `vector(1024)` embedding, HNSW cosine index);
  - `tag_dimensions`, `tag_values`, `library_item_tags`;
  - `rfp_guidelines`, `domain_guidelines` (≤ 2,000 characters, DB check);
  - `draft_runs`, `response_citations`.
- New columns: AI fields on `responses` (defaults for existing rows); `sections.draft_error`.
- The seed added the tag vocabulary (36 values).

## 6. API changes (additive)

Library: `GET/POST /library/items`, `GET/PATCH /library/items/{id}`, `POST /library/items/{id}/archive|restore|reindex|retag|share|versions`, `GET /library/items/{id}/pages/{n}`, `GET /library/items/{id}/download`, `POST /library/search`, `GET /library/taxonomy`, `POST /library/taxonomy/{key}/values`, `PATCH /library/taxonomy/values/{id}`, `GET/PUT /library/guidelines/{domain}`.
Drafting: `POST /sections/{sid}/draft`, `POST /sections/{sid}/refine`, `GET /sections/{sid}/library-matches`, `POST /sections/{sid}/responses/from-library`, `POST /sections/{sid}/publish`, `POST /rfps/{id}/bulk-draft`, `GET /rfps/{id}/bulk-draft/latest`, `POST /rfps/{id}/bulk-draft/{run}/pause|resume`, `GET/PUT /rfps/{id}/settings`.
Gateway: `POST /v1/embed`. Details: `API_DESIGN.md` §2.10.

## 7. Tests executed and results (2 Dec 2026)

| Suite | Result |
|---|---|
| Backend pytest (real PostgreSQL; schema from migrations 0001–0006) | **186 passed** (168 earlier + 18 Phase 5); coverage **93%** (library 82–100%, drafting 92–94%) |
| Backend ruff, format, mypy `--strict`, bandit `-ll` (as CI) | Clean |
| Gateway pytest | **39 passed** (34 + 5: embeddings, masking before embedding, mock draft / refine / tags) |
| Embedder pytest | **4 passed** (fake model: dimensions, auth, limits, loading and failure states) |
| Web unit tests, `tsc`, ESLint, build, `npm audit` | **41 passed**; clean; 0 vulnerabilities |
| **Docker stack** (rebuilt; real bge-m3; mock AI) | Migration 0006 applied to existing data. **Smoke 24/24**, Phase 3 container check **5/5**, new **library container check 7/7 with the real bge-m3 model**: all items indexed with `bge-m3`, **retrieval recall@5 = 1.00 (10/10)** on a fictional Q→passage set, **0 RSBM or Blending passages** in library matches or drafts for a TMS RFP, the SIL 2 passage found, AI draft saved with citations |
| **Browser E2E** against http://localhost:8080 | **13/13**, twice in a row (11 earlier + grid performance + new library/drafting flow: upload → indexed with bge-m3 → approved → semantic search → RFP guidelines → AI draft with references, unsupported flag and guideline version → refine → use a library match → approve → publish → Draft all pending). One flaky step (an earlier run's similar brochure outranked this run's) was fixed by giving each run unique content and archiving it afterwards |
| Live Anthropic calls | **One approved check (Q-46, D-054)**, fictional content, real prompts and schemas: draft on Opus 5.5 accepted (6 s, US$0.014; 3 paragraphs, citations L1/L2 only, 0 dropped, the uncovered training paragraph flagged unsupported and listed as a gap); auto-tag on Haiku 5.5 accepted (1.6 s, US$0.0002; only vocabulary values, DES-TMS). The stack stays on the mock provider |

What the backend tests prove (fictional data):
- upload indexes, embeds (1024-d) and tags; off-vocabulary AI tags are discarded; duplicates and unsupported types are skipped; ZIP members keep their folders and unsafe paths are refused;
- versions, approval, outdated, archive / restore, stale edits (412), one tag value per dimension, domain-only values enforced;
- team members upload drafts but cannot approve or edit others' items; other domains get 404 and empty search; sharing needs Admin and a reason, is audited and is reversible;
- search ranks relevant content first; "approved only" excludes drafts; **retrieval recall@5 ≥ 0.8** on a fictional set (mock embedder);
- drafts cite only supplied passages (an invented "L99" is dropped and counted), uncited paragraphs are flagged, guidelines are sent in a delimited section and their version stored, refinement keeps citations, regenerating an approved answer requires re-approval;
- **leakage = 0**: other-domain, other-proposal-type, unapproved and outdated content never reaches a draft or library match; the same Blending content *is* used for a Blending RFP;
- library seed and publish (approved answers only; lands as a draft, indexed, typed like the RFP);
- bulk draft completes, refuses when nothing is pending, pauses (sections go back to pending) and resumes;
- drafting failures are shown on the section with the previous status kept; refine needs an existing answer;
- drafting / bulk draft / guideline permissions, and 404 for users who cannot see the RFP;
- guidelines: 2,000-character limit (422), domain default copied into new RFPs only (not existing or other-domain RFPs);
- schema guards for the draft and tag schemas (no unions, all properties required, no nested citation objects).

## 8. Known issues and gaps

1. **Draft quality is only spot-checked.** One live draft and one live tag call on fictional content passed (D-054); refinement was not called live (same schema). The roadmap's human rubric needs real (approved) library content and more live calls.
2. The retrieval evaluation is small: 10 fictional queries (recall@5 = 1.00 with bge-m3). The plan calls for 50+ question → passage pairs per domain from real material (Q-47).
3. No separate reranker; ranking is full-text + vector with reciprocal-rank fusion.
4. Answers are plain text (tables as Markdown). A rich-text editor is not included.
5. Library **flush** (Emplay "delete corpus") and hard delete are not implemented; items are archived (soft) instead.
6. Evidence attachments on answers (datasheets, certificates) and per-requirement compliance codes come with Phase 6.
7. No SharePoint / OneDrive connectors (Emplay lists them as not available either).
8. Indexing runs on CPU in the embedder (a few seconds per small document); speed on large corpora was not measured. One HNSW index serves all domains with the domain filter in SQL (fine at pilot volumes, D-048).
9. Managers keep `manage_library` from the existing permission matrix (Q-45).
10. The embedder image is ~1.9 GB and the model needs ~2.2 GB of disk; the first start downloads the model from Hugging Face.

## 9. Manual testing instructions

The stack is running: mock AI provider (no billed calls) and the real bge-m3 embedder.

1. Start or refresh the stack (already done for this report; the first start downloads the model, ~2.2 GB):

```powershell
docker compose -f infra/docker/compose.yml --env-file infra/docker/.env up -d --build
```

2. Open http://localhost:8080 and sign in as `dev.admin@example.com`.
3. **Content Library → Add to library**:
   1. choose DES, tick **DES - TMS**, add a few fictional text or PDF files (or a ZIP / a folder), tick **Approve now**, upload;
   2. wait until the status no longer shows "Queued / Indexing"; open an item: tags, proposal types, preview, embedding model "bge-m3";
   3. try **Search content** with a question in your own words.
4. **Settings → Tag Vocabulary**: add a value; **Tenant Settings → Default response guidelines**: set a DES default and create a new DES RFP — its **Settings** tab shows the default.
5. Open an RFP → **Requirements** → a requirement:
   1. **Draft with AI**: watch the references, the amber "No sources — verify before approving" paragraph (the mock always adds one) and "guidelines vN";
   2. **Ask AI to refine** → new version;
   3. in **Relevant library content**, click **Use as starting point**;
   4. approve the section, then **Publish to library** — the answer appears in the library as a draft.
6. On the grid, click **Draft all pending (N)**; try **Pause drafting** / **Resume** on an RFP with several sections.
7. Leakage: upload an RSBM-only item and a DES - Blending item; a DES - TMS RFP's drafts and matches never show them. As an RSBM-only user, DES library items are not visible unless an Admin shares them (with a reason).

## 10. Regression testing

- All 168 Phase 1–4 backend tests pass unchanged.
- All 34 earlier gateway tests and all 39 earlier web unit tests pass.
- 12 earlier browser tests pass against the rebuilt stack; one Phase 1 assertion was updated because Content Library is no longer a placeholder.
- Smoke test 24/24 and the Phase 3 container check 5/5.
- Phase 1–4 API fields are unchanged (additions only).

## 10a. Addendum (2 Dec 2026): training packs loaded, ingestion hardened

You reported that the DES Blending training materials were not in the Content Library. They had never been loaded:
the library held only test content. Loading the real packs then exposed several gaps, now fixed (D-055, D-056):

| Case found with the real packs | Fix |
|---|---|
| 120+ Outlook `.msg` e-mails (tender queries) could not be added | `.msg` / `.eml` supported: body as an item, attachments as items in a sub-folder |
| Scanned photos (`.jpg`) and saved web pages (`.html`) refused | Images read with OCR; web pages as visible text |
| Folder upload of a 400 MB pack: one request, proxy **504** / body limit, 200-file cap | Uploads in batches of ≤ 20 files / 40 MB with progress and a "not added" list (UI and script) |
| Long proposals failed: "embedding service could not be reached" | 8 passages per embedding request (was 32) |
| A bulk load would block RFP extraction and drafting for hours | Separate `library` queue and `library-worker` service |
| 2,000+ items in one flat list: a pack is hard to find | Folder tree with counts, folder filter, name search covers folder paths |
| Library ZIPs lacked the bomb / encryption checks used for RFP files | Same checks applied |
| A user's upload waited behind the bulk backlog (> 2 min) | Separate `library-bulk` queue and worker |
| Embedder **ran out of memory** (parallel long encodes) and stayed down | One encode at a time, small sub-batches, queries first; services restart after a crash (memory 4.9 → 1.1 GB) |
| Items failed for good when the embedder restarted | Indexing retries short outages; `requeue --retry-failed` |
| Items stuck at "processing" after a worker restart | `requeue --reset-running` |
| **502 from the web proxy** after the API container was recreated | nginx re-resolves the API address |
| E-mail signature logos became failed items | Small e-mail images skipped |

Loaded (folder → proposal type): `Training Pack DES/Blending - Training` → DES-BLENDING (42 items), `Training Pack
DES/TMS - Training` → DES-TMS (231 items incl. e-mail attachments), `Knowledge bank DES` → whole DES domain (5),
`Training Pack RSBM` and `Knowledge bank RSBM` → RSBM. Only Yokogawa's own proposals, replies and the knowledge
banks are approved; buyer documents are drafts (D-056). Indexing runs in the background (≈ 4–5 s per passage on this
CPU); stop the `library-bulk-worker` container to pause it.

**Tests after the addendum:** backend 191 passed (93 % coverage; new: e-mail / web page / image / archive cases, folder tree, bulk queue routing, requeue and stale-job reset, embedding retries); gateway 40; embedder 5 (new: one encode at a time, queries first); web unit 43 (new: upload batching); ruff, mypy, bandit (CI settings), tsc, ESLint, build clean; browser E2E 11 of 12 per full run under bulk-indexing load, the failing test differing between runs and passing when re-run (timing).

**Known limits found while loading:** while a bulk load is indexing, library search and "Relevant library content" take 1–9 s (≈ 0.2 s when idle) and other background jobs are slower because the CPU embedder uses most of the laptop's CPU; two browser tests that wait on background jobs failed once each under that load and passed when re-run. The RSBM packs (~1,800 files, 2.9 GB) need more than a day to index on this machine; a server with a GPU (or more cores) would take minutes to hours.

To load further folders: `backend/scripts/import_library.py <folder> --domain DES --type DES-TMS --library-folder
"…" --approve-pattern "…"` (password from `YRFP_SEED_ADMIN_PASSWORD`; `--dry-run` shows what would be approved).

## 11. Approval

Please test (section 9) and approve Phase 5 so it can be frozen. Open questions for you:
- *Q-46 done:* one live draft and one live tag call passed (D-054, US$0.014 in total).
- **Q-45:** should Managers keep library curation rights?
- **Q-47:** which real library content should be loaded first for each domain?

Phase 6 (Compliance) will not start until you approve.
