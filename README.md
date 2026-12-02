<div align="center">

<img src="static/favicon.svg" alt="BehavLock Logo" width="64" height="64" />

# BehavLock

### Deterministic Behavioral-Equivalence Gate for AI Legacy Migrations

*AI writes the rewrite. BehavLock proves it didn't break your business rules.*

<p>
  <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/FastAPI-0.111+-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Gemini-google--genai-4285F4?style=for-the-badge&logo=googlegemini&logoColor=white" alt="Google Gemini" />
  <img src="https://img.shields.io/badge/Pydantic-v2-E92063?style=for-the-badge&logo=pydantic&logoColor=white" alt="Pydantic v2" />
  <img src="https://img.shields.io/badge/Tailwind_CSS-UI-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white" alt="Tailwind CSS" />
  <img src="https://img.shields.io/badge/Docker-python:3.11--slim-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker" />
  <img src="https://img.shields.io/badge/Cloud_Run-Ready-4285F4?style=for-the-badge&logo=googlecloud&logoColor=white" alt="Google Cloud Run" />
  <img src="https://img.shields.io/badge/Audit-SHA--256_Receipts-F9922F?style=for-the-badge" alt="SHA-256 Audit Receipts" />
</p>

<p>
  <a href="#-the-false-green-problem">The Problem</a> &bull;
  <a href="#-architecture--pipeline">Architecture</a> &bull;
  <a href="#-enterprise-migration-scenarios">Scenarios</a> &bull;
  <a href="#-quick-start">Quick Start</a> &bull;
  <a href="#-api-reference">API Reference</a> &bull;
  <a href="#-free-1-click-deploy-on-render">Render Deploy</a> &bull;
  <a href="#-cloud-run-deployment">Cloud Run Deploy</a>
</p>

</div>

---

## Why BehavLock?

When teams use AI to modernize legacy business functions (billing engines, tax ledgers, payment rails), AI-generated characterization unit tests routinely report **5/5 PASSED** because they only exercise happy paths. Meanwhile, subtle regressions slip straight into production:

| What AI Unit Tests Check | What Actually Breaks in Production | How **BehavLock** Catches It |
| :--- | :--- | :--- |
| Standard inputs (`qty=2, price=200`) | **Sub-rupee rounding drift** (`round(x, 2)` vs integer-paise `ROUND_HALF_UP`) | Probes fractional edge cases (`.05`, `.25`, `.33`, `.35`) |
| Mid-tier inputs (`subtotal=4750`) | **Off-by-one slab boundaries** (`>= 1000.00` instead of `> 1000.00`) | Perturbs every AST threshold (`b - 0.01`, `b`, `b + 0.01`) |
| Valid non-null inputs | **Swallowed errors / `None` crashes** (`try...except` returning `"ok"`, or `None.strip()`) | Injects `0`, `-1`, `None`, `""`, and `"   "` across every parameter |
| Naive JSON equality fails on UUIDs | **False alarms** on dynamic `uuid4()` and `datetime.now()` fields | Enforces **1:1 bijective mapping** + format validation (`0` false positives) |

> [!IMPORTANT]
> **Hard Cloud Run Constraints Built-In:** BehavLock executes legacy and migrated Python functions concurrently inside **timeout-guarded isolated Python subprocesses** (`subprocess.run(..., timeout=3)`) via `stdin`/`stdout` JSON — requiring **zero Docker-in-Docker**, **zero KVM**, **zero `/tmp` temp files**, and **zero external databases**.

---

## Architecture & Pipeline

```mermaid
flowchart LR
    UI["Landing Page (/) & Workbench (/demo)"] -->|"1. Run AI Tests"| T["Subprocess AI Test Runner"]
    UI -->|"2. Extract Business Rules"| G["AST Parser + Gemini Miner<br/>(app/gemini_miner.py)"]
    G -->|"42 Adversarial Inputs<br/>+ Volatile Field Hints"| S["Dual-Execution Sandbox<br/>(app/sandbox_runner.py)"]
    S -->|"Legacy (Frozen Clock/Seed)<br/>vs. Migrated (Concurrent)"| D["Bijective Diff Engine<br/>(app/diff_engine.py)"]
    D -->|"Root-Cause Collapse<br/>+ SHA-256 Receipt"| V["Gate Verdict:<br/>GATE_FAILED / GATE_PASSED"]
```

