# Phase 8 Report — RFP Chat

Branch `phase/8-chat` (from `main` at `phase-7-frozen`). Status: **approved and frozen 2 Dec 2026** (tag `phase-8-frozen`, D-079).
All code is an unverified draft: the engineering team remains accountable for review, static analysis (SAST) and
sandbox testing before any merge to staging or production.

## 1. Before Phase 8: Phase 7 approval

Your answers (Q-51 yes, Q-52 yes, Q-53 Mandrill) were implemented and tested on the Phase 7 branch, then Phase 7 was
frozen (`aa31e81`, tag `phase-7-frozen`, merged to `main`, pushed). Details: `PHASE_7_REPORT.md` §12, D-071–D-074.

## 2. Features implemented

| Area | What you get |
|---|---|
| **Chat tab** on every RFP | Thread list (newest first), **New chat**, rename, delete; questions with Enter (Shift+Enter = new line); a "Searching the tender and library…" indicator while the answer is prepared. |
| **Cited answers** (D-075) | Answers use only: this RFP's tender pages (**P** chips — click to open the page text), this RFP's requirements (**Q** chips — link to the section) and the approved library of the RFP's domains you belong to (**L** chips, sources listed below the answer). Paragraphs without a valid source are marked "No sources — verify"; invalid references are removed and counted. |
| **"Not found"** | If nothing in the tender, its requirements or the library matches, the answer says so — no AI call, no guess. The AI can also answer "not found" when the sources do not cover the question. |
| **Follow-up questions** | The last 6 messages go with each question; a short follow-up ("and the standard?") is searched together with the previous question. |
| **Quick actions** (no AI) | **Unanswered requirements**, **Mandatory requirements** (answered or not), **Gaps & missing evidence** (mandatory unanswered, evidence missing, deviation codes, AI non/partial compliance, answers with unsourced paragraphs or stated gaps), **Key dates** (from the summary, with page chips). Results link to the sections. Plain list questions ("list the mandatory requirements") use them too. They work even with AI switched off. |
| **Access control** (D-077) | Chat only on RFPs you can open; checked on every request. Threads are private. New permission `use_chat` (all roles) and `view_all_chat_threads` (off for everyone by default; read only). |
| **Contact details** (D-076) | The gateway may restore the tender's masked e-mail / phone numbers in chat answers (as in the summary). |

## 3. Files created

- Backend: `chat/{__init__,retrieval,tools,service,schemas,router}.py`, `models/chat.py`, migration `0010_chat.py`, `tests/test_chat.py` (7 tests).
- Web: `pages/rfps/ChatTab.tsx`, `pages/rfps/chat.api.ts`, `e2e/chat.spec.ts`.
- Docs: this report.

## 4. Files modified (dependency check done first)

- `models/__init__.py`, `models/documents.py` (generated `tsv` column — additive, used only by chat), `main.py` (router), `iam/catalog.py` (2 permissions; the seed adds them to existing tenants without touching admin edits), `tests/conftest.py` (truncate list).
- Gateway: `policy.py` (`chat` may restore masked contact details), `providers.py` (mock chat answer), `tests/test_gateway.py` (+1 test).
- Web: `RfpDetailPage.tsx` (Chat tab live), `api/types.ts`, `api/schema.d.ts` (regenerated).
- Docs: DECISIONS (D-075–D-078), OPEN_QUESTIONS (Q-54, Q-55), API_DESIGN §2.9, DATABASE_DESIGN §3.7, USER_ROLES_PERMISSIONS §4.3, AI_WORKFLOW §8, roadmap.
- Frozen modules: no behaviour change. Retrieval reuses `drafting.retrieval_scope` and `library.search` read-only; gap tool reuses `compliance.build_rows` read-only.

## 5. Database changes (migration `0010`, additive)

- New tables `chat_threads`, `chat_messages`.
- `document_pages.tsv` (generated `to_tsvector('simple', label || text)`, GIN index) — computed from existing pages on upgrade.

