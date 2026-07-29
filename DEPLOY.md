# Deploy guide — Fairscape Agent Harness

This app is a **long-running Python service** (FastAPI + `fairscape-cli` + disk workspace), not a pure serverless SPA. That shapes where it can live.

## Platform fit

| Platform | Fit | How to deploy |
|----------|-----|----------------|
| **[Render](https://render.com)** | **Best** | Docker web service + disk (`render.yaml`) |
| **[Railway](https://railway.app)** | **Best** | Docker service (`railway.toml`) + optional volume |
| **[Fly.io](https://fly.io)** | Good | Same production `Dockerfile` |
| **[Vercel](https://vercel.com)** | **Frontend only** | Host SPA; API must live on Render/Railway |
| AWS / GCP / Azure | Good | Container service (ECS, Cloud Run, ACA) |

### Why not Vercel for the full stack?

- `fairscape-cli` builds take **tens of seconds** and need a real filesystem.
- Dependency image is **large** (scientific Python stack).
- Vercel serverless has **short timeouts**, **ephemeral FS**, and poor support for heavy native wheels.

**Recommended:** single Docker service on **Render** or **Railway** (UI + API together).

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

## 2. Deploy on Render (Blueprint)

1. [Render Dashboard](https://dashboard.render.com) → **New** → **Blueprint**.
2. Connect the GitHub repo; Render reads `render.yaml`.
3. Set secret env vars when prompted:
   - `GROQ_API_KEY` (required for agent)
   - `APP_API_KEY` (recommended)
4. Deploy. Open the service URL (e.g. `https://fairscape-agent-demo.onrender.com`).
5. Health: `GET /health` should return `{"status":"ok",...}`.

**Timeouts:** free/starter plans may kill very long requests. Prefer paid tier or keep goals that use `run_complete_demo_script` (~1 min). Raise request timeout in Render if available.

**Disk:** blueprint mounts 1 GB at `/app/workspace` so crates survive redeploys.

---

## 3. Deploy on Railway

1. [Railway](https://railway.app) → **New Project** → **Deploy from GitHub**.
2. Select this repo; Railway uses `Dockerfile` / `railway.toml`.
3. **Variables**:

   | Variable | Value |
   |----------|--------|
   | `GROQ_API_KEY` | your key |
   | `APP_ENV` | `production` |
   | `APP_API_KEY` | random secret |
   | `STATIC_DIR` | `/app/static` |
   | `FAIRSCAPE_WORKSPACE` | `/app/workspace` |
   | `DISABLE_DOCS` | `true` |

4. Optional: add a **Volume** mounted at `/app/workspace`.
5. Generate a public domain under **Settings → Networking**.

---

## 4. Vercel (frontend only) + Render/Railway (API)

Use this only if you want a separate frontend host.

### Backend (Render/Railway)

Deploy the production `Dockerfile` as above. Note the public API URL, e.g. `https://api-xxxx.onrender.com`.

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
   | `VITE_API_BASE` | `https://api-xxxx.onrender.com` |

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

1. Push to **GitHub** (private repo OK).  
2. Deploy **one Docker service** on **Render** (Blueprint) or **Railway**.  
3. Set `GROQ_API_KEY` + `APP_API_KEY`.  
4. Skip Vercel for the API; use Vercel only if you specifically want a split SPA host.
