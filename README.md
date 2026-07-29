# Fairscape Agent Harness Demo

Full-stack demo of a **Groq agent harness** that drives real **[fairscape-cli](https://github.com/fairscape/fairscape-cli)** commands to reproduce the [complete workflow demo](https://fairscape.github.io/fairscape-cli/workflows/complete-demo/).

The UI shows every **observe → reason → act** step: the model requests tools, the harness runs `fairscape-cli`, and results feed back into the next turn.

## What you get

| Layer | Role |
|-------|------|
| **Frontend** (React + Vite) | Goals, example prompts, tool catalog, harness transcript, workspace browser |
| **Backend** (FastAPI) | `AgentHarness` loop + tool dispatch |
| **LLM** (Groq OpenAI-compatible API) | Plans which fairscape-cli steps to run |
| **Tools** | Typed wrappers around `fairscape-cli` + helpers (workspace jail) |
| **fairscape-cli** | RO-Crate create/register, schema validate/infer, build subcrate/release |

### Harness features demonstrated

1. **Tool schemas** — OpenAI-compatible function definitions for 20+ Fairscape tools  
2. **Observe–reason–act loop** — multi-step tool calling until a final answer  
3. **Transcript** — every reasoning step and CLI stdout/stderr surfaced in the UI  
4. **Path jail** — all file ops confined to `backend/workspace`  
5. **Deterministic demo path** — `POST /run-demo` runs the full simple-computation workflow without an LLM  
6. **GUID plumbing** — register tools return ARKs; later steps reuse them for provenance  

### Workflow covered (official demo Step 1)

1. Create local `input.csv` + `software.py`  
2. `fairscape-cli rocrate create`  
3. Register dataset + software  
4. Tabular schema create / add-property / validate  
5. Run computation → `output.csv`  
6. Register computation + output dataset  
7. Schema infer + validate  
8. `fairscape-cli build subcrate` (preview, Croissant, evidence graph, Merkle tree)  

Optional tools also cover BioProject import, evidence graphs, release crates, and datasheets (Steps 2–3 of the docs).

## Prerequisites

- Docker + Docker Compose **or** Python 3.11+ and Node 20+  
- A free [Groq API key](https://console.groq.com/keys) (only required for the agent path)

## Quick start (Docker)

```bash
cd fairscape-agent-demo
cp .env.example .env
# Edit .env — set GROQ_API_KEY

docker compose up --build
```

Open **http://localhost:3000**

- **Run Agent** — Groq plans and calls tools  
- **Run scripted demo** — full CLI workflow, no LLM (works even without a key for `/run-demo`)

API docs: **http://localhost:8000/docs**

## Local development

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export GROQ_API_KEY=gsk_...
export FAIRSCAPE_WORKSPACE="$(pwd)/workspace"
uvicorn main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
# Vite proxies /api → http://localhost:8000
```

### Shell-only CLI demo

```bash
# fairscape-cli + pandas on PATH
chmod +x scripts/run-complete-demo.sh
./scripts/run-complete-demo.sh
```

## Deploy (Railway / FastAPI Cloud / Render / Vercel)

| Platform | Full stack? | Card? | Notes |
|----------|-------------|-------|--------|
| **Railway** | **Yes (best fit)** | Trial often **no card** | Root `Dockerfile` + `railway.toml` |
| **FastAPI Cloud** | API-focused | **Hobby free, no card** | Easy DX; **512 MB** may OOM fairscape-cli |
| Render | Yes | Blueprint often **needs card** | `render.yaml` |
| Vercel | Frontend only | Free tier OK | Point `VITE_API_BASE` at Railway/FastAPI Cloud |

Production image is a **single container** (`Dockerfile` at repo root): SPA + FastAPI + fairscape-cli.

```bash
# Push to GitHub, then Deploy from GitHub on Railway
git init && git add . && git commit -m "Deploy fairscape agent demo"
git remote add origin https://github.com/<you>/fairscape-agent-demo.git
git push -u origin main
```

Set secrets: `GROQ_API_KEY`, optional `APP_API_KEY`.

Full guide (Railway vs FastAPI Cloud vs Render): **[DEPLOY.md](./DEPLOY.md)**.  
**FastAPI Cloud (API):** **[docs/FASTAPI_CLOUD.md](./docs/FASTAPI_CLOUD.md)**.  
**Vercel (frontend):** **[docs/VERCEL.md](./docs/VERCEL.md)**.

## Configuration

| Variable | Description | Default |
|----------|-------------|---------|
| `GROQ_API_KEY` | Groq Console API key | — |
| `GROQ_BASE_URL` | OpenAI-compatible endpoint | `https://api.groq.com/openai/v1` |
| `GROQ_MODEL` | Model id | `llama-3.3-70b-versatile` |
| `APP_ENV` | `development` or `production` | `development` |
| `APP_API_KEY` | Optional gate for mutating API routes | — |
| `CORS_ORIGINS` | Comma-separated origins or `*` | `*` |
| `FAIRSCAPE_WORKSPACE` | Agent file jail | `backend/workspace` |
| `STATIC_DIR` | Built SPA directory (prod image) | — |
| `AGENT_MAX_STEPS` | Max LLM turns | `40` |
| `FAIRSCAPE_CMD_TIMEOUT` | CLI timeout (seconds) | `180` |

## API

Routes are available under **`/api/*`** (and also without the prefix for the Docker nginx proxy).

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` or `/api/health` | Liveness |
| `GET` | `/api/provider` | Groq settings + tool count (key presence only) |
| `GET` | `/api/tools` | Tool catalog with JSON schemas |
| `POST` | `/api/run` | `{ "goal": "..." }` → harness transcript + final answer |
| `POST` | `/api/run-demo?reset=true` | Deterministic complete simple-computation demo |
| `POST` | `/api/tools/invoke` | `{ "name", "arguments" }` direct tool call |
| `GET` | `/api/workspace` | List workspace files |
| `GET` | `/api/workspace/file?path=` | Read a workspace file |
| `GET` | `/api/workspace/download?path=` | Download a file |

## Architecture

```
Browser (React)
      │  POST /api/run  { goal }
      ▼
Frontend (nginx / Vite)  ──proxy──►  Backend (FastAPI)
                                          │
                                          ▼
                                   AgentHarness (Groq)
                                          │
                     ┌────────────────────┼────────────────────┐
                     │                    │                    │
                  Memory              LLM Client            Tools
               (messages)               (Groq)     (fairscape-cli wrappers)
                                          │
                                          ▼
                                   workspace/ simple-computation/
                                   ro-crate-metadata.json, preview, …
```

## Project layout

```
fairscape-agent-demo/
├── Dockerfile                   # Production single-service image
├── render.yaml                  # Render Blueprint
├── railway.toml                 # Railway config
├── DEPLOY.md                    # Production deploy guide
├── .github/workflows/ci.yml
├── .env.example
├── docker-compose.yml           # Local multi-service (backend + nginx SPA)
├── scripts/run-complete-demo.sh
├── backend/
│   ├── Dockerfile               # API-only image
│   ├── main.py
│   ├── agent.py
│   ├── tools.py
│   └── workspace/
└── frontend/
    ├── vercel.json              # SPA-only Vercel deploy
    ├── Dockerfile
    └── src/
```

## Example goals

- `Run the complete fairscape-cli simple computation demo and summarize what was created.`
- `Step through the simple-computation RO-Crate workflow: create files, register dataset/software/computation, validate schemas, and build the subcrate.`
- `List the workspace and extract GUIDs from simple-computation if it exists.`
- `Reset the workspace, then run the full demo script and list generated artifacts.`

## References

- [fairscape-cli GitHub](https://github.com/fairscape/fairscape-cli)  
- [Complete workflow demo](https://fairscape.github.io/fairscape-cli/workflows/complete-demo/)  
- [FAIRSCAPE docs home](https://fairscape.github.io/fairscape-cli/)  
- [Groq Console](https://console.groq.com/)  

## License / intent

Educational full-stack demo of agent harness patterns + FAIR research packaging with fairscape-cli.
