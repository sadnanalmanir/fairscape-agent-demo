"""
FastAPI backend: Groq agent harness + Fairscape-CLI tools.

Production-ready:
- CORS from env
- Optional shared API key (APP_API_KEY)
- Serves built SPA when STATIC_DIR is set (single-service deploy)
- /health at root for platform probes; /api/* for the app
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware

from agent import AgentHarness, resolve_config
from tools import (
    TOOLS,
    WORKSPACE_ROOT,
    ensure_workspace,
    execute_tool,
    resolve_path,
    tool_list_workspace,
    tool_run_complete_demo_script,
)

load_dotenv()
ensure_workspace()

APP_ENV = os.getenv("APP_ENV", "development").lower()
IS_PROD = APP_ENV in {"production", "prod"}
# Strip whitespace/quotes — common when pasting secrets into dashboards
APP_API_KEY = (
    os.getenv("APP_API_KEY", "").strip().strip('"').strip("'").strip()
)
STATIC_DIR = Path(os.getenv("STATIC_DIR", "")).resolve() if os.getenv("STATIC_DIR") else None


def _parse_cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "*").strip()
    if not raw or raw == "*":
        # In production, prefer explicit origins; * still allowed for open demos.
        return ["*"]
    return [o.strip() for o in raw.split(",") if o.strip()]


app = FastAPI(
    title="Fairscape Agent Harness Demo",
    description=(
        "Groq agent harness that drives fairscape-cli to demonstrate the "
        "complete RO-Crate workflow demo."
    ),
    version="1.0.0",
    docs_url=None if (IS_PROD and os.getenv("DISABLE_DOCS", "true").lower() == "true") else "/docs",
    redoc_url=None if (IS_PROD and os.getenv("DISABLE_DOCS", "true").lower() == "true") else "/redoc",
)

_cors_origins = _parse_cors_origins()
# Browsers disallow credentials + Access-Control-Allow-Origin: *
# We don't send cookies, so credentials can stay false when origins is *.
_cors_credentials = _cors_origins != ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_credentials,
    allow_methods=["GET", "POST", "OPTIONS"],
    # Explicit headers so preflight allows the deploy API key
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-API-Key",
        "X-Requested-With",
        "Accept",
    ],
    expose_headers=["*"],
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )
        if IS_PROD:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response


app.add_middleware(SecurityHeadersMiddleware)


# ---------------------------------------------------------------------------
# Auth (optional shared secret for public deploys)
# ---------------------------------------------------------------------------

def _api_keys_match(provided: str, expected: str) -> bool:
    """Constant-time compare; unequal lengths are simply a mismatch."""
    a = (provided or "").strip().strip('"').strip("'").encode("utf-8")
    b = (expected or "").encode("utf-8")
    if not a or not b or len(a) != len(b):
        return False
    return secrets.compare_digest(a, b)


def require_api_key(request: Request) -> None:
    """If APP_API_KEY is set, require X-API-Key or Authorization: Bearer."""
    if not APP_API_KEY:
        return
    header_key = (request.headers.get("x-api-key") or "").strip()
    auth = request.headers.get("authorization") or ""
    bearer = ""
    if auth.lower().startswith("bearer "):
        bearer = auth[7:].strip()
    provided = header_key or bearer
    if not _api_keys_match(provided, APP_API_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "Missing or invalid API key. "
                "Send header X-API-Key with the same value as server APP_API_KEY "
                "(Dashboard secret). In the UI: paste key → Save, then retry."
            ),
        )


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class RunRequest(BaseModel):
    goal: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        examples=[
            "Run the complete fairscape-cli simple computation demo and summarize the results."
        ],
    )


class RunResponse(BaseModel):
    success: bool
    final_answer: str
    steps_taken: int
    model: str
    provider: str
    workspace: str
    transcript: list[dict[str, Any]]


class ProviderInfo(BaseModel):
    provider: str
    model: str
    base_url: str
    api_key_set: bool
    workspace: str
    tool_count: int
    tools: list[str]
    app_env: str
    auth_required: bool


class DemoResponse(BaseModel):
    success: bool
    output: str
    workspace: str
    listing: str


class ToolInvokeRequest(BaseModel):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# API routes (mounted at /api and also root for nginx strip-proxy)
# ---------------------------------------------------------------------------

api = APIRouter()


@api.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "workspace": str(WORKSPACE_ROOT),
        "app_env": APP_ENV,
    }


@api.get("/provider", response_model=ProviderInfo)
def provider_info() -> ProviderInfo:
    tool_names = [t["function"]["name"] for t in TOOLS]
    try:
        config = resolve_config()
        provider = config.name
        model = config.model
        base_url = config.base_url
        api_key_set = bool(config.api_key)
    except KeyError:
        provider = "groq"
        model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        base_url = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
        api_key_set = False

    # Never expose absolute host paths in production responses if desired
    workspace_display = str(WORKSPACE_ROOT)
    if IS_PROD:
        workspace_display = "/workspace"

    return ProviderInfo(
        provider=provider,
        model=model,
        base_url=base_url,
        api_key_set=api_key_set,
        workspace=workspace_display,
        tool_count=len(tool_names),
        tools=tool_names,
        app_env=APP_ENV,
        auth_required=bool(APP_API_KEY),
    )


@api.post("/run", response_model=RunResponse, dependencies=[Depends(require_api_key)])
def run_agent(request: RunRequest) -> RunResponse:
    try:
        config = resolve_config()
    except KeyError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Missing environment variable: {exc}",
        ) from exc

    harness = AgentHarness(
        api_key=config.api_key,
        model=config.model,
        base_url=config.base_url,
    )

    try:
        result = harness.run(request.goal)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Groq request failed: {exc}",
        ) from exc

    if IS_PROD:
        result = {**result, "workspace": "/workspace"}
    return RunResponse(**result)


@api.post("/run-demo", response_model=DemoResponse, dependencies=[Depends(require_api_key)])
def run_scripted_demo(reset: bool = True) -> DemoResponse:
    """
    Run the deterministic complete simple-computation demo without the LLM.
    Useful for CI / verifying fairscape-cli is wired correctly.
    """
    if reset:
        execute_tool("reset_workspace", {"confirm": "yes"})
    output = tool_run_complete_demo_script()
    listing = tool_list_workspace("simple-computation")
    error_lines = [
        line
        for line in output.splitlines()
        if line.startswith("ERROR:") or line.startswith("ERROR ")
    ]
    success = (
        "===== DONE =====" in output
        and "ro-crate-metadata.json" in listing
        and len(error_lines) == 0
    )
    return DemoResponse(
        success=success,
        output=output,
        workspace="/workspace" if IS_PROD else str(WORKSPACE_ROOT),
        listing=listing,
    )


@api.post("/tools/invoke", dependencies=[Depends(require_api_key)])
def invoke_tool(request: ToolInvokeRequest) -> dict[str, Any]:
    """Directly invoke a single harness tool (for debugging / UI panels)."""
    # Block the most destructive tool when no API key is configured in prod
    if IS_PROD and not APP_API_KEY and request.name == "reset_workspace":
        raise HTTPException(
            status_code=403,
            detail="reset_workspace is disabled in production without APP_API_KEY",
        )
    names = {t["function"]["name"] for t in TOOLS}
    if request.name not in names:
        raise HTTPException(status_code=404, detail=f"Unknown tool: {request.name}")
    result = execute_tool(request.name, request.arguments or {})
    return {"name": request.name, "arguments": request.arguments, "result": result}


@api.get("/workspace", dependencies=[Depends(require_api_key)])
def workspace_listing(path: str = ".") -> dict[str, str]:
    return {"path": path, "listing": tool_list_workspace(path)}


@api.get("/workspace/file", dependencies=[Depends(require_api_key)])
def workspace_file(path: str, max_chars: int = 8000) -> dict[str, str]:
    try:
        resolve_path(path, must_exist=True)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    result = execute_tool(
        "read_workspace_file", {"path": path, "max_chars": max_chars}
    )
    return {"path": path, "content": result}


@api.get("/workspace/download", dependencies=[Depends(require_api_key)])
def workspace_download(path: str) -> FileResponse:
    try:
        file_path = resolve_path(path, must_exist=True)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not file_path.is_file():
        raise HTTPException(status_code=400, detail="Not a file")
    return FileResponse(
        path=str(file_path),
        filename=file_path.name,
        media_type="application/octet-stream",
    )


@api.get("/tools")
def list_tools() -> dict[str, Any]:
    return {
        "count": len(TOOLS),
        "tools": [
            {
                "name": t["function"]["name"],
                "description": t["function"]["description"],
                "parameters": t["function"]["parameters"],
            }
            for t in TOOLS
        ],
    }


# Primary app paths (used by SPA when same-origin)
app.include_router(api, prefix="/api")
# Also mount without prefix so docker-compose nginx (which strips /api) still works
app.include_router(api)


@app.get("/health")
def health_root() -> dict[str, Any]:
    """Platform healthcheck (Render/Railway probe root /health)."""
    return health()


# ---------------------------------------------------------------------------
# SPA static hosting (single-service production image)
# ---------------------------------------------------------------------------

def _mount_spa() -> None:
    if not STATIC_DIR or not STATIC_DIR.is_dir():
        return
    assets = STATIC_DIR / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

    @app.get("/")
    def spa_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str) -> FileResponse:
        # Do not shadow API routes (already registered first)
        candidate = STATIC_DIR / full_path
        if candidate.is_file() and STATIC_DIR in candidate.resolve().parents:
            return FileResponse(candidate)
        index = STATIC_DIR / "index.html"
        if index.is_file():
            return FileResponse(index)
        raise HTTPException(status_code=404, detail="Not found")


_mount_spa()


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # Do not swallow FastAPI/Starlette HTTP errors
    if isinstance(exc, HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
        )
    # Avoid leaking internals in production
    if IS_PROD:
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )
    return JSONResponse(
        status_code=500,
        content={"detail": str(exc)},
    )
