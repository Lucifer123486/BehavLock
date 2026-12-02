# BehavLock — Complete Engineering Context & Build Report

> **Purpose of this document:** Self-contained technical context for onboarding any AI agent or engineer onto **BehavLock** ("Deterministic Behavioral-Equivalence Gate for AI Legacy Migrations"). It documents the exact architecture, every file and symbol, API contracts, design system, environment setup, issues encountered & resolved, and verified behavior.

---

## 1. Executive Summary

**BehavLock** is a single-container Python + FastAPI web application that acts as a deterministic behavioral-equivalence gate for AI-assisted legacy code migrations. It demonstrates why naive AI-generated unit tests pass (`5/5 Passed — False Green`) on broken migrations and catches subtle financial/compliance regressions using:
1. **Python AST static analysis + Gemini structured invariant mining** (`google-genai` SDK with Pydantic `response_schema`).
2. **Deterministic boundary & rounding perturbation generation** (producing a 42-case adversarial corpus).
3. **Timeout-guarded isolated subprocess dual execution** (`subprocess.run` with `timeout=3`, frozen ticking UTC clock, seeded `uuid.uuid4`, zero temp files, zero Docker-in-Docker, zero external databases).
4. **Bijective volatile-field normalization + root-cause collapse + SHA-256 signed equivalence receipts**.
5. **Two-page Agiloft-inspired enterprise web UI** (`/` product landing page + `/demo` interactive equivalence workbench).

---

## 2. Repository Inventory (`d:\BehavLock`)

| Path | Size / Lines | Role |
|---|---|---|
| `app/__init__.py` | 1 line | Package marker |
| `app/main.py` | 241 lines | FastAPI server, `.env` loader (`python-dotenv`), static serving (`/`, `/demo`, `/favicon.ico`), API endpoints, error handlers |
| `app/fixtures.py` | 699 lines | 3 Indian enterprise migration scenarios (`gst_billing`, `tds_ledger`, `upi_settlement`) with legacy, buggy migrated, verified fixed code, traces, and 5 AI unit tests |
| `app/gemini_miner.py` | 530 lines | AST metadata extractor, `google-genai` structured output miner with model fallback (`gemini-2.5-flash` -> `gemini-3.5-flash-lite` -> `gemini-2.5-flash-lite`), deterministic boundary augmenter, and offline AST baseline builder |
| `app/sandbox_runner.py` | 412 lines | Isolated `subprocess.run(..., timeout=3)` worker runner for dual execution (`run_dual_sandbox`) and AI unit tests (`run_ai_unit_tests_in_sandbox`) |
| `app/diff_engine.py` | 441 lines | Bijective volatile-field validator, failure signature classifier, root-cause collapse, invariant matcher, and SHA-256 receipt signer |
| `static/index.html` | 1,423 lines | Enterprise SaaS product landing page (`/`) styled after `https://www.agiloft.com/` |
| `static/demo.html` | 1,101 lines | Dedicated interactive workbench (`/demo`) matching the same design system |
| `static/favicon.svg` | 6 lines | Vector 3-bar favicon (`#000000` bg, 2 white bars + `#F9922F` orange bar) |
| `static/favicon.png` | 420 bytes | Raster `37x37` PNG favicon |
| `static/favicon.ico` | 1,994 bytes | Multi-size ICO (`16x16`, `32x32`, `48x48`) |
| `Dockerfile` | 24 lines | Single-stage `python:3.11-slim`, non-root `appuser`, Uvicorn on `${PORT:-8080}` |
| `requirements.txt` | 4 lines | `fastapi`, `uvicorn[standard]`, `pydantic`, `google-genai` |
| `README.md` | 118 lines | Architecture diagram, local setup, and `gcloud run deploy` instructions |
| `BEHAVLOCK_EXPLAINED.txt` | 299 lines | Line-by-line block & function explanation reference |
| `.env` | 69 bytes | Local backend environment config (`GEMINI_API_KEY=[REDACTED]`) |
| `.gitignore` | 31 bytes | Excludes `.env`, `__pycache__/`, `*.pyc`, `.venv/` |

