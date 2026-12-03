# Phase 10 Report — Settings & Analytics

Branch `phase/10-settings-analytics` (from `main` at `phase-9-frozen`). Status: **approved and frozen 3 Dec 2026** (tag `phase-10-frozen`, D-107).
All code is an unverified draft: the engineering team remains accountable for review, static analysis (SAST) and
sandbox testing before any merge to staging or production.

## 1. Before Phase 10

Phase 9 was approved with its corrections and frozen (`phase-9-frozen`, D-099) on the user's instruction "after all
corrections and check / test all cases start phase 10".

## 2. Features implemented

| Module | What the user gets |
|---|---|
| **RFP Eval Instructions** (Settings, M14) | Criteria and pillars per business domain: name, description, weight, score scale, colour, pillars with scoring guidance. Live "Total %" indicator; save is blocked until weights total 100 %. "Distribute weights evenly". Every save is a new version with a change note; versions list. Yokogawa default set created on first use (D-100). |
| **Bid / no-bid scorecard** (RFP Summary tab) | Score each pillar with a rationale, see the weighted total and per-criterion bars, decide Bid / No bid / Not decided with notes. "Suggest with AI" fills only the pillars nobody has scored (local model in hybrid mode); AI scores are labelled until a person changes them. A scorecard keeps its criteria version until someone switches. Shown when the tenant's **Deal review** feature is on (D-103). |
| **Outcome details** | Record outcome now also takes the main reason (fixed list), the competitor and our price position. Shown on the RFP information card. Library items published from the RFP get the Won / Lost / No decision tag (D-102). |
| **Usage and Impact** (Dashboard, M16) | RFPs created / submitted, status mix, average days to extraction and to submission, answers written and their source (people / AI draft / AI refinement / library), approvals, send-backs, average hours in review, library reuse rate, exports, AI requests / tokens / local share / cloud cost, top contributors. Period and domain filters. |
| **Win-Loss Analysis** (Dashboard, M15) | Win rate (won / (won + lost)), no-decision count, average bid-fit score of won vs lost, loss reasons, tables by quarter / proposal type / competitor / price position / customer / domain, recent outcomes linking to the RFP. |
| **RFP status roll-up** (D-105) | Gap found while testing: no code ever moved an RFP to "approved", so nobody could mark it submitted or record an outcome. The RFP now follows its sections' review state (approved / in review / in progress). |

All figures are computed from records on each request; nothing is stored or invented (D-101). Every module in the
navigation is now implemented (D-104).

## 3. Files created

- Backend: `models/evaluation.py`, `evaluation/{service,router}.py`, `analytics/service.py`,
  `alembic/versions/0012_settings_analytics.py`, `tests/test_settings_analytics.py`.
- Web: `pages/admin/EvalInstructionsPage.tsx`, `pages/rfps/{ScorecardCard.tsx,evaluation.api.ts}`,
  `pages/dashboard/{UsageImpactPage,WinLossPage,parts}.tsx`, `e2e/settings-analytics.spec.ts`.

## 4. Files modified

- Backend: `models/{rfp,__init__}.py`, `rfps/{schemas,service,router,status}.py` (outcome details, library outcome tag,
  roll-up), `requirements/service.py` and `drafting/service.py` (call the roll-up), `main.py` (router),
  `tests/conftest.py` (truncate list), `openapi.json`.
- Gateway: `models.py` (skill `bid-fit`, standard tier), `providers.py` (`mock_bid_fit`).
- Web: `router.tsx`, `layout/navigation.ts` (phase markers removed), `api/{schema.d.ts,types.ts}`, `lib/rfp.ts`,
  `pages/rfps/{RfpDetailPage,SummaryTab,rfps.api}.tsx`, `pages/admin/TenantSettingsPage.tsx` (Deal review text),
  `test/requirements.test.tsx` (fixture missing `files` since Phase 9), `e2e/phase1-regression.spec.ts`.
- Docs: DECISIONS (D-100–D-105), API_DESIGN §2.11, DATABASE_DESIGN §3.7, USER_ROLES_PERMISSIONS §4.8, roadmap.

## 5. Database changes (migration `0012`, additive)

`rfps` + `outcome_reason_code`, `outcome_competitor`, `outcome_price_position`. New tables `eval_criteria_sets`
(one current set per domain, partial unique index), `eval_criteria`, `eval_pillars`, `rfp_scorecards`. Applied to the
live database (head `0012`).

## 6. API changes (additive)

`GET/PUT /eval-criteria?domain=`, `GET /eval-criteria/versions?domain=`, `GET/PUT /rfps/{id}/scorecard`,
`POST /rfps/{id}/scorecard/suggest`, `GET /analytics/usage?days&domain`, `GET /analytics/win-loss?days&domain`;
`PATCH /rfps/{id}/outcome` takes `reasonCode`, `competitor`, `pricePosition`.

## 7. Tests executed and results (2–3 Dec 2026)

| Suite | Result |
|---|---|
| Backend lint / format / mypy (133 files) | clean |
| Backend full suite (final, 3 Dec, after the audit time-zone fix D-106) | **250 passed** |
| Gateway | 49 passed |
| Web type-check, lint, unit tests | clean; 45 passed |
| E2E live (hybrid stack, all specs) | 13 passed, 6 skipped (mock-only); one `rfp-management` locator also matched AI summary text that quotes the file name → made exact; re-run of `rfp-management` + `settings-analytics`: 5 passed |
| E2E mock AI (`E2E_AI=mock`, all specs) | 20 passed, 1 skipped; gateway restored to hybrid afterwards |

## 8. Known issues and gaps

- ~~Audit date filter read in the server's local time zone~~ — fixed (D-106): `from` / `to` are UTC days; regression test `test_audit_date_filter_uses_utc_days` (fails on the old code, passes now).
  the server's local time zone (IST) while the test builds the date in UTC. Pre-existing (Phase 7); not changed here.
- The scorecard card is hidden while the tenant's Deal review feature is off (it is off by default; the live dev stack
  has it on because the E2E switched it on).
- Existing RFPs move to their rolled-up status only at their next review action.
- Analytics are recomputed per request; add materialised views if they become slow at production volume.
- On a near-empty test PDF the local model wrote a summary describing the prompt ("The user has provided a document labeled 'F1'…"). Worth a prompt guard in Phase 11.
- The design's separate `view_win_loss` guard was not added; `view_analytics` covers both dashboards (RP-07 still open).

## 9. Manual testing instructions

1. Settings → Tenant Settings: switch on **Deal review**.
2. Settings → RFP Eval Instructions: change a weight (total turns red, save blocked), use "Distribute weights evenly",
   add a note, Save as new version; check the Versions list.
3. Open an RFP → Summary: **Bid / no-bid** card → Score; enter scores and a decision; Save. Try "Suggest with AI".
4. Answer and approve every section → the RFP becomes Approved → Mark as submitted → Record outcome with reason,
   competitor and price position.
5. Dashboard → Win-Loss Analysis and Usage and Impact: the RFP and figures appear; try the period filter.

## 10. Regression testing

Full backend, gateway, web unit and live E2E suites (§7). Phase 1 regression spec updated: RFP Eval Instructions now
opens its page instead of "Scheduled for Phase 10".

## 11. Approval

Approved 3 Dec 2026 (user: fix the remaining time-zone test "and continue"). Merged to `main`, tagged
`phase-10-frozen`. Phase 11 (Integration & stabilisation) starts in a new session to save tokens.
