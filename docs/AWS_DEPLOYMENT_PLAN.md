# AWS Deployment Plan (draft)

> **Status: unverified draft.** Instance sizes, prices, memory and speed figures are estimates; the configuration
> files are drafts. The engineer deploying them is accountable for review, static analysis (SAST) and sandbox testing
> before anything reaches staging or production.
>
> **Hosting is not decided yet.** Q-03 ([OPEN_QUESTIONS.md](OPEN_QUESTIONS.md)) and
> [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) still assume a Yokogawa-approved private cloud (Azure). Choosing
> AWS needs Yokogawa IT approval, a DECISIONS entry (updating D-040 / D-089 for this deployment) and a data-residency
> choice (for example Singapore `ap-southeast-1` or Tokyo `ap-northeast-1`) **before** real tender data is deployed.

## 1. Final decisions

| # | Decision | Reason |
|---|---|---|
| 1 | **One small server: 8 GB RAM / 2 vCPU** (EC2 `m7i.large`, or a Lightsail 8 GB instance), Docker Compose | Lowest cost that runs the platform; fits pilot volumes |
| 2 | **No local model (Ollama) on this server**; all AI on Claude | Ollama + Qwen3 4B needs 3.5-5 GB RAM and gives minute-long answers on 2 vCPU; Claude Haiku answers in seconds for about USD 0.001 per chat |
| 3 | **Claude Haiku 5.5 by default; Claude Opus 5.5 only for requirement extraction and compliance** | A missed mandatory requirement or a wrong compliance verdict is costly (D-040); everything else is short or human-reviewed |
| 4 | **Postgres in Docker on the same server** (`pgvector/pgvector:0.8.0-pg16`), tuned for 8 GB, data on the encrypted EBS volume, nightly backup to S3 | Saves the RDS cost (~USD 25-40 / month); RDS remains the upgrade path (section 9) |
| 5 | **bge-m3 embedder stays on the server** (CPU), capped at 1.5 CPU / 3 GB | Library search needs it; text stays in-house (D-048) |
| 6 | **Bulk library imports run on the dev laptop**, then the database and files are copied to AWS | Indexing thousands of files on 2 vCPU would take days and starve the app |
| 7 | Redis stays in a container; files stay on an encrypted volume | Enough for one server; S3 is a later code change |
| 9 | **Ollama is optional in `compose.yml`** (profile `local-ai`, not started by default); the dev stack also runs Claude only | Frees 4 GB RAM and up to 8 CPUs on the dev machine; `--profile local-ai` brings it back for hybrid / local mode |
| 8 | Secrets in **AWS Secrets Manager**; ALB with TLS in front of `web` only; no public IP, no SSH | Org security policy |

Files for this plan:

- [`infra/docker/compose.prod.yml`](../infra/docker/compose.prod.yml): production override for `compose.yml`.
- [`infra/docker/env.prod.example`](../infra/docker/env.prod.example): placeholder settings. The real file is
  `infra/docker/.env.prod` (git-ignored), rendered from Secrets Manager.
- [`infra/docker/compose.yml`](../infra/docker/compose.yml): `ollama` moved to the `local-ai` profile; the gateway now
  receives `YRFP_GW_SKILL_MODELS` and `YRFP_GW_FALLBACK_TO_LOCAL` (dev defaults `{}` / `true`).
- [`infra/docker/.env.example`](../infra/docker/.env.example): documents the Claude-only settings.

```
docker compose -f compose.yml -f compose.prod.yml --env-file .env.prod up -d
```

Validated locally with `docker compose ... config` (placeholders), and the gateway was checked to resolve each skill
to the model below. Not yet run on AWS.

## 2. Models per skill

| Skill | Model | Effort |
|---|---|---|
| `extract-rfp-requirements` | **Opus 5.5** | high |
| `assess-compliance` | **Opus 5.5** | medium |
| `rfp-summary` | Haiku 5.5 (1M-token context, so whole tenders fit) | medium |
| `rfp-generator` (AI drafts) | Haiku 5.5 | medium |
| `chat`, `rfp-refine-response`, `derive-key-dates`, `export-synthesise`, `bid-fit` | Haiku 5.5 | medium |
| `file-explainer`, `auto-tag`, `classify-section`, `template-analysis` | Haiku 5.5 | low |

