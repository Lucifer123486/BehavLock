"""AST analyzer + Gemini 2.5 Flash Business Invariant Miner for BehavLock."""

from __future__ import annotations

import ast
import json
import os
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

try:
    from google import genai
    from google.genai import types
except ImportError:  # Allows non-Gemini endpoints/tests to run if SDK isn't installed
    genai = None  # type: ignore[assignment]
    types = None  # type: ignore[assignment]


class GeminiConfigError(RuntimeError):
    """Raised when GEMINI_API_KEY or google-genai SDK is unavailable."""


class GeminiApiError(RuntimeError):
    """Raised when Gemini API returns an error or rate-limit response."""


# --- Strict Pydantic Schemas for Gemini Structured JSON Output ---


class InvariantItem(BaseModel):
    id: str = Field(..., description="Short unique invariant ID like INV-01")
    category: str = Field(
        ...,
        description="Category such as BOUNDARY_SLAB, ROUNDING_PRECISION, INPUT_VALIDATION, NULL_FALLBACK, or CUTOFF_WINDOW",
    )
    rule_description: str = Field(
        ..., description="Clear business rule extracted from legacy code and traces"
    )
    boundary_expressions: List[str] = Field(
        default_factory=list,
        description="Exact boolean/numeric boundary conditions e.g. 'subtotal_paise <= 100000'",
    )
    expected_exception_rules: List[str] = Field(
        default_factory=list,
        description="Input conditions that must raise specific exceptions e.g. 'qty <= 0 -> ValueError'",
    )


class GeminiAdversarialInput(BaseModel):
    args_json: str = Field(
        ...,
        description="JSON object string mapping parameter names to concrete test values, e.g. '{\"qty\": 1, \"unit_price\": 1000.0, \"discount_pct\": 0.0}'",
    )
    rationale: str = Field(..., description="Why this payload tests a boundary or edge case")
    target_invariant_id: str = Field(..., description="Invariant ID this input targets, e.g. INV-01")


class GeminiMineSchema(BaseModel):
    invariants: List[InvariantItem]
    volatile_fields: List[str] = Field(
        default_factory=list,
        description="Non-deterministic output keys such as UUIDs or timestamps",
    )
    adversarial_test_inputs: List[GeminiAdversarialInput]


# --- Python AST Metadata Extraction ---


