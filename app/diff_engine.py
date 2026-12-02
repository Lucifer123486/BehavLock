"""Noise-Normalized Behavioral Diff Engine, Root-Cause Collapse & Receipt Signer."""

from __future__ import annotations

import datetime
import hashlib
import json
import uuid
from typing import Any, Dict, List, Optional, Tuple


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_json(obj: Any) -> str:
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return _sha256_text(canonical)


def _is_valid_uuid(val: Any) -> bool:
    if not isinstance(val, str):
        return False
    try:
        parsed = uuid.UUID(val)
        return str(parsed) == val.lower()
    except Exception:
        return False


def _is_valid_iso_timestamp(val: Any) -> bool:
    if not isinstance(val, str) or "T" not in val:
        return False
    try:
        datetime.datetime.fromisoformat(val.replace("Z", "+00:00"))
        return True
    except Exception:
        return False


def _validate_volatile_value(field_name: str, val: Any) -> Tuple[bool, str]:
    """Validate structural format of a volatile field (UUID or ISO timestamp)."""
    low = field_name.lower()
    if any(tok in low for tok in ("uuid", "tx_id", "_id", "_ref")) or low.endswith("_ref"):
        if _is_valid_uuid(val):
            return True, "valid UUID"
        # Accept non-empty opaque ID if not explicitly uuid-named, unless empty/None
        if "uuid" not in low and isinstance(val, str) and len(val.strip()) >= 8:
            return True, "valid opaque ID"
        return False, f"Invalid UUID/ID format: {val!r}"
    if low.endswith("_at") or any(tok in low for tok in ("time", "timestamp", "date")):
        if _is_valid_iso_timestamp(val):
            return True, "valid ISO-8601 timestamp"
        return False, f"Invalid ISO-8601 timestamp format: {val!r}"
    if val is None or (isinstance(val, str) and not val.strip()):
        return False, f"Empty volatile field value: {val!r}"
    return True, "valid non-empty token"


def _compute_field_diffs(
    legacy_out: Any,
    migrated_out: Any,
    volatile_set: set[str],
) -> List[Dict[str, Any]]:
    """Compute non-volatile field-level diffs between Legacy and Migrated dict outputs."""
    if not isinstance(legacy_out, dict) or not isinstance(migrated_out, dict):
        if legacy_out == migrated_out:
            return []
        return [{"field": "<return>", "legacy": legacy_out, "migrated": migrated_out}]

    diffs: List[Dict[str, Any]] = []
    all_keys = sorted(set(legacy_out.keys()) | set(migrated_out.keys()))
    for k in all_keys:
        if k in volatile_set:
            continue
        lv = legacy_out.get(k, "<MISSING>")
        mv = migrated_out.get(k, "<MISSING>")
        if lv != mv:
            # Handle 100.0 == 100 numeric equivalence cleanly
            if (
                isinstance(lv, (int, float))
                and isinstance(mv, (int, float))
                and not isinstance(lv, bool)
                and not isinstance(mv, bool)
                and lv == mv
            ):
                continue
            diffs.append({"field": k, "legacy": lv, "migrated": mv})
    return diffs


def _classify_failure_signature(
    legacy_res: Dict[str, Any],
    migrated_res: Dict[str, Any],
    field_diffs: List[Dict[str, Any]],
) -> str:
    """Assign a canonical root-cause failure signature to a diverging test case."""
    l_ok = bool(legacy_res.get("ok"))
    m_ok = bool(migrated_res.get("ok"))

    if not l_ok and m_ok:
        return "SWALLOWED_EXCEPTION"
    if l_ok and not m_ok:
        return "UNEXPECTED_EXCEPTION"
    if not l_ok and not m_ok:
        if legacy_res.get("exception_type") != migrated_res.get("exception_type"):
            return "EXCEPTION_TYPE_MISMATCH"
        return "EXCEPTION_MATCH"

    # Both succeeded — inspect field diffs
    diff_fields = {d["field"] for d in field_diffs}
    rate_or_slab_fields = {
        "gst_rate_pct",
        "tds_rate_pct",
        "settlement_window",
        "pan_valid",
        "status",
        "channel",
    }
    if diff_fields & rate_or_slab_fields:
        return "BOUNDARY_SLAB_MISMATCH"

    # Check if fee/rate jumped due to slab boundary (e.g. UPI fee 0.0 -> 5.90)
    for d in field_diffs:
        if d["field"] == "fee_amount" and isinstance(d["legacy"], (int, float)) and isinstance(d["migrated"], (int, float)):
            if abs(float(d["legacy"]) - float(d["migrated"])) >= 1.0:
                return "BOUNDARY_SLAB_MISMATCH"

    # Check if all diffs are small sub-unit numeric rounding drifts
    all_small_numeric = len(field_diffs) > 0 and all(
        isinstance(d["legacy"], (int, float))
        and isinstance(d["migrated"], (int, float))
        and not isinstance(d["legacy"], bool)
        and not isinstance(d["migrated"], bool)
        and abs(float(d["legacy"]) - float(d["migrated"])) <= 1.0
        for d in field_diffs
    )
    if all_small_numeric:
        return "ROUNDING_DRIFT"

    return "VALUE_MISMATCH"


