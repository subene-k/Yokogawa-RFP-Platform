# Operations Runbooks

Phase 11 (Integration & stabilisation). These runbooks cover the Docker Compose stack in `infra/docker/compose.yml`
(dev / pilot). Production hosting is still open (Q-03): adapt the commands to the chosen platform, but keep the steps.

All commands run from the repository root in PowerShell. `dc` below means:

```powershell
docker compose -f infra\docker\compose.yml
```

> **Draft:** every command and setting here is an unverified draft. The engineering team must review it, run SAST and
> try it in a sandbox before using it on staging or production.

---

## 1. Services at a glance

| Service | Role | Stateful? | If it stops |
|---|---|---|---|
| `postgres` (pgvector) | All records, embeddings, audit log | **Yes** (`pgdata`) | Everything stops |
| `redis` | Celery queues, rate limiter | AOF (`redisdata`), can be rebuilt | Jobs and uploads queue up |
| `api` | REST API (FastAPI) | No | UI shows errors |
| `worker` | Tender processing, extraction, compliance, e-mail; also short jobs when `worker-fast` is down | No | Jobs wait in Redis |
| `worker-fast` | Short jobs a person waits for: summary, drafts, exports, template guidance (queue `interactive`, D-123) | No | Those jobs run on `worker`, behind long ones |
| `scheduler` | Due-date reminders, e-mail sweep (one instance only) | No | No reminders |
| `library-worker` / `library-bulk-worker` | Content Library indexing (browser / bulk import) | No | Library items stay "processing" |
| `gateway` | **Only** path to AI models; holds the Anthropic key | No | AI features answer "unavailable" |
| `ollama` *(optional, profile `local-ai`)* | Local Qwen3 4B model, only for `YRFP_GW_PROVIDER=hybrid` or `local`. **Not started by default**: the default setup is Claude only (D-114) | Model weights (`ollama-models`) | Hybrid only: local work fails over to Claude where it can |
| `embedder` | Self-hosted bge-m3 embeddings | Model cache (`models`) | Search falls back to keywords; indexing waits |
| `clamav` | Virus scan of every upload | Signatures (`clamdb`) | Uploads are refused (fail closed) |
| `web` | nginx + React app, the only published port (127.0.0.1:8080) | No | UI unreachable |
| `filestore` volume | Uploaded tenders, library files, exports | **Yes** | Downloads fail |
| `mailpit` | Dev-only test mailbox | No | Dev e-mails not visible |

Health: `GET /api/v1/health/live` (process up) and `GET /api/v1/health/ready` (database reachable). `dc ps` shows
container health.

---

## 2. Deploy / upgrade

### Staging: one click from GitHub (D-126)

1. Merge the release into `main` and push. The **Yokogawa RFP CI/CD** workflow runs every check (secret scan,
   backend, gateway, embedder, web). If all pass, its `deploy` job deploys staging automatically.
2. To deploy again without a new commit (for example after a server restart): GitHub → **Actions** →
   **Yokogawa RFP CI/CD** → **Run workflow** → branch `main` → **Run workflow**.
3. Follow the run in GitHub. The deploy job connects to the server over SSH, checks that the checkout is the
   Yokogawa RFP repository on a clean `main`, pulls the tested commit, and runs `infra/deploy/deploy-staging.sh`:
   - database backup to `~/yrfp-backups` (the newest 7 are kept; the deploy stops if the backup is empty);
   - removal of leftover containers from an interrupted start;
   - build, migrations (`migrate`), start of every service except Mailpit, Ollama and `library-bulk-worker`;
   - health check of the API and the web app (up to 6 minutes);
   - **automatic rollback** to the previous commit if the new one does not come up healthy. The database is never
     downgraded (migrations are additive).
4. One-time setup (infra team): GitHub environment `staging` with the secrets `DEPLOY_SSH_PRIVATE_KEY`,
   `DEPLOY_SSH_KNOWN_HOSTS`, `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PATH`; the deploy user is in the `docker` group and
   owns the checkout. Server-only settings live in the server's `infra/docker/.env`, never in git:
   `YRFP_EMBEDDER_CPUS=1.5` and `YRFP_WEB_PORT=8380` on the 2-CPU staging server.

**Manual fallback on the server** (same steps, same rollback):

```bash
cd /var/www/Yokogawa-RFP/Yokogawa-RFP-Platform
bash infra/deploy/deploy-staging.sh --pull
```

