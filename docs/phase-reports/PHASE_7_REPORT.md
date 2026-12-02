# Phase 7 — Assignments & Collaboration: Completion Report

| | |
|---|---|
| Date | 2 December 2026 |
| Branch | `phase/7-assignments-collaboration`. Phase 6 is frozen on `main`, tag `phase-6-frozen` (approved: "start next phase", D-065). |
| Status | **Delivered — awaiting your testing and approval.** Phase 8 has not been started. |
| AI usage | No new AI skills in this phase. The stack runs the **live** provider with a US$20 daily cap (D-063); today's live spend at the time of writing was about US$0.30. |

> All code and configuration are unverified structural drafts. The engineering team stays accountable for validation, SAST and sandbox testing before any merge to staging or production.

## 1. Before Phase 7: your checks (resolved, then Phase 6 frozen)

| You saw | Cause | Fix |
|---|---|---|
| Many library items "Draft" | By design: only Yokogawa's own proposals, replies and the knowledge banks are approved on load; buyer documents are drafts (D-056) | Approve more in the library when wanted |
| Many library items "Queued" | Indexing on the laptop CPU (≈ 4–5 s per passage) | Queue rebuilt with **approved items first**; 22 items that failed on long headings (Vietnamese specs) fixed and re-queued |
| RFP files "cannot be processed" | Only test RFPs from the automated tests, which uploaded a fake one-line PDF | 124 test RFPs and 27 test library items archived (reversible); tests now upload a valid PDF (D-064) |
| "Lets do actual" | — | Live Anthropic provider on, with a US$20 daily budget guard (D-063); verified with real calls (tagging, summary, extraction, drafting, compliance) |

## 2. Features implemented

| Area | Delivered |
|---|---|
| Assignments page (M13) | One row per person and RFP: roles, their sections (chips, overdue in red, "+N more"), progress (their answered / assigned, approved), review queue, overdue count, next due date. Filters: domain, RFP, customer, person ("Me"), role, overdue only. Only RFPs the viewer can see. |
| Reassign | From the Assignments page: pick the person and the sections; roles move with them; audited; one summary notification to the new person. Only RFP owners / people who assign sections. |
| Review requests | "Request a review" card on each requirement: the chosen colleague becomes reviewer and is notified (with your message). Submitting for review also notifies the section's reviewers / owner and the RFP owner. |
| Approval history | Per RFP on the Summary tab: every submission, approval and change request with who, when and the comment. |
| Notifications | Bell in the header with unread count; latest 30; click opens the section and marks it read; "Mark all read". Events: assigned, reassigned, review requested, changes requested (with reason), approved, comment. Never to the person who acted or to users outside the RFP's domains. |
| E-mail | Sent after commit by the worker, plain text with a link back; per-notification status (sent / skipped / failed). Tenant switch "Send notification emails" respected. Dev: **Mailpit** test mailbox at http://127.0.0.1:8025 (nothing leaves the machine). |
| Audit viewer | Settings → Audit Log (Admin): filter by action (exact or group), entity, person (click a name), domain, date range; before / after per entry; CSV export. |
| Fix | Signing out now returns to the sign-in page immediately (Phase 1 bug, D-069). |

## 3. Files created

| File | Purpose |
|---|---|
| `backend/src/yrfp/models/collab.py`, `alembic/versions/0008_notifications.py` | `Notification` table (additive migration) |
| `backend/src/yrfp/collab/{notify,mailer,service,schemas,router}.py` | Notification creation + after-commit e-mail, SMTP mailer, assignments / reassign / review request / history / notifications API |
| `backend/tests/test_collab.py` | 5 tests: assignments (own progress, overdue, review queue, filters, domain isolation), reassign (permissions, domain rule, one notification, audit), review flow notifications + history + read state, e-mail sent / skipped / failed / tenant off, audit viewer filters + CSV + permission |
| `web/src/pages/collab/{AssignmentsPage,AuditLogPage,ReviewCards}.tsx`, `collab.api.ts`, `web/src/layout/NotificationBell.tsx` | Pages, cards, bell, API hooks |
| `web/e2e/collab.spec.ts`, `web/e2e/pdf.ts` | Browser E2E for the whole flow; shared valid test PDF |

## 4. Files modified (dependency check done first)

| File | Change | Risk to earlier phases |
|---|---|---|
| `requirements/service.py` | Notification hooks in the shared review action, assignment and comments; `_assign(..., notify_user=False)` option | Behaviour unchanged apart from added notifications |
| `audit/router.py` | More filters, domain column, actions list, CSV export | Same permission; existing filters kept |
| `core/config.py`, `compose.yml`, `.env.example` | SMTP settings; Mailpit service (dev) | New service only |
| `worker/tasks.py`, `main.py`, `models/__init__.py` | E-mail task; router; model export | Additive |
| `web`: `Header` (bell), `navigation` (Assignments live, Audit Log), `router`, `SectionDetailPage` (request review), `SummaryTab` (history), `TenantSettingsPage` (text), `AuthProvider` (logout fix) | | Navigation tests updated |
| `web/e2e`: requirements, library-drafting, compliance marked mock-only (`E2E_AI=mock`, D-070); sign-out checks strengthened | | Run with the mock gateway for release checks |

## 5. Database changes

