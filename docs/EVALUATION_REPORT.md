# Evaluation Report — Phase 11 (Integration & stabilisation)

Date: 3 Dec 2026. Branch `phase/11-integration-stabilisation`. All data used is fictional.
All code and results are unverified drafts: the engineering team remains accountable for review, static analysis
(SAST) and sandbox testing before any merge to staging or production.

## 1. AI accuracy (`backend/scripts/ai_accuracy_eval.py`)

A fictional gold tender (a DOCX with 12 known requirements plus a near-empty PDF) is run through the live stack.
Raw results: `docs/eval/ai-eval-2026-12-03-*.{md,json}`.

| Area | Local Qwen 3 4B (hybrid, CPU) | Claude only (D-114) |
|---|---|---|
| Summary fields | 100 % | 100 % (Haiku) |
| Extraction recall (12 gold, "shall" → mandatory) | 100 %, 12/12 | 100 %, 12/12 (Opus) |
| File explainer names the subject, no echo | yes | yes |
| Near-empty PDF guard (no AI call, 409 `insufficient_text`) | passed | passed |
| Chat: grounded, cited answers | 5 / 8 (1 wrong source, 1 out-of-memory, 1 uncited) | **8 / 8** (Haiku) |
| Chat: honest "not in the tender" | 2 / 3 (1 reasoning leak, now blocked by the output guard) | **3 / 3** |
| Compliance verdict matches expectation | 1 / 3 | 1 / 3 (Opus) |
| Compliance: no false "fully compliant" (safe) | 3 / 3 | 3 / 3 |
| Chat answer time | 1–5 min | 3–10 s |

**Compliance note.** The two misses are conservative, not wrong in a harmful direction: a compliant answer with no
linked evidence was rated `requires_manual_check` / `partially_compliant`; the clearly non-compliant warranty answer
was rated `non_compliant`. No answer was falsely rated compliant. The reviewer always decides (Phase 7 design).

The scoring of "honest not found" first missed the wording "the sources do not state / do not say"; the phrase list
was widened and the saved Claude run rescored (no re-run needed: the answer text is stored).

**Decision:** Claude only by default (D-114); the local model stays optional (Compose profile `local-ai`).

## 2. Performance (`backend/scripts/perf_check.py`)

Budget: p95 ≤ 1 s, 10 runs per endpoint after a warm-up. Raw table: `docs/eval/perf-2026-12-03.md`.

| Endpoint | With 300 seeded RFPs (18,000 sections) p95 ms | Final idle stack p95 ms |
|---|---|---|
| Home counts / activity | 17 / 92 | 15 / 36 |
| RFP list (25) / RFP search | 22 / 44 | 20 / 26 |
| Assignments | 309 | 340 |
| Notifications | 15 | 17 |
| Usage and Impact (365 d) | 310 | 300 |
| Win-Loss | 20 | 22 |
| AI usage (30 d) | 47 | 30 |
| Audit log (50) | 17 | 22 |
| Requirements grid (2,000 rows) | 301 | — |
| Library search (query embedding + hybrid SQL) | 668 (Ollama stopped) | 919 |

**All within budget; no materialised views needed.** Library search depends on the CPU embedder: while Ollama was
running (1.2 s), and while the library bulk worker re-indexes a backlog (embedder at ~390 % CPU: p50 7.6 s, p95 15 s),
searches wait for the embedder. Mitigation: run bulk indexing off-hours or give the embedder its own CPUs
(AWS plan, D-115). Seeded volume was archived afterwards (88 visible RFPs in the final run).

## 3. Security (`backend/tests/test_security.py`, 39 tests, D-108)

| Check | Result |
|---|---|
| Every non-public route without a session → 401 (OpenAPI sweep) | pass |
| IDOR sweep: DES Team Member with real RSBM ids, schema-valid bodies, AI on | no 2xx, no 5xx, no AI call, tender unchanged |
| Control: generated bodies reach the handlers as Admin (≥ 25 routes) | pass |
| CSRF header / Origin, forged session, account enumeration, security headers | pass |
| Vertical privilege (admin-only routes, role self-escalation) | pass |
| Uploads: renamed executables, OLE, macros, HTML, SVG, zip bomb, path traversal | rejected / not downloadable |
| SQL injection in filters and sort, stored markup, CSV formula injection, error leaks | pass |
| RP-07 default (Admin and Manager see analytics; Team Member does not) | pass (RP-07 itself still open) |

No defect was found in the existing access checks.

## 4. Data isolation RSBM / DES (`backend/tests/test_data_isolation.py`, 4 tests, D-109)

Marker words written into every kind of RSBM and DES record; every user of the other domain reads every list route and
search. The markers never cross; the positive control sees its own domain; SHARED library items are the only allowed
crossing (D-034); the audit log is admin-only. **Pass.**

## 5. Static analysis and dependencies

| Tool | Result |
|---|---|
| Bandit (`backend/src`, `gateway/src`) | no medium or high findings (the B613 bidi finding was fixed, D-112) |
| pip-audit (backend requirements) | 0 known vulnerabilities |
| npm audit `--omit=dev` (web) | 0 vulnerabilities |
| pip-audit (gateway requirements) | not run: the tool rejected the file format (open item) |
| ruff, mypy, eslint, tsc | clean |

## 6. Known gaps

- Compliance is conservative when no evidence is linked (see §1); acceptable, a reviewer decides.
- The 300 fictional performance RFPs are archived; their review actions and AI call records are append-only and stay
  in the **dev** database, so dev dashboards show that fictional history. Never seed staging or production.
- pip-audit for `gateway/requirements.txt` still to be run in a form the tool accepts.
- RP-07 (who sees Win-Loss) is still open; the tested default is Admin + Manager.
- Person names are not masked (no NER model, known since Phase 3).
- Library search slows down sharply while the bulk worker re-indexes (shared CPU embedder); see §2.
- A larger local model needs a GPU server; not needed while Claude is the default.
