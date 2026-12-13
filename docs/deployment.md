# Deployment (Vercel Hobby, CLI only)

The app deploys as **two Vercel projects** from the same folder tree, using the Vercel CLI (`vercel deploy`). Git integration is not used.

| Project | Root folder | Framework | URL (example) |
|---|---|---|---|
| `docchat-api` | `backend/` | FastAPI (entry `app/main.py:app`) | `https://docchat-api.vercel.app` (live) |
| `docchat-web` | `frontend/` | Next.js | `https://docchat-web-seven.vercel.app` (live demo) |

## 1. One-time setup

**Vercel token.** Create one at <https://vercel.com/account/settings/tokens> and add `VERCEL_TOKEN=…` to the repo-root `.env`. Optionally also set `VERCEL_SCOPE` (team slug) and `VERCEL_API_PROJECT` / `VERCEL_WEB_PROJECT` (project names, default `docchat-api` / `docchat-web`). A token avoids the interactive `vercel login` / `vercel link` prompts. You can still use those instead, in which case leave `VERCEL_TOKEN` empty.

**Blob store.** In the Vercel dashboard go to Storage → Create → Blob and choose **Private** access. Copy its read-write token into `.env` (`BLOB_READ_WRITE_TOKEN`). The setup script gives the same token to both projects.

**Pinecone.** Create an API key. The index is created automatically on first use (Starter plan: `aws`/`us-east-1`).

**Langfuse.** Create a project and keys. Set `LANGFUSE_BASE_URL` to your project's region (EU `https://cloud.langfuse.com`, US `https://us.cloud.langfuse.com`). Then sync the prompts once: `(cd backend && .venv/bin/python -m scripts.push_prompts)`.

## 2. Create projects and push environment variables

```bash
scripts/vercel_setup.sh
```

This script is idempotent and never prints values. It:
- creates the two projects if needed and links `backend/` and `frontend/` to them (`.vercel/project.json`)
- pushes every backend setting from `.env` to the backend project's **production** environment. Eval-only keys (`LANGSMITH_*`, `EVAL_*`, `JUDGE_MODEL`) and `VERCEL_*` are skipped. It also sets `APP_ENV=production` and `FRONTEND_ORIGINS=https://<web project>.vercel.app`
- sets the frontend's `NEXT_PUBLIC_API_BASE_URL=https://<api project>.vercel.app`, `BLOB_READ_WRITE_TOKEN` and `BLOB_TTL_DAYS`

If Vercel gives a project a different domain (because `<name>.vercel.app` is taken), set `VERCEL_API_URL` / `VERCEL_WEB_URL` in `.env` and re-run the script. Then redeploy, because `NEXT_PUBLIC_*` values are baked in at build time.

To manage variables by hand instead: `(cd backend && npx vercel@latest env add NAME production)`. [configuration.md](configuration.md) lists every variable.

## 3. Deploy (gate first)

```bash
scripts/deploy.sh            # runs scripts/gate.sh, then deploys backend and frontend to production
scripts/deploy.sh --preview  # same, as preview deployments
```

`deploy.sh` refuses to deploy if the gate fails or a folder isn't linked. To deploy one app by hand: `(cd backend && npx vercel@latest deploy --prod)`.

## 4. What Vercel configures from the repo

- `backend/vercel.json`: `"framework": "fastapi"` (projects created with the CLI have no framework preset, and without it Vercel looks for a legacy `api/` folder), function `app/main.py` with `maxDuration: 300` (the Hobby maximum with fluid compute), test and scripts files excluded from the bundle, and a **daily** cron at 04:00 UTC calling `/api/cron/cleanup` (Hobby only allows daily cron jobs). Vercel sends `Authorization: Bearer $CRON_SECRET` when `CRON_SECRET` is set.
- `frontend/vercel.json`: `"framework": "nextjs"` (same reason; without it the site is served as static files and returns 404).
- `backend/.python-version`: Python 3.13.
- `backend/.vercelignore` and `frontend/.vercelignore`: keep the venv, tests, caches and local env files out of uploads.

## 5. Verify the deployment

1. `curl https://docchat-api.vercel.app/api/health` should show `"groq": true, "pinecone": true, "blob": true, "langfuse": true`.
2. Open the frontend, upload one file of each type (the eval corpus in `evals/sample_docs/files/` works well), ask a question, open a citation and give feedback.
3. In Langfuse, check the `ingest` and `chat` traces and the `user_feedback` score.
4. Optional: trigger the cleanup job from the Vercel dashboard (Cron Jobs → Run).

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Browser shows "Can't reach the server" | `NEXT_PUBLIC_API_BASE_URL` wrong (redeploy the frontend after changing it), or the frontend origin is missing from `FRONTEND_ORIGINS` (CORS) |
| `invalid_upload` on register | The frontend and backend use different Blob stores, or the upload is older than `UPLOAD_CLAIM_WINDOW_S` |
| `quota_exhausted` | Groq daily limit reached. Wait for the reset or switch `LLM_MODEL` |
| Ingestion stuck at "Waiting for the search index" | Pinecone is still indexing. The UI resumes automatically, up to 30 calls |
| `The pattern "app/main.py" defined in functions doesn't match any Serverless Functions inside the api directory` | Framework preset missing. Keep `"framework": "fastapi"` in `backend/vercel.json` |
| Frontend URL returns 404 after a successful deploy | Framework preset missing. Keep `"framework": "nextjs"` in `frontend/vercel.json` |
| Production domain is `<name>-xyz.vercel.app`, not `<name>.vercel.app` | The name was taken. Set `VERCEL_WEB_URL`/`VERCEL_API_URL` in `.env`, re-run `scripts/vercel_setup.sh`, redeploy |
| Function bundle too large | Make sure `.venv` isn't uploaded (`backend/.vercelignore`) |
