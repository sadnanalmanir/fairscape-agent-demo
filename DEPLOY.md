# Deploy guide — Fairscape Agent Harness

This app is a **long-running Python service** (FastAPI + `fairscape-cli` + disk workspace), not a pure serverless SPA. That shapes where it can live.

## Platform fit

| Platform | Fit | Card? | How to deploy |
|----------|-----|-------|----------------|
| **[Railway](https://railway.app)** | **Best for this repo** | Trial often **no card**; Hobby later may need payment method | Docker (`Dockerfile` / `railway.toml`) + optional volume |
| **[FastAPI Cloud](https://fastapicloud.com)** | **API-first, free Hobby** | **No card** on Hobby | `fastapi deploy` from `backend/` — tight 512 MB limit |
| **[Render](https://render.com)** | Good | Blueprint / paid often **card required** | `render.yaml` (skip if you don’t want a card) |
| **[Fly.io](https://fly.io)** | Good | Usually card for free allowance | Same production `Dockerfile` |
| **[Vercel](https://vercel.com)** | **Frontend only** | Free tier OK | SPA only; API elsewhere |

### Why not Vercel for the full stack?

- `fairscape-cli` builds take **tens of seconds** and need a real filesystem.
- Dependency image is **large** (scientific Python stack).
- Vercel serverless has **short timeouts**, **ephemeral FS**, and poor support for heavy native wheels.

**Recommended if avoiding Render’s card:** **Railway** (full Docker image).  
**Recommended free no-card experiment:** **FastAPI Cloud Hobby** (backend-only; may struggle with fairscape memory/time).

---

## Production architecture (recommended)

```
Internet → HTTPS (platform TLS)
              │
              ▼
     One container (this repo Dockerfile)
     ├── FastAPI  /api/*   agent + fairscape-cli
     ├── Static   /*       React SPA
     └── Volume   /app/workspace
```

Secrets stay **server-side** (`GROQ_API_KEY`). Never commit `.env`.

---

## Prerequisites

1. GitHub repo with this project (private is fine).
2. [Groq API key](https://console.groq.com/keys).
3. Optional but recommended: a random `APP_API_KEY` for public demos:

   ```bash
   openssl rand -hex 24
   ```

---

## 1. Push to GitHub

From the project root (parent of this folder if needed):

```bash
cd fairscape-agent-demo
git init
git add .
git status   # ensure .env is NOT listed
git commit -m "Initial fairscape agent harness demo"
# Create empty repo on GitHub, then:
git branch -M main
git remote add origin https://github.com/<you>/fairscape-agent-demo.git
git push -u origin main
```

`.gitignore` already excludes `.env`, `workspace/*`, `node_modules`, `.venv`.

---

## 2. Deploy on Railway (recommended without Render card)

Railway fits this project because it runs **your production Dockerfile** (SPA + FastAPI + fairscape-cli).

### Pricing snapshot (check [railway.com/pricing](https://railway.com/pricing) for current rules)

- **Trial:** often **$5 credit / ~30 days**, commonly **no credit card** to start.
- After trial: free/hobby usage is limited; 24/7 heavy apps usually need a paid plan.
- Credits burn faster on large Docker builds and always-on RAM.

### Steps

1. Push this repo to **GitHub**.
2. [Railway](https://railway.app) → **New Project** → **Deploy from GitHub repo**.
3. Select the repo. Railway should detect root **`Dockerfile`** / **`railway.toml`**.
4. **Variables** (Project → Variables):

   | Variable | Value |
   |----------|--------|
   | `GROQ_API_KEY` | your Groq key |
   | `APP_ENV` | `production` |
   | `APP_API_KEY` | `openssl rand -hex 24` |
   | `STATIC_DIR` | `/app/static` |
   | `FAIRSCAPE_WORKSPACE` | `/app/workspace` |
   | `DISABLE_DOCS` | `true` |
   | `CORS_ORIGINS` | `*` (or your exact domain) |

5. **Settings → Networking → Generate domain**.
6. Optional but useful: **Volume** mounted at `/app/workspace` so crates survive redeploys.
7. Open `https://<your-app>.up.railway.app/health`.

**CLI alternative** (if you prefer not to use the UI):

```bash
# Install Railway CLI, login, then from repo root:
railway login
railway init
railway up
railway variables set GROQ_API_KEY=... APP_ENV=production STATIC_DIR=/app/static
railway domain
```

**Tips**

- First build is slow (fairscape + node frontend). Don’t cancel mid-build.
- Prefer the scripted demo / `run_complete_demo_script` on free tiers (shorter, more predictable).
- If OOM: raise memory in service settings (uses more credits).

---

## 3. Deploy on FastAPI Cloud (free Hobby, no card)

[FastAPI Cloud](https://fastapicloud.com) is from the FastAPI team. **Hobby is $0, no credit card.**

### Fit for *this* project

| Good | Risky |
|------|--------|
| Free, simple `fastapi deploy` | Hobby is **0.1 vCPU / 512 MB** (tight for fairscape-cli) |
| Great pure FastAPI DX | **Scale-to-zero** → cold starts; workspace may **not** persist |
| Secrets via platform | Heavy Docker multi-stage image may not match their default Python builder |
| | Long `/run` and `/run-demo` (~1 min) may time out or OOM |

**Honest expectation:** FastAPI Cloud is excellent for a normal FastAPI API. This demo’s **fairscape-cli** stack may fail or be flaky on Hobby RAM. Worth a try; fall back to Railway if builds OOM.

### Steps (backend-focused)

1. Sign up at [dashboard.fastapicloud.com](https://dashboard.fastapicloud.com/signup) (Hobby).
2. Install CLI per their docs (typically involves the `fastapi` CLI / cloud plugin).
3. Deploy from **`backend/`** (not repo root), because their flow is Python/`requirements.txt` oriented:

   ```bash
   cd backend
   # Ensure GROQ_API_KEY etc. are set as secrets in the FastAPI Cloud dashboard
   fastapi deploy   # exact command per current FastAPI Cloud docs
   ```

4. Set env secrets in the dashboard:

   - `GROQ_API_KEY`
   - `APP_ENV=production`
   - `APP_API_KEY` (recommended)
   - `FAIRSCAPE_WORKSPACE=/tmp/workspace` or path they allow
   - `CORS_ORIGINS=*` or your frontend origin

5. Frontend options:
   - **A)** API only on FastAPI Cloud; keep UI local or on Vercel with `VITE_API_BASE=https://your-api...`
   - **B)** If deploy allows a custom image / monorepo, use root `Dockerfile` — only if the platform supports it (confirm in their current docs).

If install of `fairscape-cli` fails or the dyno OOMs, **use Railway** instead—don’t fight Hobby limits.

---

## 4. Deploy on Render (Blueprint) — often needs a card

Render Blueprints / paid services commonly require a **credit card**, even when a free tier exists. Skip this section if that’s a blocker.

1. [Render Dashboard](https://dashboard.render.com) → **New** → **Blueprint**.
2. Connect the GitHub repo; Render reads `render.yaml`.
3. Set `GROQ_API_KEY` and `APP_API_KEY`.
4. Health: `GET /health`.

**Disk:** blueprint mounts 1 GB at `/app/workspace`.

---

## 5. Vercel (frontend only) + Railway / FastAPI Cloud (API)

Use this only if you want a separate frontend host.

### Backend (Railway or FastAPI Cloud)

Deploy API (Railway full `Dockerfile`, or FastAPI Cloud `backend/`). Note the public API URL, e.g. `https://….up.railway.app`.

Set:

```text
CORS_ORIGINS=https://your-app.vercel.app
APP_API_KEY=<secret>
```

### Frontend (Vercel)

1. Import the GitHub repo in Vercel.
2. **Root Directory:** `frontend`
3. Env:

   | Name | Value |
   |------|--------|
   | `VITE_API_BASE` | `https://your-api.up.railway.app` (no trailing slash) |

4. Deploy. The SPA will call `${VITE_API_BASE}/api/...`.

Do **not** put `GROQ_API_KEY` in Vercel. Prefer users enter `APP_API_KEY` in the UI (sessionStorage) when the API requires it—the status card shows an API key field when `auth_required` is true.

---

## 5. Environment reference

| Variable | Required | Notes |
|----------|----------|--------|
| `GROQ_API_KEY` | For agent | Server only |
| `APP_ENV` | No | `production` enables hardening |
| `APP_API_KEY` | Strongly yes on public net | Protects `/api/run`, `/run-demo`, workspace |
| `CORS_ORIGINS` | Split deploy | Exact frontend origin(s) |
| `STATIC_DIR` | Single image | `/app/static` |
| `FAIRSCAPE_WORKSPACE` | Yes | Persistent disk path |
| `DISABLE_DOCS` | Prod | Hides `/docs` |
| `AGENT_MAX_STEPS` | No | Default 40 |
| `FAIRSCAPE_CMD_TIMEOUT` | No | Seconds, default 180 |
| `PORT` | Platform | Injected by Render/Railway |

---

## 6. Security checklist (public demo)

- [ ] Never commit `.env` or real keys  
- [ ] Set `APP_API_KEY` on the server  
- [ ] Set `APP_ENV=production`  
- [ ] Restrict `CORS_ORIGINS` if the SPA is on another domain  
- [ ] Keep `DISABLE_DOCS=true` in production  
- [ ] Treat this as a **demo**: it runs shell/CLI tools inside a workspace jail—not multi-tenant isolation  
- [ ] Rate-limit at the platform edge if you get abuse (Render/Cloudflare)  
- [ ] Rotate `GROQ_API_KEY` if it was ever exposed  

This is **not** hard multi-user isolation. One shared workspace; concurrent users will collide. For real multi-tenant, add per-user workspaces + auth (Auth0/Clerk/OIDC) and a job queue.

---

## 7. Local production image test

```bash
docker build -t fairscape-agent-demo .
docker run --rm -p 8000:8000 \
  -e GROQ_API_KEY="$GROQ_API_KEY" \
  -e APP_ENV=production \
  -e APP_API_KEY=dev-secret \
  fairscape-agent-demo
```

Open http://localhost:8000 — SPA + API on one port.

---

## 8. CI

GitHub Actions (`.github/workflows/ci.yml`) builds the frontend, imports the backend, and builds the Docker image on push/PR to `main`.

---

## 9. Cost / resource notes

| Resource | Why |
|----------|-----|
| **RAM** | Prefer ≥512 MB–1 GB; fairscape + Python imports are heavy |
| **Disk** | Workspace + crates (preview HTML can be hundreds of KB–MB) |
| **CPU** | Schema/subcrate builds are CPU-bound for ~30–60 s |
| **Timeouts** | Agent multi-step runs may need 2–5 minutes |

Free tiers (Render spin-down, Railway trial limits) work for demos; cold starts + long builds may feel slow.

---

## 10. Troubleshooting

| Symptom | Fix |
|---------|-----|
| `GROQ_API_KEY` missing | Set secret in platform dashboard |
| 401 on Run Agent | Enter `APP_API_KEY` in UI status card, or unset server `APP_API_KEY` for open demo |
| CORS errors (Vercel + API) | Set `CORS_ORIGINS` to exact Vercel URL |
| Healthcheck fail | Ensure container listens on `$PORT`; probe `/health` |
| Workspace empty after deploy | Attach persistent disk/volume at `/app/workspace` |
| Request timeout | Use scripted demo tool; increase platform timeout; upgrade plan |

---

## Summary recommendation

| Constraint | Do this |
|------------|---------|
| No credit card, want full demo | **Railway** trial + root `Dockerfile` |
| No credit card, free forever Hobby | Try **FastAPI Cloud**; expect RAM limits with fairscape |
| Card OK, want disk + Blueprint | **Render** |
| Separate pretty frontend | **Vercel** SPA + Railway API |

1. Push to **GitHub** (private OK).  
2. Prefer **Railway** for this repo’s Docker image.  
3. Set `GROQ_API_KEY` + `APP_API_KEY`.  
4. Use **FastAPI Cloud** only if a lightweight API deploy is enough or as an experiment.
