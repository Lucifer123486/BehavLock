"""BehavLock FastAPI backend server."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)
except ImportError:
    pass

from app.diff_engine import evaluate_behavioral_equivalence
from app.fixtures import get_fixture, list_fixtures
from app.gemini_miner import (
    GeminiApiError,
    GeminiConfigError,
    build_offline_baseline_invariants,
    mine_invariants_with_gemini,
)
from app.sandbox_runner import run_ai_unit_tests_in_sandbox, run_dual_sandbox
from mcp_server import enable_in_process_mode, mcp as behavlock_mcp


BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

# Run MCP tool invocations directly in-process when served from FastAPI.
enable_in_process_mode()
mcp_http_app = behavlock_mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    async with behavlock_mcp.session_manager.run():
        yield


app = FastAPI(
    title="BehavLock",
    description="Deterministic Behavioral-Equivalence Gate for AI Legacy Migrations",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Mcp-Session-Id"],
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# --- Request / Response Models ---


class RunAiTestsRequest(BaseModel):
    migrated_code: str = Field(..., min_length=1)
    ai_unit_tests: str = Field(..., min_length=1)
    migrated_entrypoint: Optional[str] = None


class MineInvariantsRequest(BaseModel):
    fixture_id: Optional[str] = "custom"
    legacy_code: str = Field(..., min_length=1)
    migrated_code: Optional[str] = None
    sample_traces: List[Dict[str, Any]] = Field(default_factory=list)


class RunGateRequest(BaseModel):
    fixture_id: str = "custom"
    legacy_code: str = Field(..., min_length=1)
    migrated_code: str = Field(..., min_length=1)
    legacy_entrypoint: Optional[str] = None
    migrated_entrypoint: Optional[str] = None
    sample_traces: List[Dict[str, Any]] = Field(default_factory=list)
    invariants: Optional[List[Dict[str, Any]]] = None
    volatile_fields: Optional[List[str]] = None
    adversarial_test_inputs: Optional[List[Dict[str, Any]]] = None


# --- Routes ---


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Landing page static/index.html not found.")
    return FileResponse(str(index_path))


@app.get("/demo", include_in_schema=False)
def serve_demo() -> FileResponse:
    demo_path = STATIC_DIR / "demo.html"
    if not demo_path.exists():
        raise HTTPException(status_code=404, detail="Demo dashboard static/demo.html not found.")
    return FileResponse(str(demo_path))


@app.get("/mcp", include_in_schema=False)
def serve_mcp_page() -> FileResponse:
    mcp_path = STATIC_DIR / "mcp.html"
    if not mcp_path.exists():
        raise HTTPException(status_code=404, detail="MCP integration page static/mcp.html not found.")
    return FileResponse(str(mcp_path))


@app.get("/download/mcp_server.py", include_in_schema=False)
def download_mcp_server() -> FileResponse:
    script_path = BASE_DIR / "mcp_server.py"
    if not script_path.exists():
        raise HTTPException(status_code=404, detail="MCP server script mcp_server.py not found.")
    return FileResponse(
        str(script_path),
        media_type="text/x-python",
        filename="behavlock_mcp_server.py",
    )


@app.get("/favicon.ico", include_in_schema=False)
def serve_favicon() -> FileResponse:
    ico_path = STATIC_DIR / "favicon.ico"
    if ico_path.exists():
        return FileResponse(str(ico_path), media_type="image/x-icon")
    svg_path = STATIC_DIR / "favicon.svg"
    if svg_path.exists():
        return FileResponse(str(svg_path), media_type="image/svg+xml")
    raise HTTPException(status_code=404, detail="Favicon not found.")


@app.get("/health")
def health_check() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": "behavlock",
        "gemini_model": "gemini-2.5-flash",
        "gemini_configured": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        "mcp_endpoint": "/api/mcp",
    }


@app.get("/api/fixtures")
def get_all_fixtures() -> Dict[str, Any]:
    fixtures = list_fixtures()
    return {
        "default_fixture_id": "gst_billing",
        "fixtures": fixtures,
    }


@app.post("/api/run-ai-tests")
def api_run_ai_tests(req: RunAiTestsRequest) -> Dict[str, Any]:
    try:
        return run_ai_unit_tests_in_sandbox(
            migrated_code=req.migrated_code,
            tests_code=req.ai_unit_tests,
            migrated_entrypoint=req.migrated_entrypoint,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/mine-invariants")
def api_mine_invariants(req: MineInvariantsRequest) -> Dict[str, Any]:
    try:
        return mine_invariants_with_gemini(
            legacy_code=req.legacy_code,
            sample_traces=req.sample_traces,
            migrated_code=req.migrated_code,
        )
    except SyntaxError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Legacy Python code has a syntax error on line {exc.lineno}: {exc.msg}",
        ) from exc
    except GeminiConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GeminiApiError as exc:
        msg = str(exc)
        status = 429 if "429" in msg else 502
        raise HTTPException(status_code=status, detail=msg) from exc


@app.post("/api/run-gate")
def api_run_gate(req: RunGateRequest) -> Dict[str, Any]:
    fixture = get_fixture(req.fixture_id) if req.fixture_id else None
    sample_traces = req.sample_traces or (fixture["sample_traces"] if fixture else [])
    volatile_hint = fixture.get("volatile_fields_hint", []) if fixture else []

    invariants = req.invariants
    volatile_fields = req.volatile_fields
    adversarial_inputs = req.adversarial_test_inputs

    # If Step 2 was skipped or offline, derive deterministic AST boundary corpus
    if not adversarial_inputs:
        try:
            baseline = build_offline_baseline_invariants(
                legacy_code=req.legacy_code,
                sample_traces=sample_traces,
                volatile_fields_hint=volatile_hint,
            )
        except SyntaxError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Legacy Python code has a syntax error on line {exc.lineno}: {exc.msg}",
            ) from exc
        if not invariants:
            invariants = baseline["invariants"]
        if volatile_fields is None:
            volatile_fields = baseline["volatile_fields"]
        adversarial_inputs = baseline["adversarial_test_inputs"]
        corpus_source = "ast_deterministic_baseline"
    else:
        invariants = invariants or []
        volatile_fields = volatile_fields if volatile_fields is not None else volatile_hint
        corpus_source = "gemini_plus_ast"

    # Normalize test case payloads to {args, rationale, target_invariant_id}
    cases_meta: List[Dict[str, Any]] = []
    raw_args_list: List[Dict[str, Any]] = []
    for item in adversarial_inputs:
        if isinstance(item, dict) and "args" in item and isinstance(item["args"], dict):
            cases_meta.append(item)
            raw_args_list.append(item["args"])
        elif isinstance(item, dict):
            cases_meta.append({"args": item, "rationale": "Custom input", "target_invariant_id": "INV-CUSTOM"})
            raw_args_list.append(item)

    if not raw_args_list:
        raise HTTPException(
            status_code=422,
            detail="No valid adversarial test inputs could be constructed.",
        )

    try:
        exec_res = run_dual_sandbox(
            legacy_code=req.legacy_code,
            migrated_code=req.migrated_code,
            cases=raw_args_list,
            legacy_entrypoint=req.legacy_entrypoint or (fixture["entrypoint_legacy"] if fixture else None),
            migrated_entrypoint=req.migrated_entrypoint or (fixture["entrypoint_migrated"] if fixture else None),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    gate_report = evaluate_behavioral_equivalence(
        fixture_id=req.fixture_id,
        legacy_code=req.legacy_code,
        migrated_code=req.migrated_code,
        cases_meta=cases_meta,
        legacy_results=exec_res["legacy_results"],
        migrated_results=exec_res["migrated_results"],
        invariants=invariants,
        volatile_fields=volatile_fields,
    )
    gate_report["corpus_source"] = corpus_source
    gate_report["legacy_entrypoint"] = exec_res["legacy_entrypoint"]
    gate_report["migrated_entrypoint"] = exec_res["migrated_entrypoint"]
    return gate_report


@app.exception_handler(Exception)
async def global_exception_handler(_, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal BehavLock error: {exc}"},
    )


# Mount FastMCP Streamable HTTP ASGI app after /api/* REST routes so POST/GET /api/mcp
# resolves cleanly without trailing-slash redirects.
app.mount("/api", mcp_http_app)
