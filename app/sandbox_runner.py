"""Isolated, timeout-guarded Python worker subprocess runner for BehavLock.

Executes legacy code, migrated code, and AI unit tests inside fresh Python
subprocesses (`subprocess.run` with `timeout=3`), using stdin/stdout JSON and
zero temporary files so it runs cleanly inside Google Cloud Run's gVisor /
memory-capped `/tmp` environment.
"""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
import json
import os
import subprocess
import sys
from typing import Any, Dict, List, Optional


WORKER_TIMEOUT_SECONDS = 3


def detect_entrypoint_name(code: str, fallback: Optional[str] = None) -> str:
    """Detect the primary top-level function name from Python source code."""
    try:
        tree = ast.parse(code)
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                return node.name
    except SyntaxError:
        pass
    if fallback:
        return fallback
    raise ValueError("Could not detect a top-level function definition in source code.")


# Self-contained worker script executed via `python -c` with JSON payload on stdin.
_EVAL_WORKER_SCRIPT = r'''
import datetime
import json
import random
import sys
import traceback
import uuid

payload = json.loads(sys.stdin.read())
code = payload["code"]
entrypoint = payload["entrypoint"]
cases = payload["cases"]
base_seed = int(payload.get("seed", 20260115))
clock_offset_sec = int(payload.get("clock_offset_sec", 0))

_call_counter = {"n": 0}
_base_dt = datetime.datetime(2026, 1, 15, 10, 0, 0, tzinfo=datetime.timezone.utc) + datetime.timedelta(seconds=clock_offset_sec)


class _DeterministicDatetime(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        _call_counter["n"] += 1
        dt = _base_dt + datetime.timedelta(seconds=_call_counter["n"])
        if tz is None:
            return dt.replace(tzinfo=None)
        return dt.astimezone(tz)

    @classmethod
    def utcnow(cls):
        _call_counter["n"] += 1
        return (_base_dt + datetime.timedelta(seconds=_call_counter["n"])).replace(tzinfo=None)


_orig_datetime = datetime.datetime
datetime.datetime = _DeterministicDatetime

_rng = random.Random(base_seed)
random.seed(base_seed)


def _deterministic_uuid4():
    return uuid.UUID(int=_rng.getrandbits(128), version=4)


uuid.uuid4 = _deterministic_uuid4

namespace = {}
try:
    exec(compile(code, "<sandbox_target>", "exec"), namespace)
except Exception as exc:
    print(json.dumps({
        "fatal_error": f"{type(exc).__name__}: {exc}",
        "traceback": traceback.format_exc(),
        "results": []
    }))
    sys.exit(0)

fn = namespace.get(entrypoint)
if not callable(fn):
    print(json.dumps({
        "fatal_error": f"Function '{entrypoint}' not found in module.",
        "results": []
    }))
    sys.exit(0)

results = []
for idx, args in enumerate(cases):
    try:
        out = fn(**args)
        results.append({
            "case_index": idx,
            "ok": True,
            "output": out,
            "exception_type": None,
            "exception_message": None,
        })
    except Exception as exc:
        results.append({
            "case_index": idx,
            "ok": False,
            "output": None,
            "exception_type": type(exc).__name__,
            "exception_message": str(exc),
        })

print(json.dumps({"fatal_error": None, "results": results}, default=str))
'''


_AI_TEST_WORKER_SCRIPT = r'''
import json
import sys
import time
import traceback

payload = json.loads(sys.stdin.read())
migrated_code = payload["migrated_code"]
entrypoint = payload["entrypoint"]
tests_code = payload["tests_code"]

target_ns = {}
try:
    exec(compile(migrated_code, "<migrated_code>", "exec"), target_ns)
except Exception as exc:
    print(json.dumps({
        "fatal_error": f"Failed to load migrated code: {type(exc).__name__}: {exc}",
        "results": []
    }))
    sys.exit(0)

fn = target_ns.get(entrypoint)
if not callable(fn):
    print(json.dumps({
        "fatal_error": f"Function '{entrypoint}' not found in migrated code.",
        "results": []
    }))
    sys.exit(0)

test_ns = {}
try:
    exec(compile(tests_code, "<ai_unit_tests>", "exec"), test_ns)
except Exception as exc:
    print(json.dumps({
        "fatal_error": f"Failed to parse AI unit tests: {type(exc).__name__}: {exc}",
        "results": []
    }))
    sys.exit(0)

test_funcs = [
    (name, obj)
    for name, obj in test_ns.items()
    if name.startswith("test_") and callable(obj)
]

results = []
for name, test_fn in test_funcs:
    t0 = time.perf_counter()
    try:
        test_fn(fn)
        dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        results.append({
            "name": name,
            "status": "PASSED",
            "duration_ms": dur_ms,
            "error": None,
        })
    except AssertionError as exc:
        dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        results.append({
            "name": name,
            "status": "FAILED",
            "duration_ms": dur_ms,
            "error": f"AssertionError: {exc}" if str(exc) else "AssertionError",
        })
    except Exception as exc:
        dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        results.append({
            "name": name,
            "status": "ERROR",
            "duration_ms": dur_ms,
            "error": f"{type(exc).__name__}: {exc}",
        })

print(json.dumps({"fatal_error": None, "results": results}))
'''


def _minimal_env() -> Dict[str, str]:
    """Build a stripped environment for isolated worker subprocesses (never leaks GEMINI_API_KEY)."""
    keep_keys = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL")
    env = {k: v for k, v in os.environ.items() if k in keep_keys}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "0"
    return env


