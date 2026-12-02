# BehavLock

**Deterministic Behavioral-Equivalence Gate for AI Legacy Migrations**

BehavLock prevents "False-Green" AI code migrations from reaching production. When an LLM refactors legacy business logic (such as Indian B2B GST billing, TDS tax deduction, or UPI/NEFT settlement rails), AI-generated characterization unit tests often pass 5/5 on happy paths while masking subtle rounding drift, off-by-one slab boundaries, missing null fallbacks, or swallowed exceptions.

BehavLock combines **Python AST analysis + Gemini 2.5 Flash structured invariant mining** with an **isolated subprocess dual-execution sandbox** and a **bijective noise-normalized diff engine** inside a single lightweight Cloud Run container.

---

## Architecture Overview

```
+-------------------------------------------------------------------------+
|                    FastAPI Single-Container App (PORT 8080)             |
|                                                                         |
|  1. Dashboard UI (static/index.html)                                    |
|     - Side-by-side Legacy vs. AI-Migrated Python Editors                |
|     - 3 Pre-loaded Indian Enterprise Fixtures + Custom Mode             |
|     - "Load Verified Fix" toggle & Antigravity Fix Prompt exporter      |
|                                                                         |
|  2. Gemini + AST Invariant Miner (app/gemini_miner.py)                  |
|     - Parses Python AST (signature, branches, constants, raises)        |
|     - Calls gemini-2.5-flash with strict Pydantic JSON schema           |
|     - Augments with deterministic boundary perturbations (±0.01, 0, -1) |
|                                                                         |
|  3. Isolated Subprocess Sandbox (app/sandbox_runner.py)                 |
|     - Executes Legacy & Migrated concurrently via subprocess.run(t=3s)  |
|     - Deterministic frozen ticking clock & seeded UUID4/RNG             |
|     - Zero temp files, zero Docker-in-Docker, zero external DBs         |
|                                                                         |
|  4. Noise-Normalized Diff Engine (app/diff_engine.py)                   |
|     - 1:1 bijective + format verification on volatile UUIDs/timestamps  |
|     - Root-cause collapse (ROUNDING_DRIFT, BOUNDARY_SLAB_MISMATCH, ...) |
|     - Cryptographic SHA-256 Signed Equivalence Receipt (.json)          |
+-------------------------------------------------------------------------+
```

---

## Project Structure

```
BehavLock/
├── app/
│   ├── __init__.py
│   ├── main.py             # FastAPI server & API routes
│   ├── fixtures.py         # 3 enterprise migration scenarios + verified fixes
│   ├── gemini_miner.py     # AST extractor + Gemini 2.5 Flash invariant miner
│   ├── sandbox_runner.py   # Timeout-guarded Python subprocess dual-runner
│   └── diff_engine.py      # Bijective noise normalizer, root-cause collapse, SHA-256 receipt
├── static/
│   └── index.html          # Dark-mode Tailwind + Vanilla JS developer dashboard
├── Dockerfile              # Single-stage python:3.11-slim non-root container
├── requirements.txt
└── README.md
```

---

## Local Setup

1. **Create a Python 3.11 virtual environment and install dependencies:**
   ```bash
   python3.11 -m venv .venv
   source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Configure your Gemini API key:**
   ```bash
   export GEMINI_API_KEY="your-gemini-api-key"
   # Windows PowerShell: $env:GEMINI_API_KEY="your-gemini-api-key"
   ```

3. **Start the server:**
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
   ```

4. **Open the dashboard:**
   Navigate to `http://localhost:8080`.

---

## Deploy to Google Cloud Run

BehavLock is designed for Cloud Run's gVisor sandbox and `/tmp` constraints (no Docker-in-Docker, no external databases):

```bash
# 1. Set project & region
export PROJECT_ID="your-gcp-project-id"
export REGION="asia-south1"

# 2. Build and deploy directly from source
gcloud run deploy behavlock \
  --source . \
  --project "$PROJECT_ID" \
  --region "$REGION" \
  --platform managed \
  --allow-unauthenticated \
  --port 8080 \
  --memory 1Gi \
  --cpu 1 \
  --set-env-vars "GEMINI_API_KEY=${GEMINI_API_KEY}"
```

Or build with Docker locally and push to Artifact Registry:

```bash
docker build -t gcr.io/${PROJECT_ID}/behavlock:latest .
docker push gcr.io/${PROJECT_ID}/behavlock:latest
gcloud run deploy behavlock \
  --image gcr.io/${PROJECT_ID}/behavlock:latest \
  --region "$REGION" \
  --allow-unauthenticated \
  --set-env-vars "GEMINI_API_KEY=${GEMINI_API_KEY}"
```