Migration `0008` (additive): table `notifications` with two indexes. Applied to the existing Docker data (backup `pre-0008.dump` taken first).

## 6. API changes (additive)

`GET /assignments`, `POST /assignments/reassign`, `POST /sections/{sid}/request-review`, `GET /rfps/{id}/reviews`, `GET /notifications`, `POST /notifications/read`, `GET /audit` (new filters), `GET /audit/actions`, `GET /audit/export.csv`.

## 7. Tests executed and results (2 Dec 2026)

| Check | Result |
|---|---|
| Backend tests | **209 passed** (5 new), coverage **93 %** (collaboration module 92–100 %) |
| Gateway / web unit tests | 41 / 45 passed |
| ruff, mypy, bandit (CI settings), tsc, ESLint, build | clean |
| Migration 0008 on existing Docker data | applied |
| Browser E2E against the live-AI stack | 11 passed, 1 skipped (grid performance needs a prepared RFP), 3 mock-only specs skipped by design |
| Mock-only browser specs (gateway temporarily on mock, bulk indexing paused) | 3 passed (requirements, library drafting, compliance); gateway switched back to live afterwards |
| Phase 7 browser flow | passed: assignment → bell → open → answer → request review → submit → reviewer notified → approve → Assignments progress → reassign → approval history → audit entry |
| E-mails delivered to Mailpit during the flow | 9 of 9 (`sent`) |
| **Approval addendum** (Q-51/52/53) | backend **212 passed** (3 new: e-mail opt-out, reminders once/grouped/opt-out, Mandrill payload + reject + key error via a mock HTTP transport — no real Mandrill call); gateway 41, web unit 45; ruff, mypy, bandit, tsc, ESLint, build clean; migration 0009 applied on Docker data; `scheduler` container running; reminder task run once in the worker (0 due — no live sections due); collab browser test incl. E-mail settings passed |

## 8. Known issues and gaps

1. ~~No per-user e-mail preferences~~ / ~~no due-date reminders~~ / ~~production relay~~: done in the approval addendum (section 12). No daily digest.
2. Mandrill go-live needs the API key, a verified sender domain (SPF / DKIM) and the sender address (deployment task).
3. The bell polls every 30 seconds (no live push).
4. Assignments are computed on request; very large tenants may need paging (fine at pilot volumes).
5. Library indexing of the RSBM packs continues in the background (> 1 day on this laptop).

## 9. Manual testing instructions

1. Open http://localhost:8080 as `dev.admin@example.com`; in **Manage Users** create two DES Team Members with passwords.
2. On an RFP, open a requirement and assign one of them (contributor). Sign in as that person: the **bell** shows 1; click the notification.
3. Write an answer, use **Request a review** to ask the other person, then **Submit for review**.
4. Sign in as the reviewer: the bell shows the review request; approve (or request changes — the writer gets the reason).
5. **Assignments**: filter by RFP / person / overdue (set a past target date on a section); use **Reassign** as admin.
6. RFP **Summary** tab → **Approval history**. **Settings → Audit Log**: filter `assignments.reassigned`, open **Details**, **Export CSV**.
7. Open http://127.0.0.1:8025 to see the notification e-mails.

## 10. Regression testing

- All Phase 1–6 backend tests pass; gateway 41; web unit 45 (navigation tests updated for Assignments and Audit Log).
- Earlier browser tests pass (AI-flow specs with the mock gateway); sign-out checks now verify the sign-in form.

## 11. Approval

**Approved 2 Dec 2026** with the answers Q-51 yes, Q-52 yes, Q-53 Mandrill (D-074). Implemented below, then frozen as `phase-7-frozen`. Still open: Q-45, Q-48, Q-50.

## 12. Approval addendum (Q-51, Q-52, Q-53)

| Item | What changed |
|---|---|
| **E-mail settings (Q-51, D-071)** | Bell → **E-mail settings**: switch all notification e-mails off, or per kind; switch due-date reminders off. In-app notifications always stay. Opt-outs stored as `skipped` / `user_opt_out`; changes audited. API `GET/PUT /notifications/preferences`. |
| **Due-date reminders (Q-52, D-072)** | New `scheduler` service (Celery beat): daily at 01:00 UTC, "due soon" (within 2 days) and "overdue" to owners and contributors of open sections; grouped per person and RFP; sent once (`due_reminders`). Also a 10-minute sweep of pending e-mails. |
| **Mandrill (Q-53, D-073)** | `YRFP_MAIL_TRANSPORT=mandrill` + `YRFP_MANDRILL_API_KEY`: HTTP API, tracking off, message id stored, rejects / bounces / key errors stored as `failed` with the reason. Dev stays on Mailpit. |

Files: `collab/reminders.py` (new), `collab/mailer.py` (transports), `collab/service.py`, `collab/router.py`, `collab/schemas.py`, `models/collab.py`, migration `0009_notification_preferences.py` (additive), `core/config.py`, `worker/tasks.py`, `worker/celery_app.py`, `infra/docker/compose.yml` (+ `scheduler`), `.env.example`; web `layout/EmailSettingsModal.tsx` (new), `NotificationBell.tsx`, `collab.api.ts`; tests: 3 new backend tests, collab browser test extended.

**Infrastructure note:** one new long-running container (`scheduler`), and in production outbound HTTPS from the worker to `mandrillapp.com`. Run exactly one scheduler.
