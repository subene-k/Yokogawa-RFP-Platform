# Phase 11 Report — Integration & Stabilisation

Branch `phase/11-integration-stabilisation` (from `main` at `phase-10-frozen`). Status: **approved and frozen 3 Dec 2026** (tag
`phase-11-frozen`, D-116).
All code is an unverified draft: the engineering team remains accountable for review, static analysis (SAST) and
sandbox testing before any merge to staging or production.

## 1. Before Phase 11

Phase 10 was approved and frozen (`phase-10-frozen`, D-107). Phase 11 started in a new session with the plan approved
by the user ("Approve plan"). During the phase the user moved the AI to Claude only and asked for an AWS plan (side
session); those changes are part of this phase (D-114, D-115).

## 2. Work done

| Area | Result |
|---|---|
| **Full workflow E2E** | New `e2e/full-workflow.spec.ts`: template → create RFP with PDF in the UI → extraction → answer / submit / approve → DOCX export (style, chapter order, TOC field, header / footer, answers present, no placeholders, no macros) → mark submitted → record win → Win-Loss → audit → archive. Passed on the live stack. |
| **Security** (D-108) | `test_security.py`, 39 tests, driven by the OpenAPI route table: 401 sweep, IDOR sweep with real RSBM ids and AI on, CSRF, enumeration, headers, privilege, dangerous uploads, zip bomb, path traversal, SQL / markup / CSV injection, error leaks. No access defect found. |
| **RSBM / DES isolation** (D-109) | `test_data_isolation.py`, 4 tests with marker words across every record type and role. No leak. |
| **AI guard** (D-110) | Phase 10 gap closed: no model call for near-empty documents (backend and gateway, `insufficient_text`); gateway rejects prompt-echo and leaked-reasoning answers (`output_rejected`); hybrid mode retries an echoing local answer on Claude. |
| **Defects fixed** | D-111 (high): an RFP reviewed while extraction ran stayed "extracted" and could not be submitted — extraction now rolls the status up. D-112: raw bidi control characters in gateway source (Bandit B613). Chat source labels now say clearly which text is the customer's tender and which is our library (a local-model answer had taken the warranty from a past proposal). |
| **AI accuracy evaluation** (D-113) | `scripts/ai_accuracy_eval.py`; results in `docs/EVALUATION_REPORT.md`. Claude: summary 100 %, extraction recall 12/12, chat 8/8, honest "not found" 3/3, compliance never falsely "compliant". |
| **Performance** | `scripts/perf_check.py` with 300 seeded fictional RFPs (`scripts/seed_volume.py`, now archived). All endpoints within the 1 s p95 budget on the idle stack → **no materialised views needed**. |
| **Claude only / AWS** (D-114, D-115) | Ollama moved to the optional Compose profile `local-ai`; Opus for extraction and compliance, Haiku for the rest. `compose.prod.yml`, `env.prod.example`, `AWS_DEPLOYMENT_PLAN.md` (draft, not deployed). |
| **Documentation** | New `docs/RUNBOOKS.md` (services, deploy, backup / restore, secret rotation, AI incidents, models, stuck jobs, users, quality checks); DECISIONS D-108–D-115; `EVALUATION_REPORT.md`. |

## 3. Files created

- Backend: `src/yrfp/ai/guard.py`, `tests/test_security.py`, `tests/test_data_isolation.py`,
  `scripts/{ai_accuracy_eval,perf_check,seed_volume}.py`.
- Web: `e2e/full-workflow.spec.ts`, `e2e/docx.ts`.
- Infra: `infra/docker/compose.prod.yml`, `infra/docker/env.prod.example`.
- Docs: `RUNBOOKS.md`, `EVALUATION_REPORT.md`, `AWS_DEPLOYMENT_PLAN.md`, `eval/*` (raw results), this report.

## 4. Files modified

- Backend: `ingestion/pipeline.py`, `summary/{service,router}.py` (guard), `requirements/extraction.py` (roll-up,
  guard), `chat/service.py` (source labels), `tests/test_summary.py`, `tests/test_settings_analytics.py`.
- Gateway: `policy.py` (output guard, bidi escapes), `app.py` (input / output checks), `local.py` (hybrid retry),
  `tests/test_local.py`, `tests/test_gateway.py`.
- Infra: `infra/docker/compose.yml`, `infra/docker/.env.example` (Claude only, `local-ai` profile).
- Docs: `DECISIONS.md`.

## 5. Database changes

None. No migration in this phase.

## 6. API changes

Additive error codes only: `POST /rfps/{id}/files/{fileId}/explainer/suggest` answers 409 `insufficient_text` for a near-empty file;
the gateway answers 422 `insufficient_text` and 502 `output_rejected`.

## 7. Tests executed and results (3 Dec 2026)

| Suite | Result |
|---|---|
| Backend ruff / format / mypy (134 source files) | clean |
| Backend full suite (incl. 39 security + 4 isolation tests) | **295 passed** |
| Gateway ruff + tests | clean; **53 passed** |
| Web type-check, lint, unit tests | clean; 45 passed |
| E2E live (Claude-only stack, all specs, incl. full workflow) | **16 passed**, 6 skipped (mock-only) |
| E2E mock AI (`E2E_AI=mock`, all specs) | **21 passed**, 1 skipped; gateway restored to `anthropic` afterwards |
| AI accuracy evaluation (Claude) | summary 100 %, extraction 12/12, chat 8/8, "not found" 3/3, compliance 3/3 safe (1/3 exact) |
| Performance (idle stack) | all endpoints p95 ≤ 1 s (library search 919 ms) |
| Bandit / pip-audit (backend, gateway) / npm audit | no medium-high findings; 0 vulnerabilities; 0 vulnerabilities |

Open critical / high defects: **none** (D-111 was found and fixed in this phase).

## 8. Known issues and gaps

- Compliance assessment is conservative without linked evidence (1/3 exact, 3/3 safe); a reviewer decides.
- Dev database keeps the fictional history of the 300 archived performance RFPs (append-only records); dev dashboards
  show it. Never run `seed_volume.py` on staging or production.
- RP-07 / RP-08 resolved after approval (D-117): Admin and Manager only; no code change needed.
- Library search slows down sharply (seconds) while the library bulk worker re-indexes a backlog on the shared CPU
  embedder; schedule bulk indexing off-hours or give the embedder its own CPUs.
- Person names are not masked (no NER model).
- Production hosting (Q-03) open; the AWS plan is a draft only.

## 9. Manual testing instructions

1. Upload a PDF with no text (scanned blank page) to an RFP → Files → "Suggest" explanation: a clear "not enough
   text" message, no AI answer.
2. Run the full workflow in the UI: create, extract, answer, approve, export, mark submitted, record outcome; check the
   Word file and the Win-Loss dashboard.
3. Sign in as a DES user: no RSBM tender, library item or audit entry is visible anywhere.
4. Chat: ask something the tender does not say (e.g. contract value) → the answer says the sources do not state it.

## 10. Regression testing

Full backend, gateway, web unit, live E2E and mock E2E suites (§7). No earlier spec needed changes.

## 11. Approval

Approved 3 Dec 2026 (user: "Approve Phase 11"). Merged to `main` (fast-forward), tagged `phase-11-frozen` (D-116).
