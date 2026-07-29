# Deploy the frontend on Vercel — detailed steps

This guide deploys the **React + Vite** UI in `frontend/` to
[Vercel](https://vercel.com). The **API stays elsewhere** (FastAPI Cloud, Railway, etc.).

| Piece | Where it runs |
|-------|----------------|
| UI (this guide) | **Vercel** |
| API + fairscape-cli + Groq | **FastAPI Cloud / Railway** (not Vercel) |

Official: [vercel.com/docs](https://vercel.com/docs) · Vite on Vercel is a first-class framework.

---

## Prerequisites

1. **GitHub account** with this project pushed (or ready to import).
2. **Vercel account** — sign up with GitHub at [vercel.com/signup](https://vercel.com/signup) (Hobby free tier is fine).
3. **Backend already live**, with a public HTTPS URL, for example:
   - FastAPI Cloud: `https://YOUR_APP.fastapicloud.dev`
   - Railway: `https://YOUR_APP.up.railway.app`
4. Backend env already set:
   - `GROQ_API_KEY` (if using agent)
   - `APP_API_KEY` (recommended)
   - `CORS_ORIGINS` will be updated after you know your Vercel URL

---

## How the split deploy works

```
Browser
  │
  ├─ loads SPA from  https://your-app.vercel.app
  │
  └─ fetch API  ──►  https://YOUR_API…/api/run
                     (VITE_API_BASE + /api/…)
```

Vite **bakes** `VITE_API_BASE` into the JS bundle at **build time**.  
Changing it later requires a **redeploy** of the frontend.

The UI never receives `GROQ_API_KEY`. Only the backend does.

---

## Step 1 — Push the project to GitHub

If you have not already:

```bash
cd fairscape-agent-demo
git status
# ensure .env is ignored
git add .
git commit -m "Fairscape agent demo with Vercel frontend config"
git remote add origin https://github.com/<you>/<repo>.git   # if needed
git push -u origin main
```

Confirm these exist in the repo:

```text
frontend/
  package.json
  vite.config.js
  vercel.json
  src/App.jsx
  src/api.js
```

---

## Step 2 — Create a Vercel project from GitHub

1. Open [https://vercel.com/new](https://vercel.com/new).
2. **Import** your GitHub repository (authorize Vercel if prompted).
3. Configure the project:

| Setting | Value |
|---------|--------|
| **Framework Preset** | Vite (auto-detected) |
| **Root Directory** | **`frontend`** ← critical |
| **Build Command** | `npm run build` (default) |
| **Output Directory** | `dist` (default) |
| **Install Command** | `npm install` (default) |

Click **Edit** next to Root Directory → select **`frontend`** → Continue.

Do **not** leave Root Directory as the monorepo root, or the build will look for `package.json` in the wrong place.

---

## Step 3 — Set environment variables (before first production build)

In the same import screen, or later under  
**Project → Settings → Environment Variables**:

| Name | Value | Environments |
|------|--------|----------------|
| `VITE_API_BASE` | `https://YOUR_APP.fastapicloud.dev` | Production, Preview, Development |

Rules for `VITE_API_BASE`:

- **HTTPS** URL of the API
- **No trailing slash**  
  Good: `https://my-api.fastapicloud.dev`  
  Bad: `https://my-api.fastapicloud.dev/`
- Do **not** append `/api` — the client adds `/api/...` itself

### What **not** to put on Vercel

| Variable | Why not |
|----------|---------|
| `GROQ_API_KEY` | Secret; browser-visible if prefixed with `VITE_` |
| `APP_API_KEY` as `VITE_APP_API_KEY` | Embedded in the public JS bundle — anyone can read it |

Prefer: users enter `APP_API_KEY` in the UI (**Deploy API key** box → sessionStorage).

Only use `VITE_APP_API_KEY` for a **private** demo you accept may leak.

---

## Step 4 — Deploy

Click **Deploy**.

Wait for the build log:

```text
✓ built in …
```

On success, Vercel shows a URL like:

```text
https://fairscape-agent-frontend-xxxx.vercel.app
```

or your project name:

```text
https://<project-name>.vercel.app
```

Copy that URL (call it `https://YOUR_UI.vercel.app`).

---

## Step 5 — Fix CORS on the backend

The browser origin is now the **Vercel** host. The API must allow it.

### FastAPI Cloud

Dashboard → App → **Environment Variables**:

| Name | Value |
|------|--------|
| `CORS_ORIGINS` | `https://YOUR_UI.vercel.app` |

Or for demos with preview URLs:

```text
CORS_ORIGINS=https://YOUR_UI.vercel.app,https://YOUR_UI-git-main-xxx.vercel.app
```

Quick-and-loose (less secure):

```text
CORS_ORIGINS=*
```

Then **Save and Redeploy** the API (or `fastapi deploy` again if required for env to apply).

### Railway / other

Set the same `CORS_ORIGINS` on the API service and redeploy if needed.

This app reads `CORS_ORIGINS` as a comma-separated list (see `backend/main.py`).

---

## Step 6 — Verify end-to-end

1. Open `https://YOUR_UI.vercel.app`.
2. Status card should show **provider**, **model**, **tools** (loaded from API).
3. If `auth_required` is true:
   - Enter your server `APP_API_KEY` in **Deploy API key** → **Save**.
4. Click **Run scripted demo (no LLM)** or **Run Agent**.

### Browser DevTools checks

- **Network** tab: requests go to  
  `https://YOUR_API…/api/provider`, `/api/run`, etc.  
  **not** to `….vercel.app/api/...` (unless you forgot `VITE_API_BASE`).
- If you see calls to `….vercel.app/api/...` → env missing at build time → set `VITE_API_BASE` and **Redeploy**.
- CORS error in console → fix `CORS_ORIGINS` on API and redeploy API.

### Curl API (sanity)

```bash
curl -sS https://YOUR_API/health
curl -sS https://YOUR_API/api/provider
```

---

## Step 7 — Optional: custom domain

1. Vercel → Project → **Settings → Domains** → add `demo.yourdomain.com`.
2. Add the DNS records Vercel shows.
3. Update backend:

```text
CORS_ORIGINS=https://demo.yourdomain.com
```

4. Redeploy API if needed.

---

## Step 8 — Redeploys and previews

| Event | What happens |
|-------|----------------|
| Push to `main` | Production redeploy (if Git connected) |
| Pull request | Preview URL (`*.vercel.app`) |
| Change `VITE_API_BASE` | Must **Redeploy** frontend (env is build-time) |

For PR previews calling the same API, either:

- keep `CORS_ORIGINS=*`, or  
- add preview origins as they appear, or  
- use a wildcard policy only if your stack supports it (this app uses an explicit list or `*`).

---

## CLI alternative (`vercel` CLI)

```bash
# Install once
npm i -g vercel

cd fairscape-agent-demo/frontend

# Login (browser)
vercel login

# Link project / first deploy (follow prompts)
# Set root to this directory when asked
vercel

# Production deploy
vercel --prod
```

Set env vars:

```bash
vercel env add VITE_API_BASE production
# paste: https://YOUR_API.fastapicloud.dev

vercel --prod
```

Or use the dashboard (often easier for env).

---

## Local development vs Vercel

| Mode | API target |
|------|------------|
| `npm run dev` in `frontend/` | Vite **proxy** `/api` → `localhost:8000` (see `vite.config.js`). **Ignores** `VITE_API_BASE` for same-origin `/api` unless you set it and the client uses absolute URLs. |
| With `VITE_API_BASE=https://…` at dev/build | Browser calls remote API directly |
| Vercel production | Must set `VITE_API_BASE` at **build** |

### Local UI against **remote** API

```bash
cd frontend
export VITE_API_BASE=https://YOUR_API.fastapicloud.dev
npm run dev
```

### Local UI against **local** API

```bash
# terminal 1 — backend
cd backend && source .venv/bin/activate
export FAIRSCAPE_WORKSPACE="$(pwd)/workspace"
uvicorn main:app --reload --port 8000

# terminal 2 — frontend (no VITE_API_BASE)
cd frontend && npm run dev
# uses proxy: /api → http://localhost:8000
```

---

## Project files involved

| File | Role |
|------|------|
| `frontend/vercel.json` | Vite build, SPA rewrites, security headers |
| `frontend/src/api.js` | `VITE_API_BASE` + `/api` paths + optional API key header |
| `frontend/package.json` | `npm run build` → `vite build` |
| `backend/main.py` | `CORS_ORIGINS` allowlist |

`api.js` builds URLs like:

```text
${VITE_API_BASE}/api/run
${VITE_API_BASE}/api/provider
```

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| Blank page / build failed | Root Directory must be **`frontend`**; check build logs |
| UI loads but “Failed to reach backend” | Set `VITE_API_BASE` and **redeploy** frontend |
| Network calls go to `*.vercel.app/api/...` | `VITE_API_BASE` empty at build — set it, redeploy |
| CORS blocked | Set API `CORS_ORIGINS` to exact Vercel URL (scheme + host, no path) |
| 401 on Run Agent | Enter `APP_API_KEY` in UI, or unset API auth for open demo |
| Provider shows key missing | Backend `GROQ_API_KEY` not set / not redeployed |
| Works on prod, not on preview | Add preview origin to `CORS_ORIGINS` or use `*` |
| Stale API URL after change | Env is build-time → Redeploy frontend |
| Timeout on long demo | Backend/host limits (Hobby), not Vercel — Vercel only serves static SPA |

---

## Security checklist

- [ ] `GROQ_API_KEY` only on the **API** host  
- [ ] Prefer UI paste for `APP_API_KEY`, not `VITE_APP_API_KEY`  
- [ ] `CORS_ORIGINS` restricted to your Vercel domain(s) when possible  
- [ ] Repo has no committed `.env` with secrets  

---

## Quick copy-paste checklist

```text
1. Backend live:  https://YOUR_API.fastapicloud.dev/health  → ok
2. Vercel import repo → Root Directory = frontend
3. Env: VITE_API_BASE=https://YOUR_API.fastapicloud.dev
4. Deploy → copy https://YOUR_UI.vercel.app
5. API env: CORS_ORIGINS=https://YOUR_UI.vercel.app  (+ redeploy API)
6. Open UI → paste APP_API_KEY if required → Run demo
```

---

## Related docs

- [docs/FASTAPI_CLOUD.md](./FASTAPI_CLOUD.md) — API on FastAPI Cloud  
- [DEPLOY.md](../DEPLOY.md) — Railway / Render / overview  
