#!/usr/bin/env bash
# Deploy both Vercel projects with the CLI, but only after the gate passes.
#
#   scripts/deploy.sh            # gate, then production deploy of backend and frontend
#   scripts/deploy.sh --preview  # gate, then preview deploys
#
# First time: scripts/vercel_setup.sh (creates/links the projects and pushes env vars).
# Auth: VERCEL_TOKEN from the environment or the repo-root .env (or a prior `vercel login`).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
get() { grep -E "^$1=" "$ROOT/.env" 2>/dev/null | tail -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' || true; }
TOKEN="${VERCEL_TOKEN:-$(get VERCEL_TOKEN)}"
SCOPE="${VERCEL_SCOPE:-$(get VERCEL_SCOPE)}"

VERCEL=(npx --yes vercel@latest)
[[ -n "$TOKEN" ]] && VERCEL+=(--token "$TOKEN")
[[ -n "$SCOPE" ]] && VERCEL+=(--scope "$SCOPE")
PROD=(--prod)
[[ "${1:-}" == "--preview" ]] && PROD=()

for app in backend frontend; do
  if [[ ! -f "$ROOT/$app/.vercel/project.json" ]]; then
    echo "$app is not linked to a Vercel project. Run scripts/vercel_setup.sh first." >&2
    exit 1
  fi
done

"$ROOT/scripts/gate.sh"

printf '\n==> Deploying backend\n'
(cd "$ROOT/backend" && "${VERCEL[@]}" deploy "${PROD[@]}" --yes)
printf '\n==> Deploying frontend\n'
(cd "$ROOT/frontend" && "${VERCEL[@]}" deploy "${PROD[@]}" --yes)
