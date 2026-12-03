# AI accuracy evaluation — 2026-12-03 02:52 UTC

Fictional gold tender `EVAL Fictional Jetty Terminal Automation 2026-12-03 02:52`, live stack `http://127.0.0.1:8080`, 2570 s.

| Area | Result | Model / provider |
|---|---|---|
| Summary | 100% of checks (all passed) | claude-haiku-5-5 / anthropic |
| Extraction recall | 100% of 12 gold requirements; 14 extracted; 'shall' → mandatory 12/12; missed: none | claude-haiku-5-5 / anthropic |
| File explainer | subject named: True, no echo: True | ai |
| Near-empty guard | passed (suggest → 409 insufficient_text) | no AI call |
| Chat grounded answers | 5/8 (prompt echo: 0) | None, local/qwen3:4b |
| Chat honest 'not found' | 2/3 | |
| Compliance verdicts | 1/3 | claude-haiku-5-5 |

## Chat

| Question | OK | Status | Sources | Seconds |
|---|---|---|---|---|
| When is the bid submission deadline? | ✘ | ok | 0 | 324.6 |
| How many truck loading bays are in scope? | ✔ | ok | 3 | 294.9 |
| Which SIL level does the overfill protection need? | ✔ | ok | 2 | 60.8 |
| Which cybersecurity standard applies? | ✔ | ok | 1 | 283.5 |
| How many operators must be trained? | ✔ | ok | 3 | 222.4 |
| Where is the factory acceptance test held? | ✘ | failed | 0 | 3.7 |
| How long is the warranty? | ✘ | ok | 3 | 223.6 |
| Who is the contact for clarifications? | ✔ | ok | 1 | 162.8 |
| What is the estimated contract value in US dollars? *(not in tender)* | ✔ | ok | – | – |
| Which company won the previous jetty contract? *(not in tender)* | ✘ | ok | – | – |
| What is the required paint colour of the loading arms? *(not in tender)* | ✔ | ok | – | – |

## Compliance

| Requirement | Expected | AI verdict | OK |
|---|---|---|---|
| redundan | compliant | requires_manual_check | ✘ |
| 62443 | compliant | requires_manual_check | ✘ |
| warranty | non_compliant | non_compliant | ✔ |