Set by `YRFP_GW_MODEL_HEAVY=claude-opus-5-5`, `YRFP_GW_MODEL_STANDARD` / `_LIGHT=claude-haiku-5-5` and
`YRFP_GW_SKILL_MODELS={"rfp-summary":"claude-haiku-5-5","rfp-generator":"claude-haiku-5-5"}`. `compose.yml` does not
pass `YRFP_GW_SKILL_MODELS` to the gateway; `compose.prod.yml` does, and makes it required so a missing value fails
at start instead of silently running summaries and drafts on Opus. After deployment, check the `ai_calls` records to
confirm which model answered.

Notes:

- Run the fictional evaluation set (`backend/scripts/ai_accuracy_eval.py`, Phase 11) with summary and drafts on Haiku
  before go-live. If draft wording is too weak, set `rfp-generator` to `claude-sonnet-5-5`.
- Haiku has no server-side refusal fallback (D-040): a refusal is reported as an error.
- Haiku prompts above 100K tokens cost USD 0.50 / 2.50 per MTok instead of 0.10 / 0.50; still cheap.
- `YRFP_AI_DAILY_BUDGET_USD` caps the daily cost per tenant; also set an Anthropic billing alert.
- **No fallback:** if the Claude credit runs out, AI features stop (the rest of the platform keeps working).
  `YRFP_GW_FALLBACK_TO_LOCAL=false` because there is no local model.

Rough AI cost per tender (estimates, D-040 prices, prompt caching on): extraction on Opus ~USD 0.5-1.5, compliance on
Opus ~0.5-1.5, summary, drafts and chat on Haiku ~0.05-0.30: **about USD 1-3 per tender**.

## 3. Memory budget on 8 GB (estimates; check with `docker stats`)

| Service | Cap in compose.prod.yml | Typical use |
|---|---|---|
| embedder (bge-m3) | 3 GB, 1.5 CPU | ~2.5 GB |
| postgres (shared_buffers 256 MB) | 1 GB | ~0.5-0.8 GB |
| clamav | 2.5 GB | ~1.2 GB (about double during a signature reload) |
| library-worker (concurrency 1) | 1 GB, 1.5 CPU | ~0.5-0.8 GB |
| api | 768 MB | ~0.4 GB |
| worker (concurrency 1) | 768 MB | ~0.4 GB |
| worker-fast (concurrency 1, queue `interactive`, D-123) | 512 MB | ~0.3 GB |
| redis | 384 MB | ~0.1 GB |
| scheduler, gateway | 256 MB each | ~0.15 GB each |
| web (nginx) | 128 MB | small |
| OS + Docker | - | ~0.7 GB |
| **Total** | caps sum above 8 GB on purpose | **~7-7.5 GB** (tight: swap is required) |

Not started in production (Compose profiles): `ollama` (`local-ai`), `mailpit` (`dev`), `library-bulk-worker`
(`bulk`). If memory stays above ~7.5 GB or the host swaps heavily, move Postgres to RDS (section 9) or use a 16 GB
instance (`m7i.xlarge`, ~USD 147 / month). Add a **4 GB swap file** as a safety net. To stop a ClamAV reload doubling its memory,
set `ConcurrentDatabaseReload no` in a mounted `clamd.conf` (follow-up; not in the override yet).

## 4. AWS resources and cost

Approximate on-demand prices for us-east-1; Singapore / Tokyo are about 15-25 % higher. Check the AWS Pricing
Calculator for the chosen region.

| Resource | Size | ~USD / month |
|---|---|---|
| EC2 `m7i.large` (2 vCPU, 8 GB) | 24x7 | ~74 |
| EBS gp3, encrypted | 60 GB (images ~4 GB, bge-m3 2.2 GB, ClamAV, file store, swap) | ~5 |
| S3 bucket for database backups (SSE-KMS, lifecycle 30-90 days) | - | ~1-3 |
| Application Load Balancer | 1 | ~20+ |
| NAT gateway | 1 | ~35 + data |
| Secrets Manager, CloudWatch Logs, VPC endpoints | - | ~10-30 |
| **Infrastructure total** | | **~USD 145-175** + Claude usage |

