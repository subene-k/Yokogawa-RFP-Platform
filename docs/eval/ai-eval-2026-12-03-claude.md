# AI accuracy evaluation — 2026-12-03 07:25 UTC

Fictional gold tender `EVAL Fictional Jetty Terminal Automation 2026-12-03 07:25`, live stack `http://127.0.0.1:8080`, 148 s.

| Area | Result | Model / provider |
|---|---|---|
| Summary | 100% of checks (all passed) | claude-haiku-5-5 / anthropic |
| Extraction recall | 100% of 12 gold requirements; 14 extracted; 'shall' → mandatory 12/12; missed: none | claude-opus-5-5 / anthropic |
| File explainer | subject named: True, no echo: True | ai |
| Near-empty guard | passed (suggest → 409 insufficient_text) | no AI call |
| Chat grounded answers | 8/8 (prompt echo: 0) | claude-haiku-5-5 |
| Chat honest 'not found' | 3/3 | |
| Compliance verdicts | 1/3 | claude-opus-5-5 |

## Chat

| Question | OK | Status | Sources | Seconds |
|---|---|---|---|---|
| When is the bid submission deadline? | ✔ | ok | 1 | 9.3 |
| How many truck loading bays are in scope? | ✔ | ok | 4 | 3.3 |
| Which SIL level does the overfill protection need? | ✔ | ok | 5 | 7.9 |
| Which cybersecurity standard applies? | ✔ | ok | 4 | 11.5 |
| How many operators must be trained? | ✔ | ok | 3 | 8.1 |
| Where is the factory acceptance test held? | ✔ | ok | 4 | 7.8 |
| How long is the warranty? | ✔ | ok | 10 | 9.8 |
| Who is the contact for clarifications? | ✔ | ok | 1 | 4.2 |
| What is the estimated contract value in US dollars? *(not in tender)* | ✔ | ok | - | - |
| Which company won the previous jetty contract? *(not in tender)* | ✔ | ok | - | - |
| What is the required paint colour of the loading arms? *(not in tender)* | ✔ | ok | - | - |

## Compliance

| Requirement | Expected | AI verdict | OK |
|---|---|---|---|
| redundan | compliant | requires_manual_check | ✘ |
| 62443 | compliant | partially_compliant | ✘ |
| warranty | non_compliant | non_compliant | ✔ |