Never edit tracked files on the server (the deploy stops when the checkout has local changes); put server settings
in `infra/docker/.env`. Use Ctrl+C, never Ctrl+Z, to cancel a command.

### Other environments (manual)


1. Read the phase report and `DECISIONS.md` entries of the release. Check for new environment variables in
   `infra/docker/.env.example`.
2. **Back up first** (section 3).
3. Pull the release tag and rebuild every image built from `api.Dockerfile`, plus the gateway and web:

   ```powershell
   git fetch --tags; git checkout phase-11-frozen
   docker compose -f infra\docker\compose.yml build migrate api worker worker-fast scheduler library-worker library-bulk-worker gateway web
   ```

4. Apply migrations (the `migrate` service runs `alembic upgrade head` and seeds reference data), then start:

   ```powershell
   docker compose -f infra\docker\compose.yml up -d
   ```

   Migrations are additive only (project rule), so the previous image can still run against the new schema.
5. Smoke check: `python backend\scripts\smoke_test.py` (see its header), then sign in and open an RFP.
6. **Rollback:** check out the previous tag, rebuild, `up -d`. Do not downgrade the database. If a migration itself
   failed, restore the backup taken in step 2.

---

## 3. Backup and restore

What to back up: the **database** and the **`filestore` volume**, taken together. Redis, model caches and ClamAV
signatures can be rebuilt.

**Backup (daily, and before every upgrade):**

```powershell
$stamp = Get-Date -Format yyyyMMdd-HHmm
docker compose -f infra\docker\compose.yml exec -T postgres pg_dump -U yrfp -d yrfp -Fc > "backup\yrfp-$stamp.dump"
docker run --rm -v yrfp_filestore:/data -v ${PWD}\backup:/backup alpine tar czf /backup/filestore-$stamp.tgz -C /data .
```

Store backups encrypted and off the host. They contain customer tender data, so treat them like production data.
Keep at least 14 daily and 3 monthly copies, or whatever Yokogawa's retention policy says.

**Restore** (stack stopped except postgres):

```powershell
docker compose -f infra\docker\compose.yml stop api worker worker-fast scheduler library-worker library-bulk-worker web
docker compose -f infra\docker\compose.yml exec -T postgres dropdb -U yrfp --if-exists yrfp_restore
docker compose -f infra\docker\compose.yml exec -T postgres createdb -U yrfp yrfp_restore
Get-Content -AsByteStream backup\yrfp-<stamp>.dump | docker compose -f infra\docker\compose.yml exec -T postgres pg_restore -U yrfp -d yrfp_restore
```

Check the restored copy (row counts, the latest audit events), then swap names (`ALTER DATABASE yrfp RENAME TO
yrfp_old; ALTER DATABASE yrfp_restore RENAME TO yrfp;`), restore the file archive into `yrfp_filestore`, and start the
stack. **Test a restore at least once a quarter**: a backup nobody has restored is not a backup.

The audit table is append-only (a database trigger blocks updates and deletes). A restore brings back the audit log
as it was at backup time.

---

## 4. Secret rotation

Secrets live only in `infra/docker/.env` (gitignored) or the platform's secret store. Never in Git, tickets or chat.

| Secret | Effect of rotating | Steps |
|---|---|---|
| `YRFP_SECRET_KEY` | Every session is signed out | Generate 64 random characters, update `.env`, `dc up -d api worker worker-fast scheduler`. |
| `YRFP_GATEWAY_SERVICE_TOKEN` | API ↔ gateway ↔ embedder must change together | Update `.env`, then `dc up -d api worker worker-fast scheduler library-worker library-bulk-worker gateway embedder`. |
| `YRFP_GW_ANTHROPIC_API_KEY` | AI calls fail until the new key is in place | Create the new key in the Anthropic console, update `.env`, `dc up -d gateway`, revoke the old key. |
| `POSTGRES_PASSWORD` | Database login | `ALTER USER yrfp PASSWORD '...'` in psql, update `.env`, restart every api-image service. |
| `YRFP_OIDC_CLIENT_SECRET` | SSO sign-in | Rotate in the identity provider, update `.env`, `dc up -d api`. |
| `YRFP_MANDRILL_API_KEY` | Notification e-mail | Rotate in Mandrill, update `.env`, restart the worker. |