- Avoid burstable instances (`t3` / `t4g`, Lightsail bundles): embedding and OCR use up the CPU credits and everything
  slows down. If Lightsail is used anyway, watch the burst balance and close its default open ports (22, 80).
- A 1-year Savings Plan lowers the EC2 cost by about 30-40 %.
- Lightsail alternative: a Lightsail 8 GB bundle, a Lightsail managed database and the Lightsail load balancer are
  cheaper and simpler, but with burstable CPU, fewer network controls and only default-VPC peering.

## 5. Network and security

```
Internet / Yokogawa VPN
        |
   [ALB :443, ACM TLS, WAF]            public subnets (ALB, NAT gateway only)
        |  8080 (from ALB SG only)
   [EC2 m7i.large: Compose stack]      private subnet, no public IP
     web, api, worker, worker-fast, library-worker, scheduler, gateway, embedder, clamav, redis, postgres
        |
   VPC endpoints: S3, Secrets Manager, SSM, ECR, CloudWatch Logs
   NAT egress only for: Anthropic API, ClamAV signature updates, Mandrill, OS / image updates
```

| Security group | Inbound | Source |
|---|---|---|
| alb-sg | 443 (80 redirects to 443) | Yokogawa IP ranges / VPN if possible; otherwise 0.0.0.0/0 with WAF |
| app-sg | 8080 | alb-sg only |

- `web` binds to the host's private IP (`YRFP_WEB_BIND_IP`); all other ports stay inside Docker.
- Shell access through SSM Session Manager; no SSH key, no port 22.
- Postgres: not published to the host (Docker network only); data on the encrypted EBS volume; nightly backup to S3
  (section 6); EBS snapshots via Data Lifecycle Manager as a second copy.
- Secrets: the instance role reads Secrets Manager at boot and writes `infra/docker/.env.prod` (mode 0600, root only,
  preferably on tmpfs). Never in the AMI, user-data, Git or logs.
- Production settings enforced by the API (`YRFP_ENV=prod`): OIDC configured, local login off, secure cookies,
  ClamAV on, no wildcard origins.
- ALB health check: `GET /` on port 8080 (the SPA). Set the ALB idle timeout to at least 120 s while chat is still
  synchronous (section 7).

> **Firewall warnings (org policy):** never open 22, 5432, 6379, 8200 or 11434 to `0.0.0.0/0`, and never publish the
> Postgres port from `compose.yml`; do not give the server a
> public IP; restrict NAT egress where an allowlist or egress proxy is possible.
>
> **Drift warning:** build the VPC, security groups, ALB, backup bucket and secrets with Terraform or CDK. Console changes made by
> hand drift from the code and from `compose.prod.yml`.

### Claude endpoint: Anthropic API vs Amazon Bedrock

Q-03 settled on the Anthropic API direct (D-023). Bedrock would keep calls inside AWS with IAM authentication (no API
key), but needs a gateway provider change (Bedrock client and model IDs), a check that the 5.5 models and the features
the gateway uses (server-side refusal fallback, `output_config` effort / format) are available on Bedrock in the
chosen region, and a DECISIONS entry updating D-023.

## 6. Database backup and library data

### Nightly backup (Postgres in Docker)

A host cron job (or a systemd timer) at a quiet hour, using the instance role (no keys on disk):

```
docker compose -f compose.yml -f compose.prod.yml --env-file .env.prod exec -T postgres \n  pg_dump -U yrfp -d yrfp -Fc | aws s3 cp - s3://<backup-bucket>/yrfp/$(date -u +%F).dump --sse aws:kms
```

- Bucket: private, Block Public Access on, SSE-KMS, versioning, lifecycle expiry (30-90 days), reached through the S3
  VPC endpoint. The instance role may only `PutObject` to this prefix.
- Test a restore into a scratch container every month (`pg_restore` into a fresh `pgvector/pgvector:0.8.0-pg16`).
- EBS snapshots (Data Lifecycle Manager, daily) as a second copy of the database and the file store.

### Library data: bulk import on the laptop

1. Run the bulk import on the dev laptop (same bge-m3 model, so vectors are compatible).
2. `pg_dump -Fc` the laptop database and `pg_restore` it into the server's Postgres container; copy the file store to
   the server's `filestore` volume.