def _run_eval_subprocess(
    code: str,
    entrypoint: str,
    cases: List[Dict[str, Any]],
    seed: int,
    clock_offset_sec: int,
) -> Dict[str, Any]:
    """Run a batch of cases in a single isolated worker subprocess with timeout=3."""
    job = {
        "code": code,
        "entrypoint": entrypoint,
        "cases": cases,
        "seed": seed,
        "clock_offset_sec": clock_offset_sec,
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _EVAL_WORKER_SCRIPT],
            input=json.dumps(job),
            capture_output=True,
            text=True,
            timeout=WORKER_TIMEOUT_SECONDS,
            env=_minimal_env(),
        )
    except subprocess.TimeoutExpired:
        return {
            "fatal_error": f"Worker subprocess timed out after {WORKER_TIMEOUT_SECONDS}s.",
            "timed_out": True,
            "results": [],
        }

    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()
        return {
            "fatal_error": f"Worker subprocess exited with error: {err_msg}",
            "timed_out": False,
            "results": [],
        }

    try:
        data = json.loads(proc.stdout.strip())
        data["timed_out"] = False
        return data
    except json.JSONDecodeError as exc:
        return {
            "fatal_error": f"Malformed worker output: {exc}",
            "timed_out": False,
            "results": [],
        }


def run_cases_in_sandbox(
    code: str,
    entrypoint: str,
    cases: List[Dict[str, Any]],
    seed: int = 20260115,
    clock_offset_sec: int = 0,
) -> List[Dict[str, Any]]:
    """Execute test cases in isolated timeout-guarded subprocesses.

    Runs the batch in an isolated subprocess (timeout=3s). If the batch times out
    (e.g., due to one infinite-loop input), automatically isolates individual cases
    concurrently so valid cases still complete and only the offending case reports
    a timeout error.
    """
    if not cases:
        return []

    batch_res = _run_eval_subprocess(
        code=code,
        entrypoint=entrypoint,
        cases=cases,
        seed=seed,
        clock_offset_sec=clock_offset_sec,
    )
    if not batch_res.get("fatal_error"):
        return batch_res["results"]

    if not batch_res.get("timed_out"):
        raise RuntimeError(batch_res["fatal_error"])

    # Fallback: isolate each case in its own timeout=3s subprocess concurrently
    def _run_single(idx_and_args: tuple[int, Dict[str, Any]]) -> Dict[str, Any]:
        idx, args = idx_and_args
        single = _run_eval_subprocess(
            code=code,
            entrypoint=entrypoint,
            cases=[args],
            seed=seed + idx,
            clock_offset_sec=clock_offset_sec + idx * 10,
        )
        if single.get("fatal_error"):
            return {
                "case_index": idx,
                "ok": False,
                "output": None,
                "exception_type": "TimeoutError" if single.get("timed_out") else "SandboxError",
                "exception_message": single["fatal_error"],
            }
        res = single["results"][0]
        res["case_index"] = idx
        return res

    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(_run_single, enumerate(cases)))


def run_dual_sandbox(
    legacy_code: str,
    migrated_code: str,
    cases: List[Dict[str, Any]],
    legacy_entrypoint: Optional[str] = None,
    migrated_entrypoint: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute Legacy and Migrated functions concurrently in separate isolated subprocesses."""
    ep_legacy = detect_entrypoint_name(legacy_code, fallback=legacy_entrypoint)
    ep_migrated = detect_entrypoint_name(migrated_code, fallback=migrated_entrypoint)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_legacy = pool.submit(
            run_cases_in_sandbox,
            legacy_code,
            ep_legacy,
            cases,
            20260115,
            0,
        )
        fut_migrated = pool.submit(
            run_cases_in_sandbox,
            migrated_code,
            ep_migrated,
            cases,
            90260115,
            300,
        )
        legacy_results = fut_legacy.result()
        migrated_results = fut_migrated.result()

    return {
        "legacy_entrypoint": ep_legacy,
        "migrated_entrypoint": ep_migrated,
        "legacy_results": legacy_results,
        "migrated_results": migrated_results,
    }


def run_ai_unit_tests_in_sandbox(
    migrated_code: str,
    tests_code: str,
    migrated_entrypoint: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute AI-generated unit tests against migrated_code inside an isolated subprocess."""
    ep_migrated = detect_entrypoint_name(migrated_code, fallback=migrated_entrypoint)
    job = {
        "migrated_code": migrated_code,
        "entrypoint": ep_migrated,
        "tests_code": tests_code,
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _AI_TEST_WORKER_SCRIPT],
            input=json.dumps(job),
            capture_output=True,
            text=True,
            timeout=WORKER_TIMEOUT_SECONDS,
            env=_minimal_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"AI unit test runner timed out after {WORKER_TIMEOUT_SECONDS}s."
        ) from exc

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()
        raise RuntimeError(f"AI unit test worker failed: {err}")

    data = json.loads(proc.stdout.strip())
    if data.get("fatal_error"):
        raise ValueError(data["fatal_error"])

    results = data.get("results", [])
    passed = sum(1 for r in results if r["status"] == "PASSED")
    failed = len(results) - passed
    all_green = len(results) > 0 and failed == 0

    return {
        "entrypoint": ep_migrated,
        "total_count": len(results),
        "passed_count": passed,
        "failed_count": failed,
        "is_false_green": all_green,
        "verdict_label": (
            f"{passed}/{len(results)} PASSED (False Green)"
            if all_green
            else f"{passed}/{len(results)} PASSED ({failed} Failed)"
        ),
        "results": results,
    }