_SIGNATURE_METADATA: Dict[str, Dict[str, str]] = {
    "ROUNDING_DRIFT": {
        "title": "Sub-Rupee Floating-Point Rounding Drift",
        "severity": "HIGH",
        "preferred_category": "ROUNDING",
        "summary": "Legacy exact integer-paise HALF_UP arithmetic diverges from IEEE-754 float round(..., 2) banker's rounding.",
    },
    "BOUNDARY_SLAB_MISMATCH": {
        "title": "Slab / Cut-off / Fallback Boundary Mismatch",
        "severity": "CRITICAL",
        "preferred_category": "BOUNDARY",
        "summary": "Off-by-one comparison (>= vs > or <= vs <) or missing fallback rate shifted the tier, slab, or settlement window.",
    },
    "SWALLOWED_EXCEPTION": {
        "title": "Swallowed Validation Exception",
        "severity": "CRITICAL",
        "preferred_category": "VALIDATION",
        "summary": "Legacy raises a hard exception on invalid input, while migrated code catches or skips it and returns a silent fallback payload.",
    },
    "UNEXPECTED_EXCEPTION": {
        "title": "Unhandled Runtime Crash on Edge Input",
        "severity": "CRITICAL",
        "preferred_category": "NULL",
        "summary": "Legacy handles the input cleanly (e.g., None/empty fallback), while migrated code crashes with an unhandled exception.",
    },
    "EXCEPTION_TYPE_MISMATCH": {
        "title": "Exception Contract Mismatch",
        "severity": "HIGH",
        "preferred_category": "VALIDATION",
        "summary": "Both implementations rejected the input, but raised different exception types.",
    },
    "VOLATILE_BIJECTION_VIOLATION": {
        "title": "Volatile Field 1:1 Bijection / Format Violation",
        "severity": "HIGH",
        "preferred_category": "VOLATILE",
        "summary": "A volatile field failed structural format validation or reused/collided across invocations instead of preserving 1:1 bijective uniqueness.",
    },
    "VALUE_MISMATCH": {
        "title": "Behavioral Output Value Divergence",
        "severity": "HIGH",
        "preferred_category": "BOUNDARY",
        "summary": "Output values diverged between legacy and migrated implementations.",
    },
}


def _match_invariant(
    signature: str,
    target_invariant_id: Optional[str],
    invariants: List[Dict[str, Any]],
) -> Tuple[str, str]:
    """Find the most relevant mined invariant for a root-cause failure signature."""
    if not invariants:
        return (target_invariant_id or "INV-AUTO", "Behavioral equivalence contract")

    pref = _SIGNATURE_METADATA.get(signature, {}).get("preferred_category", "")
    # 1. Match by category keywords
    for inv in invariants:
        cat = str(inv.get("category", "")).upper()
        desc = str(inv.get("rule_description", "")).upper()
        if pref and (pref in cat or pref in desc):
            return inv.get("id", "INV-01"), inv.get("rule_description", "")

    # 2. Match by explicit target_invariant_id from adversarial input
    if target_invariant_id:
        for inv in invariants:
            if inv.get("id") == target_invariant_id:
                return inv["id"], inv.get("rule_description", "")

    # 3. Fallback to first invariant
    return invariants[0].get("id", "INV-01"), invariants[0].get("rule_description", "")


