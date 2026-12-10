#!/usr/bin/env bash
# Deploy the checked-out commit to this server's Docker stack: database backup, build, migrate, start, health check,
# and automatic rollback to the previous commit if the new one does not come up healthy.
#
# Used by the "deploy" job of .github/workflows/ci.yml (after all checks pass on main). Can also be run by hand on the
# server, from the repository folder:
#
#   bash infra/deploy/deploy-staging.sh --pull        # fetch main, fast-forward, deploy (rolls back on failure)
#   bash infra/deploy/deploy-staging.sh <prev-sha>    # deploy what is checked out; roll back to <prev-sha> on failure
#
# Server-specific settings stay in infra/docker/.env (never in git): e.g. YRFP_EMBEDDER_CPUS, YRFP_WEB_PORT.
# Optional: YRFP_BACKUP_DIR (default ~/yrfp-backups), YRFP_BACKUP_KEEP (default 7), YRFP_DEPLOY_HEALTH_TRIES (36 x 10 s).
# The database is never downgraded: migrations are additive, so the previous code runs on the new schema.
#
# UNVERIFIED DRAFT: review and test before relying on it for a shared environment.

set -Eeuo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"

prev_sha=""
if [[ "${1:-}" == "--pull" ]]; then
  [[ -z "$(git status --porcelain --untracked-files=no)" ]] || {
    echo "The server checkout has uncommitted changes to tracked files. Deployment stopped." >&2
    exit 1
  }
  prev_sha="$(git rev-parse HEAD)"
  echo "===== Pull main ====="
  git fetch origin main
  git merge --ff-only origin/main
elif [[ -n "${1:-}" ]]; then
  prev_sha="$(git rev-parse --verify "$1^{commit}")"
fi
new_sha="$(git rev-parse HEAD)"

project=yrfp
backup_dir="${YRFP_BACKUP_DIR:-$HOME/yrfp-backups}"
keep="${YRFP_BACKUP_KEEP:-7}"
services=(postgres redis clamav migrate api worker worker-fast scheduler library-worker gateway embedder web)
built=(migrate api worker worker-fast scheduler library-worker gateway embedder web)

cd infra/docker
[[ -f .env ]] || { echo "Missing infra/docker/.env on this server." >&2; exit 1; }
compose=(docker compose -p "$project" --env-file .env -f compose.yml)

step() { echo "===== $* ====="; }

backup() {
  if ! grep -qx postgres <<<"$("${compose[@]}" ps --status running --services 2>/dev/null || true)"; then
    echo "PostgreSQL is not running: no backup taken (first start)."
    return 0
  fi
  step "Back up the database"
  mkdir -p "$backup_dir" && chmod 700 "$backup_dir"
  backup_file="$backup_dir/yrfp-$(date -u +%Y%m%d-%H%M%S)-${new_sha:0:7}.dump"
  "${compose[@]}" exec -T postgres pg_dump -U yrfp -d yrfp -Fc >"$backup_file"
  [[ -s "$backup_file" ]] || { rm -f "$backup_file"; echo "The backup is empty. Deployment stopped." >&2; return 1; }
  chmod 600 "$backup_file"
  echo "Backup: $backup_file ($(du -h "$backup_file" | cut -f1))"
  # Keep the newest $keep backups (names are generated above, so ls is safe here).
  # shellcheck disable=SC2012
  ls -1t "$backup_dir"/yrfp-*.dump 2>/dev/null | tail -n +"$((keep + 1))" | xargs -r rm -f
}

clean_leftovers() {
  # An interrupted "up" can leave renamed containers ("<12 hex>_yrfp-<service>-1") that block the next start.
  local left
  left="$(docker ps -a --format '{{.Names}}' | grep -E '^[0-9a-f]{12}_yrfp-' || true)"
  if [[ -n "$left" ]]; then
    step "Remove leftover containers from an interrupted start"
    echo "$left" | xargs -r docker rm -f
  fi
}

start() {
  "${compose[@]}" config --quiet
  step "Build images ($(git rev-parse --short HEAD))"
  "${compose[@]}" build "${built[@]}"
  clean_leftovers
  step "Migrate and start services"
  "${compose[@]}" up -d --remove-orphans "${services[@]}"
}

healthy() {
  step "Wait for the API and the web app"
  local tries="${YRFP_DEPLOY_HEALTH_TRIES:-36}"
  for attempt in $(seq 1 "$tries"); do
    if "${compose[@]}" exec -T api python -c \
      'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/api/v1/health/ready", timeout=5)' \
      >/dev/null 2>&1 &&
      "${compose[@]}" exec -T web wget -q -O /dev/null http://127.0.0.1:8080/ >/dev/null 2>&1; then
      "${compose[@]}" ps
      return 0
    fi
    echo "Waiting for API/web health ($attempt/$tries)..."
    sleep 10
  done
  "${compose[@]}" ps
  "${compose[@]}" logs --tail 40 api migrate || true
  return 1
}

rollback() {
  trap - ERR
  set +e
  if [[ -z "$prev_sha" || "$prev_sha" == "$new_sha" ]]; then
    echo "Deployment of ${new_sha:0:7} failed; there is no previous commit to roll back to." >&2
    exit 1
  fi
  step "Deployment of ${new_sha:0:7} failed: rolling back to ${prev_sha:0:7}"
  git -C "$root" reset --hard "$prev_sha"
  if start && healthy; then
    echo "Rolled back to ${prev_sha:0:7}. The database was not downgraded. Backup: ${backup_file:-none}" >&2
  else
    echo "ROLLBACK FAILED: the stack is not healthy. Restore from backup: ${backup_file:-none} (RUNBOOKS section 3)." >&2
  fi
  exit 1
}

backup_file=""
backup
trap rollback ERR
start
healthy
trap - ERR
step "Deployed ${new_sha:0:7}"
