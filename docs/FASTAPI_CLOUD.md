# Deploy to FastAPI Cloud — detailed steps

This guide deploys the **backend** of `fairscape-agent-demo` to
[FastAPI Cloud](https://fastapicloud.com) (Hobby plan is free, **no credit card**).

Official docs: [fastapicloud.com/docs](https://fastapicloud.com/docs/getting-started/) ·
[FastAPI Cloud overview](https://fastapi.tiangolo.com/deployment/fastapicloud/)

---

## What you get

| Item | Detail |
|------|--------|
| **URL** | Something like `https://<app-name>.fastapicloud.dev` |
| **HTTPS** | Included |
| **Plan** | Hobby: free, 3 apps, **0.1 vCPU / 512 MB** (bursts higher), scale-to-zero |
| **What deploys** | The FastAPI API under `backend/` (agent + fairscape-cli tools) |
| **What does *not* auto-deploy** | The React UI (unless you add a full-stack build later) |

### Honest limits for *this* project

Hobby is small. `fairscape-cli` + pandas + agent runs are heavy.

- **Health / `/api/provider` / `/api/tools`** — should work if the build succeeds.  
- **`POST /api/run-demo`** (~45–60 s CLI work) — may work or **OOM / timeout**.  
- **`POST /api/run`** (multi-step Groq agent) — more likely to hit limits.  
- **Workspace** may **reset** when the app scales to zero (no persistent disk like Railway).

If the build OOMs or demos fail, use **Railway** with the root `Dockerfile` instead.

---

## Prerequisites

1. **FastAPI Cloud account**  
   Sign up: [https://dashboard.fastapicloud.com/signup](https://dashboard.fastapicloud.com/signup)  
   Choose **Hobby** (no card).

2. **Python 3.11+** on your machine (3.12 recommended).

3. **Project on disk** (this repo), with `backend/main.py` exposing `app`.

4. **Groq API key** (for the agent path only): [console.groq.com/keys](https://console.groq.com/keys)

5. Optional but useful:
   - [uv](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
   - GitHub account (for later Git-based deploys / CI)

---

## Architecture of *this* deploy

```
Your laptop
  fastapi login
  fastapi deploy   ──upload──►  FastAPI Cloud
                                   │
                                   ├─ pip/uv install requirements.txt
                                   ├─ run ASGI app: main:app
                                   └─ https://….fastapicloud.dev
                                          │
                     Browser / curl ──────┘
                     (API only; SPA is separate)
```

FastAPI Cloud packages and **uploads source** (respecting `.gitignore` / `.fastapicloudignore`).  
It does **not** need Docker for the default path. Build happens **in the cloud**.

---

## Step 1 — Open a terminal in `backend/`

FastAPI Cloud expects a Python app with `requirements.txt` or `pyproject.toml`.  
For this monorepo, deploy from the **backend directory** (simplest).

```bash
cd /path/to/fairscape-agent-demo/backend
```

You should see at least:

```text
main.py
agent.py
tools.py
requirements.txt
pyproject.toml          # entrypoint = main:app
.python-version         # 3.12
.fastapicloudignore
workspace/
```

---

## Step 2 — Create a virtualenv and install deps (local)

### Option A — pip

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -U pip
pip install -r requirements.txt
```

`fastapi[standard]` pulls in the **FastAPI Cloud CLI** (`fastapi` command).

### Option B — uv (recommended by FastAPI Cloud docs)

```bash
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt
# or: uv run … later without activating
```

### Verify the app imports

```bash
export FAIRSCAPE_WORKSPACE="$(pwd)/workspace"
export APP_ENV=development
python -c "from main import app; print(app.title)"
fairscape-cli --help | head -5
```

### Smoke-test locally (optional)

```bash
export GROQ_API_KEY=gsk_...   # if testing agent
export FAIRSCAPE_WORKSPACE="$(pwd)/workspace"
fastapi dev main.py
# or: uvicorn main:app --reload --port 8000
```

Open:

- http://127.0.0.1:8000/health  
- http://127.0.0.1:8000/api/provider  
- http://127.0.0.1:8000/docs (if docs enabled)

---

## Step 3 — Log in to FastAPI Cloud

```bash
# With venv active:
fastapi login

# Or with uv:
uv run fastapi login
```

- Your browser should open for authentication.  
- Complete signup/login (Hobby is fine).  
- Return to the terminal when it says you are logged in.

Check:

```bash
fastapi whoami
```

---

## Step 4 — First deploy

Still inside `backend/`:

```bash
fastapi deploy
```

What happens (per FastAPI Cloud docs):

1. **Package & upload** — project files (not your local `.venv`)  
2. **Install & build** — cloud installs from `requirements.txt` / `pyproject.toml`  
3. **Deploy** — app is started  
4. **Verify** — platform checks the deployment  

On success you should see something like:

```text
✅ Deployment successful!
🐔 Ready the chicken! Your app is ready at https://something.fastapicloud.dev
```

**Copy that URL.** Call it `https://YOUR_APP.fastapicloud.dev` below.

First build can take **several minutes** because of `fairscape-cli` and its dependency tree.  
If the install fails, open the deployment **logs** in the [dashboard](https://dashboard.fastapicloud.com).

---

## Step 5 — Set environment variables (required)

Secrets must **not** be committed. Set them in the cloud.

### Via dashboard (clearest)

1. Open [https://dashboard.fastapicloud.com](https://dashboard.fastapicloud.com)  
2. Select your **App**  
3. Sidebar → **Environment Variables**  
4. **Add Environment Variable** for each row below  
5. Toggle **Secret** for sensitive values  
6. Prefer **Save and Redeploy** so they apply immediately  

### Variables to set

| Name | Secret? | Example / value | Notes |
|------|---------|-----------------|--------|
| `GROQ_API_KEY` | Yes | `gsk_…` | Required for agent `/api/run` |
| `APP_ENV` | No | `production` | Enables prod hardening |
| `APP_API_KEY` | Yes | `openssl rand -hex 24` | **Recommended** on a public URL |
| `DISABLE_DOCS` | No | `true` | Hides `/docs` in prod |
| `FAIRSCAPE_WORKSPACE` | No | `/tmp/fairscape-workspace` | Writable path on the instance |
| `CORS_ORIGINS` | No | `*` or your frontend origin | Needed if UI is on another host |
| `GROQ_MODEL` | No | `llama-3.3-70b-versatile` | Optional |
| `GROQ_BASE_URL` | No | `https://api.groq.com/openai/v1` | Optional |
| `AGENT_MAX_STEPS` | No | `20` | Lower on Hobby to save time |
| `FAIRSCAPE_CMD_TIMEOUT` | No | `120` | Seconds per CLI call |

Generate an API key:

```bash
openssl rand -hex 24
```

### Via CLI (if available in your CLI version)

```bash
fastapi env --help
# Typical pattern (check current docs): set vars then redeploy
fastapi deploy
```

Docs: [Environment variables](https://fastapicloud.com/docs/builds-and-deployments/environment-variables/)

---

## Step 6 — Verify the live API

Replace the host with yours:

```bash
export BASE=https://YOUR_APP.fastapicloud.dev

# Liveness (no auth)
curl -sS "$BASE/health" | python3 -m json.tool
curl -sS "$BASE/api/provider" | python3 -m json.tool

# If you set APP_API_KEY:
export KEY='your-app-api-key'

# Scripted fairscape demo (can take ~1 minute; may fail on Hobby RAM)
curl -sS -X POST "$BASE/api/run-demo?reset=true" \
  -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" | python3 -m json.tool | head -80

# Agent goal (needs GROQ_API_KEY + may be slow)
curl -sS -X POST "$BASE/api/run" \
  -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{"goal":"List workspace and summarize what tools you have."}'
```

Expected:

| Check | Good result |
|-------|-------------|
| `/health` | `"status": "ok"` |
| `/api/provider` | `"api_key_set": true` if Groq secret set; `"auth_required": true` if `APP_API_KEY` set |
| `/api/run-demo` without key | `401` when `APP_API_KEY` is set |
| `/api/run-demo` with key | `200` + `"success": true` **if** RAM/time allow |

---

## Step 7 — Use the React UI against FastAPI Cloud (optional)

The SPA is **not** inside the default cloud deploy. Run UI locally or on Vercel.

### Local UI → cloud API

```bash
cd ../frontend
npm install

# Point Vite-built or dev app at cloud API
export VITE_API_BASE=https://YOUR_APP.fastapicloud.dev
npm run dev
```

Open http://localhost:3000.

If `auth_required` is true, paste `APP_API_KEY` into the **Deploy API key** box in the status card and **Save**.

Also set on the **API** side:

```text
CORS_ORIGINS=http://localhost:3000
```

(or `*` for a quick demo).

### Vercel UI → cloud API

1. Import the GitHub repo in Vercel.  
2. **Root Directory:** `frontend`  
3. Env: `VITE_API_BASE=https://YOUR_APP.fastapicloud.dev`  
4. On FastAPI Cloud: `CORS_ORIGINS=https://your-app.vercel.app`  
5. Never put `GROQ_API_KEY` in Vercel.

---

## Step 8 — Redeploy after code changes

```bash
cd backend
source .venv/bin/activate   # if needed
fastapi deploy
```

Only **Save and Redeploy** (or a new deploy) picks up env changes, depending on how you saved them.

---

## Monorepo alternative: deploy from repo root

If you prefer linking the whole GitHub repo:

1. Deploy / link from the **repository root**.  
2. In FastAPI Cloud dashboard → **App → Settings → Application Directory**  
3. Set application directory to: **`backend`**  
4. Update and redeploy.

Rules (from docs): relative path only, e.g. `backend` — not `/app/backend`.

See: [Application directory](https://fastapicloud.com/docs/builds-and-deployments/application-directory/)

---

## How builds resolve dependencies

From FastAPI Cloud docs:

| File present | Behavior |
|--------------|----------|
| `uv.lock` / `pyproject.toml` | Preferred with **uv** |
| `requirements.txt` | Used if no / alongside pyproject |
| Nothing | Installs default `fastapi[standard]` only |

This project uses:

- `backend/requirements.txt` — real deps (`fairscape-cli`, etc.)  
- `backend/pyproject.toml` — `requires-python` + `[tool.fastapi] entrypoint = "main:app"`  
- `backend/.python-version` — **3.12**

If fairscape fails on latest Python, pin 3.12 (already set).

---

## What to exclude from uploads

Already covered by `.gitignore` and `backend/.fastapicloudignore`:

- `.venv/`, `__pycache__/`  
- `.env` (secrets)  
- `workspace/*` demo artifacts (recreated at runtime)

You can add more patterns in `.fastapicloudignore` if uploads get huge.

---

## Useful CLI commands

```bash
fastapi login          # authenticate
fastapi whoami         # current user
fastapi deploy         # package, build, deploy
fastapi logs           # stream/app logs (if available in your CLI version)
fastapi env --help     # manage env vars
fastapi logout
```

Dashboard: metrics, logs, env vars, domains — [dashboard.fastapicloud.com](https://dashboard.fastapicloud.com)

---

## Troubleshooting

### `sh: 1: exec: fastapi: not found` (runtime / start log)

**Cause:** FastAPI Cloud starts the app with the **`fastapi` CLI** (`fastapi run`).  
If install used an empty `pyproject.toml` `[project] dependencies = []`, **no packages are installed**, so `fastapi` is missing even if `requirements.txt` lists them.

Cloud prefers **`pyproject.toml` dependencies** when that file exists.

**Fix (already applied in this repo):**

1. Put real deps in `backend/pyproject.toml` → `[project] dependencies = [...]`
2. Include explicitly:
   - `fastapi[standard]>=…`
   - `fastapi-cli>=0.0.16`
3. Keep `[tool.fastapi] entrypoint = "main:app"`
4. Redeploy from `backend/`:

```bash
cd backend
source .venv/bin/activate
fastapi deploy
```

Confirm the **build** log shows installing `fastapi` / `fastapi-cli`, not only packaging.

If it still fails, open deploy logs and search for install errors on `fairscape-cli` (a failed install can leave a half-empty environment).

| Symptom | What to try |
|---------|-------------|
| `fastapi: command not found` **locally** | `pip install "fastapi[standard]"` or activate `.venv` |
| `exec: fastapi: not found` **on Cloud** | Fix `pyproject.toml` dependencies (above); redeploy |
| Not logged in | `fastapi login` |
| Build fails installing fairscape | Check deploy logs; Python 3.12; heavy deps may need Railway |
| App starts but `/api/run-demo` 500 / killed | Hobby **512 MB** — OOM likely; use Railway or skip heavy CLI |
| Agent returns 500 “Missing GROQ_API_KEY” | Set secret + **Save and Redeploy** |
| Browser CORS errors | Set `CORS_ORIGINS` to exact UI origin |
| 401 on run | Pass `X-API-Key: <APP_API_KEY>` or enter key in UI |
| Empty workspace after idle | Scale-to-zero wiped ephemeral disk — expected on Hobby |
| Deploy uploads forever | Shrink tree; ensure `.venv` and large workspace files are ignored |
| Docs missing in prod | `DISABLE_DOCS=true` is intentional; set `false` or `APP_ENV=development` only for debugging |

---

## Security checklist (public Hobby URL)

- [ ] `APP_API_KEY` set and treated as a shared password  
- [ ] `GROQ_API_KEY` marked **Secret**  
- [ ] `APP_ENV=production`  
- [ ] `DISABLE_DOCS=true`  
- [ ] No `.env` committed to GitHub  
- [ ] Remember: **one shared workspace**, not multi-tenant isolation  

---

## After FastAPI Cloud works (or doesn’t)

| Goal | Next step |
|------|-----------|
| Full SPA + API + fairscape in one place | **Railway** + root `Dockerfile` ([DEPLOY.md](../DEPLOY.md)) |
| Pretty free frontend | **Vercel** + `VITE_API_BASE` → FastAPI Cloud |
| Source on GitHub | Push repo; optional GitHub integration in FastAPI Cloud dashboard |

---

## Quick copy-paste (happy path)

```bash
# 1. Account: https://dashboard.fastapicloud.com/signup

cd fairscape-agent-demo/backend
python3 -m venv .venv && source .venv/bin/activate
pip install -U pip && pip install -r requirements.txt

# 2. Login + deploy
fastapi login
fastapi deploy
# → copy https://YOUR_APP.fastapicloud.dev

# 3. In dashboard: set GROQ_API_KEY, APP_ENV=production,
#    APP_API_KEY, FAIRSCAPE_WORKSPACE=/tmp/fairscape-workspace
#    → Save and Redeploy

# 4. Test
curl -sS https://YOUR_APP.fastapicloud.dev/health
```

That’s the full FastAPI Cloud path for this project.