def extract_ast_metadata(source_code: str) -> Dict[str, Any]:
    """Parse legacy Python source code using AST to extract signature, constants, branches, and raises."""
    tree = ast.parse(source_code)

    functions: List[Dict[str, Any]] = []
    raised_exceptions: List[Dict[str, str]] = []
    branch_conditions: List[str] = []
    numeric_constants: List[float] = []
    string_constants: List[str] = []
    volatile_calls: List[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            params: List[Dict[str, Any]] = []
            args = node.args
            num_defaults = len(args.defaults)
            default_offset = len(args.args) - num_defaults
            for idx, arg in enumerate(args.args):
                annotation = ast.unparse(arg.annotation) if arg.annotation else "Any"
                default_val = None
                if idx >= default_offset:
                    try:
                        default_val = ast.literal_eval(args.defaults[idx - default_offset])
                    except Exception:
                        default_val = ast.unparse(args.defaults[idx - default_offset])
                params.append(
                    {
                        "name": arg.arg,
                        "type": annotation,
                        "has_default": idx >= default_offset,
                        "default": default_val,
                    }
                )
            functions.append(
                {
                    "name": node.name,
                    "params": params,
                    "return_type": ast.unparse(node.returns) if node.returns else "Any",
                }
            )
        elif isinstance(node, ast.Raise) and node.exc is not None:
            raised_exceptions.append({"expression": ast.unparse(node.exc)})
        elif isinstance(node, (ast.If, ast.IfExp)):
            branch_conditions.append(ast.unparse(node.test))
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                numeric_constants.append(float(node.value))
            elif isinstance(node.value, str) and len(node.value) <= 32:
                string_constants.append(node.value)
        elif isinstance(node, ast.Call):
            call_str = ast.unparse(node.func)
            if any(k in call_str.lower() for k in ("uuid", "now", "utcnow", "time", "random")):
                volatile_calls.append(call_str)

    # Deduplicate while preserving order
    unique_nums = list(dict.fromkeys(numeric_constants))
    unique_strs = list(dict.fromkeys(string_constants))

    return {
        "entrypoint": functions[0] if functions else None,
        "functions": functions,
        "raised_exceptions": raised_exceptions,
        "branch_conditions": list(dict.fromkeys(branch_conditions)),
        "numeric_constants": unique_nums,
        "string_constants": unique_strs,
        "volatile_calls": list(dict.fromkeys(volatile_calls)),
    }


def _dedupe_inputs(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deduplicate adversarial payloads by canonical JSON representation of args."""
    seen = set()
    out: List[Dict[str, Any]] = []
    for item in items:
        args = item.get("args")
        if not isinstance(args, dict):
            continue
        key = json.dumps(args, sort_keys=True, default=str)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def augment_adversarial_inputs(
    gemini_inputs: List[Dict[str, Any]],
    ast_meta: Dict[str, Any],
    sample_traces: List[Dict[str, Any]],
    max_cases: int = 42,
) -> List[Dict[str, Any]]:
    """Deterministically augment Gemini payloads with exact AST boundary perturbations.

    Generates a balanced adversarial corpus covering:
    - boundary - 0.01, boundary, boundary + 0.01 (and +/- 1 for integer boundaries)
    - branch/enum combinations (e.g., NEFT + hour_ist=18, UPI + amount=2000.0)
    - fractional rounding edge cases (HALF_UP vs float banker's rounding)
    - 0, -1, None, empty string, and whitespace probes
    """
    entrypoint = ast_meta.get("entrypoint") or {}
    params = entrypoint.get("params") or []
    base_args: Dict[str, Any] = {}

    if sample_traces:
        first_trace_in = sample_traces[0].get("input") or {}
        if isinstance(first_trace_in, dict):
            base_args.update(first_trace_in)

    for p in params:
        pname = p["name"]
        if pname not in base_args:
            if p.get("has_default"):
                base_args[pname] = p.get("default")
            elif "int" in str(p.get("type", "")).lower():
                base_args[pname] = 1
            elif "float" in str(p.get("type", "")).lower():
                base_args[pname] = 100.0
            else:
                base_args[pname] = ""

    # Collect clean enum/branch string constants (e.g. "UPI", "NEFT", "194J", "194C")
    enum_strings = [
        sc
        for sc in (ast_meta.get("string_constants") or [])
        if sc and sc.strip() and len(sc) <= 12 and sc.replace("_", "").isalnum()
        and sc not in ("OK", "QUEUED", "SKIPPED", "T+0", "T+1")
    ]

    # Identify candidate monetary/threshold boundaries from AST numeric constants
    raw_nums = ast_meta.get("numeric_constants") or []
    candidate_boundaries: List[float] = []
    for n in raw_nums:
        if n in (0, 1, 2, 100):
            continue
        # Prioritize rupee-scaled thresholds when paise constants (e.g. 100000, 200000, 3000000) appear
        if n >= 10000 and n % 100 == 0:
            candidate_boundaries.append(n / 100.0)
        else:
            candidate_boundaries.append(n)
    candidate_boundaries = list(dict.fromkeys(candidate_boundaries))

    trace_anchors: List[Dict[str, Any]] = []
    for idx, tr in enumerate(sample_traces):
        if isinstance(tr.get("input"), dict):
            trace_anchors.append(
                {
                    "args": dict(tr["input"]),
                    "rationale": f"Sample trace anchor #{idx + 1}",
                    "target_invariant_id": "TRACE",
                    "source": "trace",
                }
            )

    boundary_probes: List[Dict[str, Any]] = []
    rounding_probes: List[Dict[str, Any]] = []
    validation_probes: List[Dict[str, Any]] = []

    str_params = [p["name"] for p in params if "str" in str(p.get("type", "")).lower() or isinstance(base_args.get(p["name"]), str)]
    # Candidate branch contexts: base_args + variations per enum string constant
    contexts: List[Dict[str, Any]] = [dict(base_args)]
    for sp in str_params[:1]:
        for sc in enum_strings[:3]:
            ctx = dict(base_args)
            ctx[sp] = sc
            contexts.append(ctx)

    for p in params:
        pname = p["name"]
        ptype = str(p.get("type", "")).lower()
        is_int = ptype == "int" or pname in ("qty", "hour_ist", "count")
        is_str = "str" in ptype or isinstance(base_args.get(pname), str)

        # Zero, negative, and None probes
        for bad_val, label in ((0, "zero"), (-1, "negative"), (None, "null")):
            payload = dict(base_args)
            payload[pname] = bad_val
            validation_probes.append(
                {
                    "args": payload,
                    "rationale": f"AST perturbation: {pname}={label}",
                    "target_invariant_id": "INV-VAL",
                    "source": "ast_perturbation",
                }
            )

        if is_str:
            for str_val, label in (("", "empty string"), ("   ", "whitespace"), (None, "None")):
                payload = dict(base_args)
                payload[pname] = str_val
                validation_probes.append(
                    {
                        "args": payload,
                        "rationale": f"AST string guard probe: {pname}={label}",
                        "target_invariant_id": "INV-NULL",
                        "source": "ast_perturbation",
                    }
                )
        else:
            # Perturb around extracted boundaries across branch contexts
            for b in candidate_boundaries[:12]:
                if is_int and 0 <= b <= 50:
                    for ctx in contexts:
                        for delta_val in (int(b) - 1, int(b), int(b) + 1):
                            payload = dict(ctx)
                            payload[pname] = delta_val
                            boundary_probes.append(
                                {
                                    "args": payload,
                                    "rationale": f"AST integer boundary probe around {b}: {pname}={delta_val}",
                                    "target_invariant_id": "INV-BOUNDARY",
                                    "source": "ast_perturbation",
                                }
                            )
                elif not is_int and b >= 10:
                    for ctx in contexts[:2]:
                        for delta_val in (round(b - 0.01, 2), round(b, 2), round(b + 0.01, 2)):
                            payload = dict(ctx)
                            payload[pname] = delta_val
                            if "qty" in payload:
                                payload["qty"] = 1
                            boundary_probes.append(
                                {
                                    "args": payload,
                                    "rationale": f"AST slab boundary probe around {b}: {pname}={delta_val}",
                                    "target_invariant_id": "INV-BOUNDARY",
                                    "source": "ast_perturbation",
                                }
                            )

            # Fractional rounding drift probes for monetary params
            if not is_int and ("price" in pname or "amount" in pname):
                for frac_val, disc_override in (
                    (10.50, 5.0),
                    (100.25, 10.0),
                    (333.33, 0.0),
                    (30000.35, None),
                    (30001.25, None),
                ):
                    payload = dict(base_args)
                    payload[pname] = frac_val
                    if "qty" in payload:
                        payload["qty"] = 1
                    if "discount_pct" in payload and disc_override is not None:
                        payload["discount_pct"] = disc_override
                    rounding_probes.append(
                        {
                            "args": payload,
                            "rationale": f"HALF_UP vs float banker rounding probe ({pname}={frac_val})",
                            "target_invariant_id": "INV-ROUNDING",
                            "source": "ast_perturbation",
                        }
                    )

    # Interleave categories cleanly so truncation at max_cases preserves all probe types
    ordered = (
        list(gemini_inputs)
        + trace_anchors
        + rounding_probes
        + validation_probes[:8]
        + boundary_probes
        + validation_probes[8:]
    )
    deduped = _dedupe_inputs(ordered)
    return deduped[:max_cases]


def build_offline_baseline_invariants(
    legacy_code: str,
    sample_traces: List[Dict[str, Any]],
    volatile_fields_hint: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build deterministic AST-only baseline invariants + boundary corpus without calling Gemini."""
    ast_meta = extract_ast_metadata(legacy_code)
    invariants: List[Dict[str, Any]] = []

    if ast_meta["branch_conditions"]:
        invariants.append(
            {
                "id": "INV-BOUNDARY",
                "category": "BOUNDARY_SLAB",
                "rule_description": "Preserve exact legacy conditional slab and cut-off boundary inequalities.",
                "boundary_expressions": ast_meta["branch_conditions"][:6],
                "expected_exception_rules": [
                    ex["expression"] for ex in ast_meta["raised_exceptions"][:4]
                ],
            }
        )
    if ast_meta["raised_exceptions"]:
        invariants.append(
            {
                "id": "INV-VAL",
                "category": "INPUT_VALIDATION",
                "rule_description": "Invalid/zero/negative inputs must raise the same exception rather than silently returning fallback values.",
                "boundary_expressions": ast_meta["branch_conditions"][:3],
                "expected_exception_rules": [
                    ex["expression"] for ex in ast_meta["raised_exceptions"]
                ],
            }
        )
    invariants.append(
        {
            "id": "INV-ROUNDING",
            "category": "ROUNDING_PRECISION",
            "rule_description": "Preserve exact integer-paise ROUND_HALF_UP precision without float drift.",
            "boundary_expressions": ["Decimal.quantize(..., ROUND_HALF_UP)"],
            "expected_exception_rules": [],
        }
    )

    volatile_fields = list(volatile_fields_hint or [])
    if not volatile_fields:
        # Inspect AST dict literals for keys populated by uuid/now/time calls
        try:
            tree = ast.parse(legacy_code)
            for node in ast.walk(tree):
                if isinstance(node, ast.Dict):
                    for k_node, v_node in zip(node.keys, node.values):
                        if isinstance(k_node, ast.Constant) and isinstance(k_node.value, str):
                            v_src = ast.unparse(v_node).lower()
                            if any(tok in v_src for tok in ("uuid", ".now(", ".utcnow(", "time.time")):
                                if k_node.value not in volatile_fields:
                                    volatile_fields.append(k_node.value)
        except Exception:
            pass

        for tr in sample_traces:
            out = tr.get("expected_legacy_output") or {}
            for k in out:
                kl = k.lower()
                if kl.endswith(("_at", "_id", "_uuid", "_ref")) or any(
                    tok in kl for tok in ("uuid", "tx_id", "timestamp", "generated_at", "computed_at", "queued_at")
                ):
                    if k not in volatile_fields:
                        volatile_fields.append(k)

    adversarial_inputs = augment_adversarial_inputs([], ast_meta, sample_traces, max_cases=42)
    return {
        "ast_metadata": ast_meta,
        "invariants": invariants,
        "volatile_fields": volatile_fields,
        "adversarial_test_inputs": adversarial_inputs,
        "source": "ast_deterministic_baseline",
    }


def mine_invariants_with_gemini(
    legacy_code: str,
    sample_traces: List[Dict[str, Any]],
    migrated_code: Optional[str] = None,
) -> Dict[str, Any]:
    """Extract AST metadata and call Gemini 2.5 Flash with strict JSON schema."""
    if genai is None or types is None:
        raise GeminiConfigError(
            "The 'google-genai' package is not installed in this Python environment. "
            "Install requirements.txt or run inside the BehavLock Docker container."
        )

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise GeminiConfigError(
            "GEMINI_API_KEY environment variable is missing. Set GEMINI_API_KEY in .env or environment variables to mine invariants with Gemini 2.5 Flash."
        )

    ast_meta = extract_ast_metadata(legacy_code)
    entrypoint = ast_meta.get("entrypoint") or {}
    param_names = [p["name"] for p in (entrypoint.get("params") or [])]

    prompt = (
        "You are BehavLock's senior formal-verification & legacy-migration analyst.\n"
        "Analyze the legacy Python function, its AST metadata, and sample execution traces.\n"
        "Extract:\n"
        "1. Business invariants (exact boundary conditions, rounding rules, null/empty fallbacks, and exception rules).\n"
        "2. Volatile / non-deterministic output field names (such as UUIDs or ISO timestamps) that vary per execution.\n"
        "3. 25 to 32 concrete adversarial JSON test payloads (`args_json` string) specifically probing:\n"
        "   - exact slab boundaries (boundary - 0.01, boundary, boundary + 0.01)\n"
        "   - fractional rounding edge cases (like .05, .25, .33, .50, .55)\n"
        "   - zero, negative, None, and empty string inputs\n"
        "   - every branch/enum path.\n\n"
        f"IMPORTANT: Each `args_json` MUST be a valid JSON object using ONLY parameter names from: {param_names}.\n\n"
        f"### AST Metadata\n{json.dumps(ast_meta, indent=2)}\n\n"
        f"### Legacy Python Code\n```python\n{legacy_code}\n```\n\n"
        f"### Sample Execution Traces\n{json.dumps(sample_traces, indent=2)}\n"
    )

    candidate_models = []
    env_model = os.environ.get("GEMINI_MODEL", "").strip()
    if env_model:
        candidate_models.append(env_model)
    for m in ("gemini-2.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash-lite"):
        if m not in candidate_models:
            candidate_models.append(m)

    response = None
    used_model = candidate_models[0]
    last_exc: Optional[Exception] = None
    client = genai.Client(api_key=api_key)

    for model_name in candidate_models:
        try:
            used_model = model_name
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=GeminiMineSchema,
                    temperature=0.2,
                ),
            )
            last_exc = None
            break
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            if "404" in msg or "NOT_FOUND" in msg:
                continue
            if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
                raise GeminiApiError(
                    f"Gemini API rate-limited or quota exhausted (429): {msg}"
                ) from exc
            if "401" in msg or "403" in msg or "API_KEY_INVALID" in msg:
                raise GeminiApiError(
                    f"Gemini API authentication failed — verify GEMINI_API_KEY: {msg}"
                ) from exc
            raise GeminiApiError(f"Gemini API call failed: {msg}") from exc

    if last_exc is not None or response is None:
        raise GeminiApiError(f"Gemini API call failed across models {candidate_models}: {last_exc}")

    raw_text = (response.text or "").strip()
    if not raw_text:
        raise GeminiApiError("Gemini 2.5 Flash returned an empty response.")

    try:
        parsed = GeminiMineSchema.model_validate_json(raw_text)
    except Exception as exc:
        raise GeminiApiError(f"Failed to parse Gemini structured JSON output: {exc}") from exc

    gemini_inputs: List[Dict[str, Any]] = []
    for item in parsed.adversarial_test_inputs:
        try:
            args_obj = json.loads(item.args_json)
            if isinstance(args_obj, dict):
                # Keep only valid parameter keys if entrypoint params are known
                if param_names:
                    filtered = {k: v for k, v in args_obj.items() if k in param_names}
                else:
                    filtered = args_obj
                if filtered or not param_names:
                    gemini_inputs.append(
                        {
                            "args": filtered,
                            "rationale": item.rationale,
                            "target_invariant_id": item.target_invariant_id,
                            "source": "gemini",
                        }
                    )
        except Exception:
            continue

    augmented_inputs = augment_adversarial_inputs(
        gemini_inputs=gemini_inputs,
        ast_meta=ast_meta,
        sample_traces=sample_traces,
        max_cases=42,
    )

    return {
        "model": used_model,
        "ast_metadata": ast_meta,
        "invariants": [inv.model_dump() for inv in parsed.invariants],
        "volatile_fields": list(dict.fromkeys(parsed.volatile_fields)),
        "adversarial_test_inputs": augmented_inputs,
        "gemini_generated_count": len(gemini_inputs),
        "total_adversarial_count": len(augmented_inputs),
        "source": f"gemini_{used_model}",
    }
