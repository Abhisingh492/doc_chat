#!/usr/bin/env bash
# One-time, idempotent Vercel setup (CLI only, no Git integration):
#   1. create + link the two projects (backend/ and frontend/)
#   2. push production env vars: backend <- repo-root .env, frontend <- computed URLs + Blob token
# Values are never printed.
#
#   scripts/vercel_setup.sh
#
# Reads from the environment or the repo-root .env:
#   VERCEL_TOKEN          (required) personal token, vercel.com/account/settings/tokens
#   VERCEL_SCOPE          team slug (optional; default: the token's default scope)
#   VERCEL_API_PROJECT    backend project name  (default docchat-api)
#   VERCEL_WEB_PROJECT    frontend project name (default docchat-web)
#   VERCEL_API_URL        backend public URL  (default https://<api project>.vercel.app)
#   VERCEL_WEB_URL        frontend public URL (default https://<web project>.vercel.app)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/.env"
[[ -f "$ENV_FILE" ]] || { echo "Missing $ENV_FILE (copy .env.example)"; exit 1; }

get() { grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//" || true; }

TOKEN="${VERCEL_TOKEN:-$(get VERCEL_TOKEN)}"
[[ -n "$TOKEN" ]] || { echo "VERCEL_TOKEN is not set"; exit 1; }
SCOPE="${VERCEL_SCOPE:-$(get VERCEL_SCOPE)}"
API="${VERCEL_API_PROJECT:-$(get VERCEL_API_PROJECT)}"; API="${API:-docchat-api}"
WEB="${VERCEL_WEB_PROJECT:-$(get VERCEL_WEB_PROJECT)}"; WEB="${WEB:-docchat-web}"
API_URL="${VERCEL_API_URL:-$(get VERCEL_API_URL)}"; API_URL="${API_URL:-https://$API.vercel.app}"
WEB_URL="${VERCEL_WEB_URL:-$(get VERCEL_WEB_URL)}"; WEB_URL="${WEB_URL:-https://$WEB.vercel.app}"

V=(npx --yes vercel@latest --token "$TOKEN")
[[ -n "$SCOPE" ]] && V+=(--scope "$SCOPE")

link_project() {  # dir name
  (cd "$ROOT/$1" && { "${V[@]}" project add "$2" >/dev/null 2>&1 || true; } && "${V[@]}" link --yes --project "$2" >/dev/null 2>&1)
  echo "linked $1/ -> $2"
}

set_env() {  # dir name value
  [[ -n "$3" ]] || return 0
  # Value goes through stdin (never on the command line); --force overwrites an existing value.
  (cd "$ROOT/$1" && printf '%s' "$3" | "${V[@]}" env add "$2" --environment production --force >/dev/null 2>&1)
  echo "  $1: set $2"
}

link_project backend "$API"
link_project frontend "$WEB"

echo "backend env (production):"
# Every backend setting present in .env, except eval-only and deployment-tooling values.
while IFS='=' read -r key _; do
  case "$key" in
    ""|\#*|VERCEL_*|LANGSMITH_*|EVAL_*|JUDGE_MODEL|APP_ENV|FRONTEND_ORIGINS) continue ;;
  esac
  set_env backend "$key" "$(get "$key")"
done < <(grep -E '^[A-Z][A-Z0-9_]*=.+' "$ENV_FILE")
set_env backend APP_ENV production
set_env backend FRONTEND_ORIGINS "$WEB_URL"

echo "frontend env (production):"
set_env frontend NEXT_PUBLIC_API_BASE_URL "$API_URL"
set_env frontend NEXT_PUBLIC_MAX_FILE_MB "$(get MAX_FILE_MB || true)"
set_env frontend BLOB_READ_WRITE_TOKEN "$(get BLOB_READ_WRITE_TOKEN)"
BLOB_TTL="$(grep -E '^BLOB_TTL_DAYS=' "$ROOT/frontend/.env.local" 2>/dev/null | cut -d= -f2- || true)"
set_env frontend BLOB_TTL_DAYS "${BLOB_TTL:-1}"

echo
echo "Done. Backend: $API_URL  Frontend: $WEB_URL"
echo "Next: scripts/deploy.sh (runs the gate, then deploys both)."