Rotate immediately if a secret may have leaked (pasted in a chat, committed, logged). Rotate the others yearly at
least. Check `git log -p -- '*.env'` returns nothing.

---

## 5. AI incidents

**Symptoms and first checks.** `dc logs gateway --since 30m` shows one line per AI call with skill, provider, model,
tokens, cost and error code. Request content is never logged. Settings → **AI Usage** shows the same per day.

| Error code (UI / logs) | Meaning | Action |
|---|---|---|
| `provider_no_credit` | Anthropic balance empty | Top up. In the default Claude-only setup every AI feature stops until then. Hybrid mode (if Ollama runs) falls back to the local model for requests that fit (D-089). |
| `provider_auth` / `provider_permission` | Key wrong or revoked | Rotate the key (section 4). |
| `provider_overloaded` / `provider_rate_limited` | Anthropic busy | Retries happen automatically. If it lasts, tell users AI is slow. |
| "The daily AI budget … is used up" | `YRFP_AI_DAILY_BUDGET_USD` reached (metered cost, UTC day) | Raise the budget in `.env` (and restart the api) only with the budget owner's OK. Resets at 00:00 UTC. |
| `local_timeout` / `local_unreachable` *(hybrid / local only)* | Ollama slow or down | `dc restart ollama`. Check `docker stats` for CPU or memory pressure (cap 4 GB). |
| `local_model_missing` *(hybrid / local only)* | Model not pulled | `dc exec ollama ollama pull qwen3:4b` |
| `insufficient_text` *(Phase 11)* | The document has almost no readable text (a blank or scanned page without OCR text) | Nothing is sent to the model. Ask the user to upload a text PDF or describe the file by hand. |
| `output_rejected` *(Phase 11)* | The model described the prompt instead of the document | In hybrid mode a local answer is retried on Claude automatically. If it repeats for one skill, route that skill to Claude (`YRFP_GW_CLOUD_SKILLS=["file-explainer"]`) or pin it to a stronger Claude model (`YRFP_GW_SKILL_MODELS`), then `dc up -d gateway`. |
| `invalid_json` / `output_truncated` | Model answer malformed or cut off | Retry. Extraction splits dense chunks itself (D-097). |

**Switch AI off quickly** (data-protection concern, runaway cost): set `YRFP_AI_ENABLED=false`, then
`dc up -d api worker`. The app keeps working without AI. Or set `YRFP_GW_PROVIDER=local` (needs the `local-ai` profile, section 6) to keep all data on the
machine.

**Suspected prompt injection** (a tender trying to steer the model): the gateway flags it (`injection_flags` in the
logs, D-030) but the call still runs, because tenders legitimately use imperative wording. AI output is always
reviewed by a person before approval. Report the document to the security contact.

---

## 6. Models: Claude only (default) and the optional local model

**Default (D-114):** `YRFP_GW_PROVIDER=anthropic`, profile `production`. Requirement extraction and compliance run on
Claude Opus; everything else (summary, drafts, chat, explainers, tags, export chapters) on Claude Haiku
(`YRFP_GW_SKILL_MODELS` pins single skills). `YRFP_GW_FALLBACK_TO_LOCAL=false`. No Ollama container.

**Optional local model (hybrid / local):** start it with `dc --profile local-ai up -d ollama`, pull the model once
(`dc exec ollama ollama pull qwen3:4b`), set `YRFP_GW_PROVIDER=hybrid` and `YRFP_GW_FALLBACK_TO_LOCAL=true`, then
`dc up -d gateway`. Phase 11 measurements on an 8-CPU / 7.6 GB host: chat answers took 1–5 minutes on CPU, the model
was once killed at its 4 GB memory cap, and chat accuracy was lower than on Claude (see `EVALUATION_REPORT.md`).
Use it only with a GPU server or when data must not leave the host.

* Routing: light and standard skills run locally, heavy skills (summary, extraction, compliance, drafts) run on Claude
  (D-089). Change it with `YRFP_GW_LOCAL_SKILLS` / `YRFP_GW_CLOUD_SKILLS` (JSON lists).
* A local answer that echoes the prompt is retried on Claude (Phase 11). Without a Claude key it fails as
  `output_rejected`, and is never shown as an answer.
* One request at a time on CPU: a long bulk library import slows chat. Pause it with `dc stop library-bulk-worker`.
* Model upgrade: pull the new tag, set `YRFP_GW_LOCAL_MODEL`, `dc up -d gateway`, then run the AI accuracy eval
  (section 9) before announcing the change.