### Core Capabilities

- **False-Green Exposure (`POST /api/run-ai-tests`):** Runs the migrated code against AI-generated unit tests inside a stripped-environment subprocess to reveal happy-path bias (`5/5 Passed — Looks Safe ("False Green")`).
- **AST + Gemini Business Invariant Miner (`POST /api/mine-invariants`):** Extracts function signatures, branch inequalities, constants, and `raise` statements via Python `ast`, then calls Google's `google-genai` SDK (`gemini-2.5-flash` with automatic `gemini-3.5-flash-lite` / `gemini-2.5-flash-lite` fallback) using strict Pydantic `response_schema` JSON output.
- **Deterministic Boundary Augmenter:** Expands Gemini payloads up to **42 adversarial cases** with automated `±0.01`, `±1`, `0`, `-1`, `None`, empty-string, branch-enum cross-products, and banker's-rounding edge cases.
- **Bijective Volatile-Field Normalization:** Automatically validates UUID and ISO-8601 format plus **strict 1:1 injectivity/surjectivity** across all 42 runs — zero false alarms on genuine dynamic IDs, while hardcoded/reused IDs immediately fail with `VOLATILE_BIJECTION_VIOLATION`.
- **Root-Cause Collapse & Antigravity Remediation:** Groups dozens of raw failures into clean clusters (`ROUNDING_DRIFT`, `BOUNDARY_SLAB_MISMATCH`, `SWALLOWED_EXCEPTION`, `UNEXPECTED_EXCEPTION`) and exports a **1-click Antigravity Fix Prompt** + downloadable **SHA-256 Equivalence Receipt (`.json`)**.

---

## Enterprise Migration Scenarios

BehavLock ships with **3 pre-loaded Indian FinTech / Tax / Banking migration fixtures** plus a **Custom Python Code** mode on `/demo`:

<details>
<summary><strong>01 &bull; Indian B2B GST &amp; Tiered Discount Billing Engine</strong> (<code>gst_billing</code> &mdash; Default)</summary>

- **Legacy (`calculate_invoice_legacy`):** Integer-paise `ROUND_HALF_UP` arithmetic, 5% bulk discount for `qty >= 10`, 12% GST for `subtotal <= ₹1,000.00` and 18% strictly above, raises `ValueError("Invalid quantity")` on `qty <= 0`, emits `invoice_uuid` & `generated_at`.
- **3 Buggy AI Regressions Caught:**
  1. `ROUNDING_DRIFT`: Switches to float `round(val, 2)`, causing sub-rupee drift (`qty=1, unit_price=10.50, discount_pct=5.0`).
  2. `BOUNDARY_SLAB_MISMATCH`: Uses `>= 1000.00` instead of `>`, miscalculating exact `₹1,000.00` orders (`₹1,120.00` vs `₹1,180.00`).
  3. `SWALLOWED_EXCEPTION`: Broad `try...except Exception` returns `{"total": 0.0, "status": "ok"}` on `qty <= 0` instead of raising `ValueError`.
- **Verified Fix:** Toggle **Apply Verified Fix** on `/demo` to verify `42/42` behavioral equivalence.

</details>

<details>
<summary><strong>02 &bull; TDS (Tax Deducted at Source) Threshold &amp; PAN Ledger</strong> (<code>tds_ledger</code>)</summary>

- **Legacy (`compute_tds_legacy`):** Enforces Section `194J` (`> ₹30,000`) / `194C` (`> ₹10,000`) thresholds, 10% TDS for valid 10-character PANs, **20% Section 206AA fallback** when PAN is `None`/empty/invalid, and integer-paise `ROUND_HALF_UP` math.
- **3 Buggy AI Regressions Caught:**
  1. `UNEXPECTED_EXCEPTION`: Calls `pan.strip().upper()` without a null guard, crashing with `AttributeError` on `pan=None`.
  2. `BOUNDARY_SLAB_MISMATCH`: Drops the 20% Section 206AA penalty fallback when `pan=""`.
  3. `ROUNDING_DRIFT`: Float banker's rounding drifts on fractional TDS (`amount=30000.35`).