---

## 3. Backend Architecture & Exact Symbol Reference

### 3.1 `app/main.py` — FastAPI Routes & Request Models
- Startup loads `.env` via `dotenv.load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)` (wrapped in `try/except ImportError`).
- Mounts `/static` via `StaticFiles`.
- **Pydantic Request Models:** `RunAiTestsRequest`, `MineInvariantsRequest`, `RunGateRequest`.
- **Routes:**
  - `GET /` (`serve_index`) → serves `static/index.html`.
  - `GET /demo` (`serve_demo`) → serves `static/demo.html`.
  - `GET /favicon.ico` (`serve_favicon`) → serves `static/favicon.ico` (or `favicon.svg` fallback).
  - `GET /health` (`health_check`) → returns `{"status": "ok", "service": "behavlock", "gemini_model": "gemini-2.5-flash", "gemini_configured": <bool>}`.
  - `GET /api/fixtures` (`get_all_fixtures`) → returns `{"default_fixture_id": "gst_billing", "fixtures": [...]}`.
  - `POST /api/run-ai-tests` (`api_run_ai_tests`) → runs `ai_unit_tests` against `migrated_code` inside an isolated subprocess.
  - `POST /api/mine-invariants` (`api_mine_invariants`) → calls `mine_invariants_with_gemini`; returns `422` on Python syntax errors, `400` on `GeminiConfigError`, `429` on quota/rate-limit, `502` on upstream API failure.
  - `POST /api/run-gate` (`api_run_gate`) → if `adversarial_test_inputs` is omitted, derives 42 cases via `build_offline_baseline_invariants`; executes `run_dual_sandbox`; evaluates diffs via `evaluate_behavioral_equivalence`.

### 3.2 `app/fixtures.py` — Pre-Loaded Enterprise Scenarios
1. **`gst_billing` (Default)** — *Indian B2B GST & Tiered Discount Billing Engine*
   - `calculate_invoice_legacy` vs `calculate_invoice_migrated` vs `fixed_code`.
   - **3 Intentional AI Regressions:**
     1. Float `round(val, 2)` banker's rounding drift vs exact integer-paise `ROUND_HALF_UP` (e.g., `qty=1, unit_price=10.50, discount_pct=5.0`).
     2. Wrong slab boundary `subtotal >= 1000.00` instead of `> 1000.00` (18% vs 12% GST at exact `₹1,000.00`).
     3. Broad `try...except Exception` returning `{"total": 0.0, "status": "ok"}` instead of raising `ValueError` on `qty <= 0`.
   - **Volatile fields:** `invoice_uuid`, `generated_at`.
2. **`tds_ledger`** — *TDS (Tax Deducted at Source) Threshold & PAN-Validation Ledger*
   - `compute_tds_legacy` vs `compute_tds_migrated` vs `fixed_code`.
   - **3 Intentional AI Regressions:** crashes with `AttributeError` on `pan=None` (`pan.strip().upper()`), drops 20% Section 206AA fallback for empty/invalid PAN, and uses float `round(val, 2)` causing drift on fractional TDS (e.g., `amount=30000.35`).
   - **Volatile fields:** `ledger_tx_id`, `computed_at`.
3. **`upi_settlement`** — *UPI / NEFT Settlement Fee & Cut-off Window Calculator*
   - `calculate_settlement_legacy` vs `calculate_settlement_migrated` vs `fixed_code`.
   - **3 Intentional AI Regressions:** swallows `amount <= 0` (`status="SKIPPED"` instead of `ValueError`), uses `>= 2000.0` instead of `> 2000.0` for UPI fee, and off-by-one NEFT cut-off (`hour_ist <= 18` instead of `< 18`).
   - **Volatile fields:** `settlement_ref`, `queued_at`.
- All 3 fixtures include 5 happy-path AI unit tests that pass **5/5 (`is_false_green = True`)** against the buggy migrations.