## 6. API changes (additive)

`GET /chat/info`; `GET/POST /rfps/{id}/chat/threads`; `PATCH/DELETE /chat/threads/{tid}`; `GET/POST /chat/threads/{tid}/messages`.

## 7. Tests executed and results (2 Dec 2026)

| Check | Result |
|---|---|
| Backend tests | **219 passed** (7 new chat tests; Phase 1–7 tests unchanged except one line re-wrapped by the formatter in `test_collab.py`) |
| Chat tests (in the above) | 7: cited answer from tender + requirements + library (invalid label dropped, unsourced paragraph flagged, history and follow-up); not-found without AI call; model "not found"; AI off / AI errors stored as failed while quick actions still work; the four tools and list-question detection; thread access (other user, other domain, not on team, owner-only write, view-all off by default then read-only when switched on, rename / delete); **no other-RFP and no other-domain content** reaches the prompt or the citations; **retrieval eval recall@3 ≥ 0.85** on a 10-question fictional tender |
| Gateway / web unit tests | 42 (1 new: mock chat) / 45 passed |
| ruff, mypy, bandit, tsc, ESLint, build | clean |
| Migration 0010 on existing Docker data | applied (pages full-text column computed for existing pages) |
| Browser E2E against the live-AI stack | **12 passed**, 5 skipped (4 mock-only by design, 1 grid-performance) — includes the new chat quick-actions test |
| Mock-only browser specs (gateway temporarily on mock, bulk indexing paused, restored afterwards) | 4 passed: chat cited answer + source page, requirements, library drafting, compliance |
| **Live AI check** (one fictional RFP, 2 questions, Sonnet 5.5) | "Which SIL level…" → answer cites the tender page (P1) and the requirement (Q1), says the library does not cover SIL certification; "What is the price?" → states no price is given, nothing invented. 0 invalid citations. |

## 8. Known issues and gaps

1. **Answer quality on real tenders is not yet measured** — CI checks retrieval (recall@3 on a fictional tender) and the grounding rules; the 30-question answer evaluation needs your tenders and your judgement (Q-54).
2. Tender pages are searched by **full text** only (not embedded); questions phrased very differently from the tender wording may miss a page. Library search is hybrid (text + vectors).
3. Answers are not streamed (D-078); long answers take 5–20 s.
4. Library indexing of the RSBM packs continues in the background, so RSBM library answers improve as it completes.

## 9. Manual testing instructions

1. Open http://localhost:8080, open an RFP with processed tender files and requirements, tab **Chat** → **Start a chat**.
2. Click **Unanswered requirements**, **Mandatory requirements**, **Gaps & missing evidence**, **Key dates** — answers appear immediately and say "From the RFP data · no AI"; click a section link.
3. Ask a question about the tender (e.g. "What is the submission deadline?"). Check the **P** chips (open the page), **Q** chips (open the requirement), **L** sources; paragraphs without sources are marked.
4. Ask something the tender does not contain — you get "not found", not a guess.
5. Ask a follow-up ("and the time?"). Rename and delete the chat.
6. Sign in as another user on the same RFP: they do not see your chats. In **Manage Users → permissions**, switch on "View Others' Chat Threads" for Admin: Admin can tick "Show everyone's chats (read only)".

## 10. Regression testing

- All Phase 1–7 backend tests pass (see above); all earlier browser tests pass (AI-flow specs with the mock gateway).
- Shared code touched: `document_pages` (new generated column only — ingestion, summary and extraction tests pass), permission catalogue (permission-matrix tests pass), gateway mock / policy (all gateway tests pass).

## 11. Approval

Please test (section 9) and approve Phase 8 so it can be frozen. Questions: **Q-54** (answer evaluation on two real tenders, live AI, about $1–2), **Q-55** (chat privacy default). Still open: Q-45, Q-48, Q-50.

Phase 9 (Export templates & Export) will not start until you approve.