---

## 7. Jobs stuck "processing"

1. `dc ps`: are `worker`, `worker-fast`, `library-worker` and `redis` up and healthy?
2. `dc logs worker --since 1h | Select-String -Pattern "ERROR|Traceback"`
3. A tender file stays *Processing*: open the RFP and use **Reprocess** (RFP owner), or restart the worker. Jobs are
   idempotent.
4. ClamAV down means uploads are refused. `dc restart clamav`. The first start takes about 2 minutes to load
   signatures.

---

## 8. Users and access

* Accounts come from SSO (OIDC) in staging and production. Local password login is refused outside dev and test.
* **Manage Users** (Admin): app role (Admin / Manager / Team Member / Approver) and business-domain membership
  (RSBM / DES). Domain membership decides what a user can see. Anything outside the user's domains answers 404.
* **Leaver:** deactivate the user in Manage Users (their sessions are revoked at once), and disable them in the identity provider. Then reassign their open sections
  (Assignments → Reassign).
* **Permission matrix** (Settings → Permissions) changes are audited. Analytics and AI cost are visible to
  Admin and Manager only (D-117, tested in `test_security.py`); Team Members cannot download exports.
* **Audit log:** Admin → Audit, with CSV export. The log is append-only.

---

## 9. Quality checks after a change

| Check | Command |
|---|---|
| Backend tests (one session at a time: shared embedded Postgres) | `cd backend; ..\.venv\Scripts\python -m pytest -q` |
| Gateway tests | `cd gateway; ..\.venv\Scripts\python -m pytest -q` |
| Web unit tests, types, lint | `cd web; npm test; npm run typecheck; npm run lint` |
| Browser E2E (live stack) | `$env:E2E_BASE_URL="http://127.0.0.1:8080"; $env:E2E_ADMIN_PASSWORD="<from .env>"; npx playwright test` |
| AI accuracy eval (live AI; costs a few Claude calls) | `.venv\Scripts\python backend\scripts\ai_accuracy_eval.py --env infra\docker\.env --out docs\eval\ai-eval-<date>.json --markdown docs\eval\ai-eval-<date>.md` |
| API response times | `.venv\Scripts\python backend\scripts\perf_check.py --env infra\docker\.env --markdown docs\eval\perf-<date>.md` |
| Production-like volume (dev only) | `dc exec -T api python - < backend\scripts\seed_volume.py`, then remove it with `-e SEED_VOLUME_REMOVE=1` |

Mock-AI E2E: stop `library-bulk-worker`, run `$env:YRFP_GW_PROVIDER="mock"; dc up -d gateway`, run the specs with
`E2E_AI=mock`, then restore with `dc up -d gateway library-bulk-worker`.

---

## 10. Master proposal TOC (Phase 12, DES-TMS)

* **Where the client's files live:** `backend/src/yrfp/outline/assets/des_tms/` (final template, customer view,
  compliance table) and `backend/src/yrfp/outline/catalog/des_tms_v1.json` (sections, triggers, codes). They are
  committed and ship in the image (D-118); nothing is read from `customer-data/` at run time.
* **New version of the client's TOC:** save the new `.docx` in `customer-data/`, then
  `cd backend; ..\.venv\Scripts\python scripts\build_master_toc_catalog.py "<path to the TOC docx>"`.
  Review the JSON diff (sections, codes, primary sections), run the backend tests, commit, and let CI/CD deploy.
* **Re-tag a tender that was extracted before Phase 12:** RFP → Proposal outline → "Tag … untagged" (Opus; roughly
  US$1–2 for a BAPCO-sized tender). Codes set by a person are kept.
* **Customer export blocked:** the alert lists the open points (rules not confirmed, unmapped or uncoded clauses, V / A
  codes when deviations are forbidden, architecture not reviewed). Fix them, or export with a reason (needs
  `override_validation`; audited as `export.override`).
* **Export failed with "Internal content would leak":** the leak check found internal text in the customer file.
  Look at the quoted lines; usually a buyer-facing clarification contains an internal note. Fix the text and export
  again.
* **Architecture drawings not found:** figures are read from Word proposals in the library on first search. Check the
  library item is a `.docx`, visible to the user's domain, and indexed. OCR flags need Tesseract (`YRFP_OCR_ENABLED`).