### 3.3 `app/gemini_miner.py` — AST + Gemini Miner
- **Schemas (`BaseModel`):** `InvariantItem`, `GeminiAdversarialInput` (uses `args_json: str` to avoid OpenAPI `additionalProperties` rejection with dynamic parameter maps in Gemini structured output), `GeminiMineSchema`.
- **`extract_ast_metadata(source_code)`:** Parses function signatures, defaults, `raise` statements, `If`/`IfExp` conditions, numeric/string constants, and volatile calls (`uuid`, `now`, `utcnow`, `time`, `random`).
- **`augment_adversarial_inputs(...)`:** Scales paise constants (`>= 10000` divisible by `100`) to rupees, builds branch/enum cross-contexts (`UPI`/`NEFT`, `194J`/`194C`), generates `±0.01` / `±1` boundary perturbations, `0`/`-1`/`None`/`""`/`"   "` validation probes, and fractional banker's rounding edge cases (`10.50`, `100.25`, `333.33`, `30000.35`, `30001.25`), interleaving categories up to `max_cases=42`.
- **`mine_invariants_with_gemini(...)`:** Reads `GEMINI_API_KEY` from `os.environ` (never exposed to frontend), builds prompt from AST + legacy code + traces, calls `client.models.generate_content` with `response_mime_type="application/json"` and `response_schema=GeminiMineSchema`. Automatically tries `GEMINI_MODEL` (if set), `"gemini-2.5-flash"`, `"gemini-3.5-flash-lite"`, and `"gemini-2.5-flash-lite"` on `404 NOT_FOUND`.
- **`build_offline_baseline_invariants(...)`:** Deterministic AST-only fallback corpus when Step 2 is skipped.

### 3.4 `app/sandbox_runner.py` — Isolated Subprocess Runner
- **`detect_entrypoint_name(code, fallback)`:** AST lookup of primary top-level `FunctionDef`.
- **`_EVAL_WORKER_SCRIPT` & `_AI_TEST_WORKER_SCRIPT`:** Passed via `sys.executable -c ...` with JSON on `stdin` (`timeout=3`, `_minimal_env()` strips `GEMINI_API_KEY` from worker subprocesses, zero `/tmp` files).
  - Injects `_DeterministicDatetime` (base `2026-01-15T10:00:00Z` ticking `+1s` per call) and seeded `uuid.uuid4`.
  - `run_dual_sandbox(...)` runs Legacy (`seed=20260115`, `clock_offset_sec=0`) and Migrated (`seed=90260115`, `clock_offset_sec=300`) concurrently via `ThreadPoolExecutor(max_workers=2)` so both produce distinct valid UUIDs/timestamps, exercising true 1:1 bijective normalization rather than identical-seed equality.
  - `run_cases_in_sandbox(...)` falls back to per-case concurrent subprocesses (`max_workers=6`) if a batch times out.

### 3.5 `app/diff_engine.py` — Bijective Diff & Receipt Signer
- **`_validate_volatile_value`:** Validates UUID format (`uuid.UUID`) and ISO-8601 timestamps.
- **`evaluate_behavioral_equivalence`:**
  - Tracks `forward_map` (`legacy -> migrated`) and `reverse_map` (`migrated -> legacy`) per volatile field to enforce strict 1:1 bijection across all cases (`VOLATILE_BIJECTION_VIOLATION` if hardcoded/reused/malformed).
  - Classifies failures into signatures (`SWALLOWED_EXCEPTION`, `UNEXPECTED_EXCEPTION`, `EXCEPTION_TYPE_MISMATCH`, `BOUNDARY_SLAB_MISMATCH`, `ROUNDING_DRIFT`, `VOLATILE_BIJECTION_VIOLATION`, `VALUE_MISMATCH`) and collapses them into `root_cause_groups` mapped to mined invariants.
  - Generates cryptographic SHA-256 receipt (`behavlock.receipt.v1`) hashing `legacy_code`, `migrated_code`, `invariants`, `test_corpus`, and `receipt_signature_sha256`.

---

## 4. Frontend Design & Architecture (`static/index.html` & `static/demo.html`)