</details>

<details>
<summary><strong>03 &bull; UPI / NEFT Settlement Fee &amp; Cut-off Calculator</strong> (<code>upi_settlement</code>)</summary>

- **Legacy (`calculate_settlement_legacy`):** Validates positive `amount` and `0 <= hour_ist <= 23`; charges ₹0 (`<= ₹2,000`) or ₹5 + 18% GST (`> ₹2,000`) for UPI; applies NEFT fee slabs + RBI `18:00 IST` cut-off (`hour_ist < 18` → `T+0`, `>= 18` → `T+1`).
- **3 Buggy AI Regressions Caught:**
  1. `SWALLOWED_EXCEPTION`: Skips `amount <= 0` validation (`{"status": "SKIPPED"}`) instead of raising `ValueError`.
  2. `BOUNDARY_SLAB_MISMATCH`: Charges UPI fee at `>= 2000.0` instead of `> 2000.0`.
  3. `BOUNDARY_SLAB_MISMATCH`: Off-by-one NEFT cut-off (`hour_ist <= 18` settles `18:00` as `T+0` instead of `T+1`).

</details>

---

## Tech Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Backend API** | `Python 3.11`, `FastAPI`, `Uvicorn` | Single-container async HTTP server & static asset delivery |
| **AI & Static Analysis** | `google-genai`, `Pydantic v2`, `ast` | Structured business invariant extraction (`response_schema`) + AST probing |
| **Execution Sandbox** | `subprocess.run`, `ThreadPoolExecutor` | Isolated `timeout=3s` workers with ticking frozen UTC clock & seeded UUID4 |
| **Diff & Audit** | `hashlib` (`SHA-256`), custom bijection | 1:1 volatile field validation, root-cause collapse, signed `.json` receipts |
| **Frontend UI** | `HTML5`, `Tailwind CSS`, `Vanilla JS` | Two-page enterprise UI (`/` product landing + `/demo` live workbench) |
| **Packaging** | `Docker` (`python:3.11-slim`) | Non-root `appuser` container listening on `${PORT:-8080}` |

---

## Quick Start

### 1. Local Python Setup