3. Transfer encrypted only: through an S3 bucket with server-side encryption and a short expiry, or over SSM. No open
   ports, no public links.
4. On the server, `library-worker` handles everyday uploads one at a time. For a small re-index:
   `docker compose ... --profile bulk up -d library-bulk-worker`, then stop it.

## 7. Expected speed (estimates)

| Task | Dev laptop today (CPU Qwen3 4B) | This server (Claude) |
|---|---|---|
| Chat answer | 1-5 min | ~2-8 s |
| Library search | ~6 s (5 s embedding on a busy CPU + 1 s SQL) | ~1-3 s |
| Tender summary / extraction | Claude | same (Claude does the work) |
| Upload indexing | background | background, slower on 2 vCPU |

### Phase 12 proposal: every AI action in the background

Already background jobs with a status: tender ingest, summary, extraction, drafts (`queued` / `generating`), bulk
drafts, compliance, export, template guidance, library indexing. Still answered inside the request: **chat** (D-075),
**refine response**, **bid-fit**.

1. Turn these into jobs: the API returns a job ID at once, the UI shows "Generating..." and polls every 2-3 s, then the
   result or an error with Retry.
2. A separate `interactive` Celery queue and worker (concurrency 1, ~300 MB) so a chat question never waits behind a
   long extraction. *Done for summary, drafts and exports (D-123, `worker-fast`).*
3. After an upload, chain ingest, summary and extraction automatically; start drafts and compliance on a click or after
   a "bid" decision (no Opus spend on tenders that are not bid).
4. Notify on completion of long jobs (Phase 7 notifications).
5. Optional: escalate from Haiku to Opus automatically when an answer fails schema validation or comes back
   incomplete, plus a "Re-check with Opus" button; Message Batches API (about 50 % cheaper) for non-urgent bulk work.

## 8. Per-proposal-type AI profiles (DES-TMS, DES-Blending, RSBM)

In place (D-034): the selected proposal types' AI context goes into the summary prompt; library retrieval and drafting
are limited to the RFP's types plus shared content. A profile would add, per type, as versioned admin-editable data: a
checklist of expected scope areas, a glossary, and 2-3 approved example answers. Profiles focus the prompt; they do
**not** remove the need to read the whole tender for summary and extraction.

## 9. Later options (not in this deployment)

| Option | When | Note |
|---|---|---|
| Local model on a separate GPU host (g6.xlarge, L4 24 GB, ~USD 0.80/h) | Offline fallback or data that must stay in AWS | Qwen3 14B + GPU embedder; stop it out of hours; needs a local-to-Claude fallback in the gateway |
| Shared inference service for other projects | Several projects need a local model | Own VPC, authenticating proxy (LiteLLM MIT / vLLM Apache-2.0), per-project keys; Yokogawa's written agreement before sharing hardware with other clients' projects |
| Amazon RDS for Postgres | Memory pressure on the 8 GB host, or managed backups / point-in-time recovery wanted | Point `YRFP_DATABASE_URL` at RDS (TLS `sslmode=verify-full`, RDS CA bundle mounted read-only); ~USD 25-40 / month |
| S3 file store, ElastiCache, ECS | More than one app node | S3 is a code change |
| Small local model on this server | Not recommended | Only Apache-2.0 / MIT models (e.g. `qwen3:1.7b`); too weak for summary or extraction |

## 10. Next steps

1. Yokogawa IT decision on AWS and the region (Q-03); DECISIONS entry for this plan.
2. Terraform / CDK: VPC, subnets, security groups, ALB + ACM, backup bucket, Secrets Manager, VPC endpoints, IAM
   instance role.
3. Server: Ubuntu 24.04 or Amazon Linux 2023, Docker Engine + Compose plugin (2.24+), SSM agent, 4 GB swap, nightly
   backup job (section 6).
4. Render `.env.prod` from Secrets Manager; `docker compose -f compose.yml -f compose.prod.yml --env-file .env.prod up -d`.
5. Copy the library database and files from the laptop (section 6); test one backup restore.
6. Quality check on Haiku (section 2); measure memory and speed (sections 3 and 7).
7. Review, SAST and sandbox testing before staging (no shared staging deployment without explicit approval).