### 4.1 Design System (Modeled Live After `https://www.agiloft.com/`)
- **Corner geometry:** Strict `border-radius: 0px` globally (`*, *::before, *::after { border-radius: 0px !important; }`).
- **Palette:**
  - Neutrals: `#000000`, `#0d0d0d`, `#3c3c3c`, `#606060`, `#979797`, `#dedede`, `#f5f5f5`, `#ffffff`
  - Warm Cream: `#fbf8f1`, `#f6f3ea`, `#edeae1`, `#d7d4cb`
  - Navy / Slate: `#141c25`, `#1f2832`, `#2c3947`, `#485768`, `#7799c3`, `#afbfd3`
  - Brand Accent (Blaze Orange): `#f9922f`, `#ee7501`, `#ffce7f`
- **Typography:**
  - Editorial display headings & hero stats: `Newsreader` (weight `200`, matching Agiloft's `Teodor`).
  - UI, navigation & body copy: `Plus Jakarta Sans` (matching `Messinasansweb`).
  - Code, JSON & hashes: `JetBrains Mono`.
- **Favicon & Tab Branding:**
  - 3-slanted-bar icon (`static/favicon.svg`, `static/favicon.png`, `static/favicon.ico`) served at `/favicon.ico` and `/static/favicon.*`, with concise `<title>BehavLock</title>` (`/`) and `<title>BehavLock — Workbench</title>` (`/demo`).

### 4.2 Two-Page Structure
1. **`/` (`static/index.html`) — Premium SaaS Landing Page (12 Sections):**
   - Blaze Orange dismissible announcement bar (`#f9922f`)
   - Sticky `#000000` navbar (`69px`, `1px` `#485768` shadow) with `Launch Live Demo` → `/demo`
   - Dark `#000000` Hero featuring **exact Agiloft 4-path SVG lines** (`#bi-path-1..4`, `width: 198%`, `top: 195px`, `1.8s` clip-path wipe reveal + 12 traveling auto-rotated `#ee7501` squares over `14s`) contained inside the first viewport, plus 3 auto-advancing (`8s`) showcase tabs over a cream grid stage
   - Logo marquee strip with `#f9922f` vertical divider
   - White platform showcase (`#platform`) with animated `#f9922f` circuit SVG + numbered `01/02/03` tabs (`#edeae1` cream left + `#f9922f`/`#7799c3`/`#141c25` textured grids right)
   - Deep Navy Impact section (`#141c25`) with 4 interactive tabs
   - Cloud Run isometric wireframe-to-orange cube SVG section
   - Proof Metrics & Pull Quote (`42×` in `152px` `#ee7501`, `100%` / `0` sub-stats, 5-tab scenario switcher)
   - Black "Point, click, & verify." section with animated arch dot, 7-tile architecture strip, and `2px solid #f9922f` feature borders
   - White Trifecta Architecture (4 quadrants around cream/orange 5-cube cluster)
   - **Explore by domain** (`#scenarios`) with 4 custom domain SVG illustrations (`GST slab step`, `TDS PAN branching`, `18:00 IST timeline`, `AST == seal`), interactive `←`/`→` highlight arrows, and precision ruler tick divider with `#f9922f` diamond marker
   - Sticky split engineering notes (`#resources`), Deep Navy Pre-Footer CTA with animated `<canvas>` timeline bars, and `#000000` Footer with monumental `BehavLock` watermark.
2. **`/demo` (`static/demo.html`) — Interactive Workbench:**
   - Supports `?case=gst_billing|tds_ledger|upi_settlement|custom` query params.
   - Scenario tabs, **Apply Verified Fix** switch, **Download Proof Receipt**, 3-tab `300px` code editor (`01 Old vs. New Code`, `02 Sample Inputs`, `03 AI Unit Tests`) with synced line-number gutters and `Tab` support.
   - Step 01 (`Run AI Tests`), Step 02 (`Extract Business Rules` — backend `.env` only, no UI API key input), Step 03 (`Run BehavLock Check` with plain-English bug cards, side-by-side diffs hiding volatile UUID/timestamp noise, `Copy Fix Prompt for Antigravity`, and SHA-256 Audit Receipt).

---

## 5. Key Issues Encountered & Resolved During Build

1. **Offline/AST Boundary Coverage (`app/gemini_miner.py`):** Early offline AST perturbations didn't hit `ROUNDING_DRIFT` in `gst_billing`/`tds_ledger` or `hour_ist=18` in `upi_settlement` because raw paise constants (`200000`) crowded out rupee thresholds (`2000.0`) and branch enum contexts (`NEFT`) weren't paired with integer boundaries. Fixed by scaling paise constants to rupees first, pairing branch enums with boundary probes, adding IEEE-754 half-paisa triggers (`10.50`, `30000.35`), and interleaving categories.
2. **PowerShell Quoting & Package Installation (`google-genai`):** Local Windows environment had Python `3.10` (with `google-generativeai` instead of `google-genai`). Installed `google-genai 2.33.0` (which upgraded `pydantic` to `2.14.4` and `httpx` to `0.29.0`) and verified full compatibility with `fastapi 0.111.0` and `uvicorn 0.29.0`.
3. **Gemini Model Availability (`404 NOT_FOUND`):** The configured `GEMINI_API_KEY` returned `404 NOT_FOUND` for `gemini-2.5-flash` ("no longer available to new users. Please update your code to use models/gemini-3.5-flash-lite"). Added clean automatic model fallback (`gemini-2.5-flash` → `gemini-3.5-flash-lite` → `gemini-2.5-flash-lite`) in `app/gemini_miner.py`.
4. **Windows Uvicorn `--reload` Stale Worker:** `uvicorn --reload` hung on Windows file-watch restart when editing `app/gemini_miner.py`. Switched the running server to clean `uvicorn app.main:app --host 127.0.0.1 --port 8080` (no `--reload`) so changes take effect cleanly on restart.

---

## 6. Verified Test & Runtime State (All Passed After Final Edits)

- **Backend & Sandbox Suite (`TestClient`):**
  - `GET /health` → `200 OK`, `gemini_configured: true` (via `.env`).
  - `GET /api/fixtures` → 3 fixtures (`gst_billing`, `tds_ledger`, `upi_settlement`).
  - `POST /api/run-ai-tests` → `5/5 PASSED (False Green)` across all 3 fixtures.
  - `POST /api/mine-invariants` (live Gemini call) → `200 OK` via `gemini-3.5-flash-lite`, returning 6 invariants, `['invoice_uuid', 'generated_at']`, 26–27 Gemini payloads, and 42 total adversarial cases.
  - `POST /api/run-gate` (buggy migrations) → `GATE_FAILED` catching all expected root-cause clusters (`SWALLOWED_EXCEPTION`, `BOUNDARY_SLAB_MISMATCH`, `ROUNDING_DRIFT`, `UNEXPECTED_EXCEPTION`) with `volatile_bijective=True`.
  - `POST /api/run-gate` (verified fixes) → `GATE_PASSED` (`42/42`) with signed SHA-256 receipts across all 3 fixtures.
  - Bijection tampering test (hardcoded constant UUID) → `GATE_FAILED` with `['VOLATILE_BIJECTION_VIOLATION']` and `bijective_match=False`.
  - Static/Favicon routes → `GET /favicon.ico`, `GET /static/favicon.svg`, `GET /static/favicon.png`, `GET /`, and `GET /demo` all return `200 OK`.
- **Live Browser Verification (Chrome at `1440×900`):**
  - Verified hero 4-line animation, domain card SVG illustrations + arrow cycling, `/` → `/demo` navigation, and live Step 1 → Step 2 (Gemini) → Step 3 (`3 Hidden Bugs Caught` and `42/42 Safe to Merge`) with **0 JavaScript runtime errors**.
- **Active Local Server:** Running outside sandbox via `C:\Users\Mayur Patil\AppData\Local\Programs\Python\Python310\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8080`.