```bash
# Clone the repository
git clone https://github.com/Lucifer123486/BehavLock.git
cd BehavLock

# Create virtual environment & install dependencies
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Configure your Gemini API key
cp .env.example .env             # Windows: copy .env.example .env
# Edit .env and set GEMINI_API_KEY=your-gemini-api-key

# Start the server
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

Open **http://127.0.0.1:8080** for the product overview and **http://127.0.0.1:8080/demo** for the interactive workbench.

### 2. Run with Docker

```bash
docker build -t behavlock:latest .
docker run --rm -p 8080:8080 -e GEMINI_API_KEY="${GEMINI_API_KEY}" behavlock:latest
```

---

## API Reference

<details>
<summary><strong><code>GET /health</code></strong> &mdash; Service health &amp; Gemini readiness</summary>

```json
{
  "status": "ok",
  "service": "behavlock",
  "gemini_model": "gemini-2.5-flash",
  "gemini_configured": true
}
```

</details>

<details>
<summary><strong><code>GET /api/fixtures</code></strong> &mdash; Fetch pre-loaded enterprise migration scenarios</summary>

Returns `default_fixture_id` (`"gst_billing"`) and full definitions for `gst_billing`, `tds_ledger`, and `upi_settlement`.

</details>

<details>
<summary><strong><code>POST /api/run-ai-tests</code></strong> &mdash; Execute AI characterization tests in an isolated subprocess</summary>

```json
{
  "migrated_code": "def calculate_invoice_migrated(...): ...",
  "ai_unit_tests": "def test_small_order_standard_gst(fn): ..."
}
```
Returns `passed_count`, `failed_count`, `is_false_green`, `verdict_label` (e.g. `"5/5 PASSED (False Green)"`), and per-test timings.

</details>

<details>
<summary><strong><code>POST /api/mine-invariants</code></strong> &mdash; Extract invariants &amp; adversarial payloads via AST + Gemini</summary>

```json
{
  "fixture_id": "gst_billing",
  "legacy_code": "def calculate_invoice_legacy(...): ...",
  "sample_traces": [{ "input": { "qty": 2, "unit_price": 200.0 }, "expected_legacy_output": {} }]
}
```
Returns structured `invariants`, `volatile_fields`, and 42 `adversarial_test_inputs` (Gemini payloads + deterministic AST perturbations).

</details>

<details>
<summary><strong><code>POST /api/run-gate</code></strong> &mdash; Run dual-sandbox equivalence verification &amp; sign receipt</summary>

```json
{
  "fixture_id": "gst_billing",
  "legacy_code": "...",
  "migrated_code": "...",
  "invariants": [],
  "volatile_fields": ["invoice_uuid", "generated_at"],
  "adversarial_test_inputs": []
}
```
Returns `status` (`"GATE_FAILED"` or `"GATE_PASSED"`), `normalized_volatile_fields`, collapsed `root_cause_groups`, and a cryptographic `receipt` (`behavlock.receipt.v1`).

</details>

---

## Free 1-Click Deploy on Render

This repository includes a [`render.yaml`](render.yaml) Blueprint configured for Render's **Free Docker Tier** (`plan: free`, `healthCheckPath: /health`, Oregon US West region — required for Gemini API IP compatibility).

<a href="https://render.com/deploy?repo=https://github.com/Lucifer123486/BehavLock">
  <img src="https://render.com/images/deploy-to-render-button.svg" alt="Deploy to Render" />
</a>

1. Click **Deploy to Render** above (or go to [dashboard.render.com](https://dashboard.render.com) &rarr; **New +** &rarr; **Blueprint** &rarr; connect `Lucifer123486/BehavLock`).
2. When prompted for `GEMINI_API_KEY`, paste your Gemini API key (marked `sync: false` so it stays private).
3. Render builds [Dockerfile](Dockerfile) automatically and serves your live public `https://behavlock.onrender.com` URL.

---

## Cloud Run Deployment

> [!TIP]
> BehavLock runs with `--min-instances 0` in Tier 1 regions like `asia-south1` (Mumbai) or `us-central1` so idle cost stays `$0` within Google Cloud Run's free tier.

```bash
export PROJECT_ID="your-gcp-project-id"
export GEMINI_API_KEY="your-gemini-api-key"

gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  --project "$PROJECT_ID"

gcloud run deploy behavlock \
  --source . \
  --project "$PROJECT_ID" \
  --region asia-south1 \
  --platform managed \
  --allow-unauthenticated \
  --min-instances 0 \
  --max-instances 2 \
  --memory 512Mi \
  --cpu 1 \
  --timeout 60 \
  --set-env-vars "GEMINI_API_KEY=${GEMINI_API_KEY}"
```

---

## Project Structure

```text
BehavLock/
├── app/
│   ├── __init__.py
│   ├── main.py             # FastAPI server, .env loader, routes (/, /demo, /api/*)
│   ├── fixtures.py         # 3 enterprise migration scenarios + verified fixes
│   ├── gemini_miner.py     # AST extractor + Gemini structured miner + boundary augmenter
│   ├── sandbox_runner.py   # Timeout-guarded Python subprocess dual-runner (3s timeout)
│   └── diff_engine.py      # Bijective noise normalizer, root-cause collapse, SHA-256 receipt
├── static/
│   ├── index.html          # Enterprise SaaS product landing page (/)
│   ├── demo.html           # Interactive Behavioral-Equivalence Workbench (/demo)
│   ├── favicon.svg         # Vector 3-bar favicon
│   ├── favicon.png         # PNG favicon
│   └── favicon.ico         # Multi-resolution ICO favicon
├── .dockerignore           # Excludes .env, .git, and caches from Cloud Build
├── .env.example            # Safe environment variable template
├── .gitignore              # Keeps local .env and __pycache__ out of Git
├── Dockerfile              # Single-stage python:3.11-slim non-root container
├── requirements.txt        # FastAPI, Uvicorn, Pydantic, google-genai, python-dotenv
└── README.md
```