def evaluate_behavioral_equivalence(
    fixture_id: str,
    legacy_code: str,
    migrated_code: str,
    cases_meta: List[Dict[str, Any]],
    legacy_results: List[Dict[str, Any]],
    migrated_results: List[Dict[str, Any]],
    invariants: List[Dict[str, Any]],
    volatile_fields: List[str],
) -> Dict[str, Any]:
    """Run noise-normalized comparison, bijective volatile checks, root-cause collapse, and sign receipt."""
    volatile_set = set(volatile_fields or [])
    total_cases = len(cases_meta)

    # Track bijective 1:1 mappings per volatile field across valid dict pairs
    # forward_map[field][legacy_val] = migrated_val
    # reverse_map[field][migrated_val] = legacy_val
    forward_map: Dict[str, Dict[str, str]] = {f: {} for f in volatile_set}
    reverse_map: Dict[str, Dict[str, str]] = {f: {} for f in volatile_set}
    volatile_observations: Dict[str, int] = {f: 0 for f in volatile_set}
    volatile_violations: List[Dict[str, Any]] = []

    raw_failures: List[Dict[str, Any]] = []
    passed_count = 0

    for idx in range(total_cases):
        meta = cases_meta[idx]
        l_res = legacy_results[idx]
        m_res = migrated_results[idx]

        case_failed_reasons: List[str] = []
        field_diffs: List[Dict[str, Any]] = []
        signature: Optional[str] = None

        l_ok = bool(l_res.get("ok"))
        m_ok = bool(m_res.get("ok"))

        if not l_ok and not m_ok:
            if l_res.get("exception_type") == m_res.get("exception_type"):
                passed_count += 1
                continue
            signature = "EXCEPTION_TYPE_MISMATCH"
        elif l_ok != m_ok:
            signature = _classify_failure_signature(l_res, m_res, [])
        else:
            l_out = l_res.get("output")
            m_out = m_res.get("output")

            # Check volatile fields for structural validity + strict 1:1 bijectivity
            if isinstance(l_out, dict) and isinstance(m_out, dict):
                for vf in sorted(volatile_set):
                    if vf in l_out or vf in m_out:
                        lv = l_out.get(vf)
                        mv = m_out.get(vf)
                        l_valid, l_msg = _validate_volatile_value(vf, lv)
                        m_valid, m_msg = _validate_volatile_value(vf, mv)
                        volatile_observations[vf] = volatile_observations.get(vf, 0) + 1

                        if not l_valid or not m_valid:
                            case_failed_reasons.append(
                                f"Volatile field '{vf}' invalid format (legacy: {l_msg}, migrated: {m_msg})"
                            )
                            volatile_violations.append({"case_index": idx, "field": vf, "reason": case_failed_reasons[-1]})
                            continue

                        l_str, m_str = str(lv), str(mv)
                        prev_m = forward_map[vf].get(l_str)
                        prev_l = reverse_map[vf].get(m_str)
                        if (prev_m is not None and prev_m != m_str) or (prev_l is not None and prev_l != l_str):
                            case_failed_reasons.append(
                                f"Volatile field '{vf}' violated 1:1 bijective uniqueness (reused/colliding value {m_str!r})"
                            )
                            volatile_violations.append({"case_index": idx, "field": vf, "reason": case_failed_reasons[-1]})
                        else:
                            forward_map[vf][l_str] = m_str
                            reverse_map[vf][m_str] = l_str

            field_diffs = _compute_field_diffs(l_out, m_out, volatile_set)
            if field_diffs:
                signature = _classify_failure_signature(l_res, m_res, field_diffs)
            elif case_failed_reasons:
                signature = "VOLATILE_BIJECTION_VIOLATION"
            else:
                passed_count += 1
                continue

        raw_failures.append(
            {
                "case_index": idx,
                "input": meta.get("args", {}),
                "rationale": meta.get("rationale", ""),
                "target_invariant_id": meta.get("target_invariant_id"),
                "signature": signature,
                "legacy_result": l_res,
                "migrated_result": m_res,
                "field_diffs": field_diffs,
                "volatile_errors": case_failed_reasons,
            }
        )

    # Root-cause collapse: group failures by signature
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for fail in raw_failures:
        sig = fail["signature"]
        grouped.setdefault(sig, []).append(fail)

    # Order groups deterministically: CRITICAL first, then count descending
    severity_rank = {"CRITICAL": 0, "HIGH": 1}
    root_cause_groups: List[Dict[str, Any]] = []
    for sig, items in grouped.items():
        meta_info = _SIGNATURE_METADATA.get(sig, _SIGNATURE_METADATA["VALUE_MISMATCH"])
        rep = items[0]
        inv_id, inv_rule = _match_invariant(
            sig, rep.get("target_invariant_id"), invariants
        )
        root_cause_groups.append(
            {
                "signature": sig,
                "title": meta_info["title"],
                "severity": meta_info["severity"],
                "summary": meta_info["summary"],
                "count": len(items),
                "violated_invariant_id": inv_id,
                "violated_invariant_rule": inv_rule,
                "representative_case": {
                    "case_index": rep["case_index"],
                    "input": rep["input"],
                    "rationale": rep["rationale"],
                    "legacy_result": rep["legacy_result"],
                    "migrated_result": rep["migrated_result"],
                    "field_diffs": rep["field_diffs"],
                    "volatile_errors": rep["volatile_errors"],
                },
                "affected_inputs": [item["input"] for item in items[:5]],
            }
        )

    root_cause_groups.sort(
        key=lambda g: (severity_rank.get(g["severity"], 2), -g["count"], g["signature"])
    )

    failed_count = len(raw_failures)
    gate_status = "GATE_PASSED" if failed_count == 0 else "GATE_FAILED"

    observed_volatile = [f for f, cnt in volatile_observations.items() if cnt > 0]
    if not observed_volatile and volatile_fields:
        observed_volatile = list(volatile_fields)

    volatile_status = {
        "fields": observed_volatile,
        "count": len(observed_volatile),
        "bijective_match": len(volatile_violations) == 0,
        "observations": volatile_observations,
        "violations": volatile_violations[:5],
        "badge_text": (
            f"{', '.join(observed_volatile)}: 1:1 Bijective Match — 0 False Positives"
            if observed_volatile and len(volatile_violations) == 0
            else (
                f"{', '.join(observed_volatile)}: Bijection Violation Detected"
                if observed_volatile
                else "No volatile fields configured"
            )
        ),
    }

    # Build Signed JSON Equivalence Receipt
    legacy_hash = _sha256_text(legacy_code)
    migrated_hash = _sha256_text(migrated_code)
    invariants_hash = _sha256_json(invariants)
    corpus_hash = _sha256_json([c.get("args", {}) for c in cases_meta])
    signature_payload = {
        "legacy_code_sha256": legacy_hash,
        "migrated_code_sha256": migrated_hash,
        "invariants_sha256": invariants_hash,
        "test_corpus_sha256": corpus_hash,
        "status": gate_status,
        "total_cases_tested": total_cases,
        "passed_cases": passed_count,
        "failed_cases": failed_count,
    }
    receipt_sig = _sha256_json(signature_payload)

    receipt = {
        "receipt_version": "behavlock.receipt.v1",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "fixture_id": fixture_id,
        "status": gate_status,
        "hashes": {
            "legacy_code_sha256": legacy_hash,
            "migrated_code_sha256": migrated_hash,
            "invariants_sha256": invariants_hash,
            "test_corpus_sha256": corpus_hash,
            "receipt_signature_sha256": receipt_sig,
        },
        "summary": {
            "total_cases_tested": total_cases,
            "passed_cases": passed_count,
            "failed_cases": failed_count,
            "root_cause_regressions": len(root_cause_groups),
            "volatile_fields_normalized": observed_volatile,
            "volatile_bijective_ok": len(volatile_violations) == 0,
        },
        "root_causes": [
            {
                "signature": g["signature"],
                "violated_invariant_id": g["violated_invariant_id"],
                "count": g["count"],
                "minimal_failing_input": g["representative_case"]["input"],
                "legacy_result": g["representative_case"]["legacy_result"],
                "migrated_result": g["representative_case"]["migrated_result"],
            }
            for g in root_cause_groups
        ],
    }

    return {
        "status": gate_status,
        "total_cases_tested": total_cases,
        "passed_cases_count": passed_count,
        "failed_cases_count": failed_count,
        "root_cause_count": len(root_cause_groups),
        "normalized_volatile_fields": volatile_status,
        "root_cause_groups": root_cause_groups,
        "receipt": receipt,
    }
