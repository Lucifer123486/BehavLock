"""Pre-loaded Indian enterprise migration fixtures for BehavLock.

Each fixture provides:
- Legacy Python implementation (source of truth)
- AI-migrated Python implementation (with realistic subtle regressions)
- Verified fixed Python implementation (100% behaviorally equivalent)
- Naive AI-generated unit tests (5 happy-path tests that pass 5/5 False Green)
- Sample execution traces (input/output pairs for Gemini invariant mining)
- Baseline AST/deterministic fallback metadata when offline
"""

from __future__ import annotations

from typing import Any, Dict, List


FIXTURES: Dict[str, Dict[str, Any]] = {
    "gst_billing": {
        "id": "gst_billing",
        "title": "Indian B2B GST & Tiered Discount Billing Engine",
        "short_title": "1. B2B GST & Discount Engine",
        "domain": "FinTech / ERP Billing",
        "description": (
            "Migrates integer-paise half-up GST calculation (12% <= ₹1,000.00, "
            "18% > ₹1,000.00) with tiered volume discounts and strict quantity validation."
        ),
        "entrypoint_legacy": "calculate_invoice_legacy",
        "entrypoint_migrated": "calculate_invoice_migrated",
        "legacy_code": '''import datetime
import uuid
from decimal import Decimal, ROUND_HALF_UP


def calculate_invoice_legacy(qty: int, unit_price: float, discount_pct: float = 0.0) -> dict:
    """Legacy B2B invoice engine using integer-paise HALF_UP arithmetic."""
    if qty is None or qty <= 0:
        raise ValueError("Invalid quantity")
    if unit_price is None or unit_price < 0:
        raise ValueError("Invalid unit price")
    if discount_pct < 0 or discount_pct > 100:
        raise ValueError("Invalid discount percentage")

    # Convert unit_price to exact integer paise with HALF_UP rounding
    unit_paise = int(
        (Decimal(str(unit_price)) * Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    gross_paise = qty * unit_paise

    # Tiered B2B volume discount: minimum 5% discount when qty >= 10
    effective_discount_pct = max(Decimal(str(discount_pct)), Decimal("5")) if qty >= 10 else Decimal(str(discount_pct))
    discount_paise = int(
        (Decimal(gross_paise) * effective_discount_pct / Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    subtotal_paise = gross_paise - discount_paise

    # GST slab: 12% up to and including ₹1,000.00 (100000 paise); 18% strictly above
    gst_rate = 12 if subtotal_paise <= 100000 else 18
    gst_paise = int(
        (Decimal(subtotal_paise) * Decimal(gst_rate) / Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    total_paise = subtotal_paise + gst_paise

    return {
        "invoice_uuid": str(uuid.uuid4()),
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "qty": int(qty),
        "gross_amount": float(Decimal(gross_paise) / Decimal("100")),
        "discount_amount": float(Decimal(discount_paise) / Decimal("100")),
        "subtotal": float(Decimal(subtotal_paise) / Decimal("100")),
        "gst_rate_pct": gst_rate,
        "gst_amount": float(Decimal(gst_paise) / Decimal("100")),
        "total": float(Decimal(total_paise) / Decimal("100")),
        "status": "OK",
    }
''',
        "migrated_code": '''import datetime
import uuid


def calculate_invoice_migrated(qty: int, unit_price: float, discount_pct: float = 0.0) -> dict:
    """AI-migrated modern billing function (contains 3 subtle regressions)."""
    try:
        if qty is None or qty <= 0:
            raise ValueError("Invalid quantity")
        if unit_price is None or unit_price < 0:
            raise ValueError("Invalid unit price")
        if discount_pct < 0 or discount_pct > 100:
            raise ValueError("Invalid discount percentage")

        gross_amount = round(qty * unit_price, 2)
        effective_discount = max(discount_pct, 5.0) if qty >= 10 else float(discount_pct)
        discount_amount = round(gross_amount * (effective_discount / 100.0), 2)
        subtotal = round(gross_amount - discount_amount, 2)

        # Bug 2: Uses >= 1000.00 instead of > 1000.00 for 18% GST slab boundary
        gst_rate = 18 if subtotal >= 1000.00 else 12
        # Bug 1: Float rupee rounding (banker's round + IEEE-754 drift)
        gst_amount = round(subtotal * (gst_rate / 100.0), 2)
        total = round(subtotal + gst_amount, 2)

        return {
            "invoice_uuid": str(uuid.uuid4()),
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "qty": int(qty),
            "gross_amount": gross_amount,
            "discount_amount": discount_amount,
            "subtotal": subtotal,
            "gst_rate_pct": gst_rate,
            "gst_amount": gst_amount,
            "total": total,
            "status": "OK",
        }
    except Exception:
        # Bug 3: Broad try/except swallows invalid inputs instead of raising ValueError
        return {"total": 0.0, "status": "ok"}
''',
        "fixed_code": '''import datetime
import uuid
from decimal import Decimal, ROUND_HALF_UP


def calculate_invoice_migrated(qty: int, unit_price: float, discount_pct: float = 0.0) -> dict:
    """Verified behavioral-equivalent refactor using exact Decimal paise math."""
    if qty is None or qty <= 0:
        raise ValueError("Invalid quantity")
    if unit_price is None or unit_price < 0:
        raise ValueError("Invalid unit price")
    if discount_pct < 0 or discount_pct > 100:
        raise ValueError("Invalid discount percentage")

    def _to_paise(val: Decimal) -> int:
        return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    unit_paise = _to_paise(Decimal(str(unit_price)) * Decimal("100"))
    gross_paise = int(qty) * unit_paise

    disc_rate = max(Decimal(str(discount_pct)), Decimal("5")) if qty >= 10 else Decimal(str(discount_pct))
    discount_paise = _to_paise(Decimal(gross_paise) * disc_rate / Decimal("100"))
    subtotal_paise = gross_paise - discount_paise

    gst_rate = 12 if subtotal_paise <= 100000 else 18
    gst_paise = _to_paise(Decimal(subtotal_paise) * Decimal(gst_rate) / Decimal("100"))
    total_paise = subtotal_paise + gst_paise

    return {
        "invoice_uuid": str(uuid.uuid4()),
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "qty": int(qty),
        "gross_amount": float(Decimal(gross_paise) / Decimal("100")),
        "discount_amount": float(Decimal(discount_paise) / Decimal("100")),
        "subtotal": float(Decimal(subtotal_paise) / Decimal("100")),
        "gst_rate_pct": gst_rate,
        "gst_amount": float(Decimal(gst_paise) / Decimal("100")),
        "total": float(Decimal(total_paise) / Decimal("100")),
        "status": "OK",
    }
''',
        "sample_traces": [
            {
                "input": {"qty": 2, "unit_price": 200.0, "discount_pct": 0.0},
                "expected_legacy_output": {
                    "qty": 2,
                    "gross_amount": 400.0,
                    "discount_amount": 0.0,
                    "subtotal": 400.0,
                    "gst_rate_pct": 12,
                    "gst_amount": 48.0,
                    "total": 448.0,
                    "status": "OK",
                },
            },
            {
                "input": {"qty": 10, "unit_price": 500.0, "discount_pct": 0.0},
                "expected_legacy_output": {
                    "qty": 10,
                    "gross_amount": 5000.0,
                    "discount_amount": 250.0,
                    "subtotal": 4750.0,
                    "gst_rate_pct": 18,
                    "gst_amount": 855.0,
                    "total": 5605.0,
                    "status": "OK",
                },
            },
            {
                "input": {"qty": 1, "unit_price": 1000.0, "discount_pct": 0.0},
                "expected_legacy_output": {
                    "qty": 1,
                    "gross_amount": 1000.0,
                    "discount_amount": 0.0,
                    "subtotal": 1000.0,
                    "gst_rate_pct": 12,
                    "gst_amount": 120.0,
                    "total": 1120.0,
                    "status": "OK",
                },
            },
        ],
        "ai_unit_tests": '''def test_small_order_standard_gst(fn):
    res = fn(qty=2, unit_price=200.0)
    assert res["subtotal"] == 400.0
    assert res["gst_rate_pct"] == 12
    assert res["total"] == 448.0


def test_bulk_order_volume_discount_and_18_gst(fn):
    res = fn(qty=10, unit_price=500.0)
    assert res["discount_amount"] == 250.0
    assert res["subtotal"] == 4750.0
    assert res["gst_rate_pct"] == 18
    assert res["total"] == 5605.0


def test_explicit_discount_lower_slab(fn):
    res = fn(qty=4, unit_price=150.0, discount_pct=10.0)
    assert res["subtotal"] == 540.0
    assert res["gst_rate_pct"] == 12
    assert res["total"] == 604.8


def test_large_order_high_value(fn):
    res = fn(qty=20, unit_price=250.0, discount_pct=10.0)
    assert res["subtotal"] == 4500.0
    assert res["gst_rate_pct"] == 18
    assert res["total"] == 5310.0


def test_zero_price_promo_item(fn):
    res = fn(qty=1, unit_price=0.0)
    assert res["subtotal"] == 0.0
    assert res["total"] == 0.0
    assert res["status"] == "OK"
''',
        "volatile_fields_hint": ["invoice_uuid", "generated_at"],
    },
    "tds_ledger": {
        "id": "tds_ledger",
        "title": "TDS (Tax Deducted at Source) Threshold & PAN-Validation Ledger",
        "short_title": "2. TDS Threshold & PAN Ledger",
        "domain": "Tax Compliance / Payroll",
        "description": (
            "Section 194J / 206AA TDS calculator: ₹30,000.00 threshold, 10% for valid PAN, "
            "20% penalty fallback when PAN is None/empty/invalid, and HALF_UP paise rounding."
        ),
        "entrypoint_legacy": "compute_tds_legacy",
        "entrypoint_migrated": "compute_tds_migrated",
        "legacy_code": '''import datetime
import re
import uuid
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def compute_tds_legacy(amount: float, pan: Optional[str] = None, section: str = "194J") -> dict:
    """Legacy Indian Income Tax TDS deduction engine (194J + 206AA)."""
    if amount is None or amount <= 0:
        raise ValueError("Amount must be positive")

    amount_paise = int(
        (Decimal(str(amount)) * Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )

    normalized_pan = pan.strip().upper() if isinstance(pan, str) else ""
    valid_pan = bool(PAN_REGEX.match(normalized_pan))

    # Threshold: strictly > ₹30,000.00 (3000000 paise) for 194J
    threshold_paise = 3000000 if section == "194J" else 1000000
    if amount_paise <= threshold_paise:
        tds_rate = 0
        tds_paise = 0
    else:
        # Section 206AA: 20% higher TDS if PAN is missing or invalid
        tds_rate = 10 if valid_pan else 20
        tds_paise = int(
            (Decimal(amount_paise) * Decimal(tds_rate) / Decimal("100")).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )

    net_paise = amount_paise - tds_paise

    return {
        "ledger_tx_id": str(uuid.uuid4()),
        "computed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "section": section,
        "pan_valid": valid_pan,
        "tds_rate_pct": tds_rate,
        "gross_amount": float(Decimal(amount_paise) / Decimal("100")),
        "tds_amount": float(Decimal(tds_paise) / Decimal("100")),
        "net_payable": float(Decimal(net_paise) / Decimal("100")),
    }
''',
        "migrated_code": '''import datetime
import re
import uuid
from typing import Optional

PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def compute_tds_migrated(amount: float, pan: Optional[str] = None, section: str = "194J") -> dict:
    """AI-migrated TDS engine (drops None/empty PAN 206AA fallback & misrounds TDS)."""
    if amount is None or amount <= 0:
        raise ValueError("Amount must be positive")

    # Bug 1: Crashes on pan=None (AttributeError) and fails to enforce 20% for empty PAN
    normalized_pan = pan.strip().upper()
    valid_pan = bool(PAN_REGEX.match(normalized_pan))

    threshold = 30000.0 if section == "194J" else 10000.0
    if amount <= threshold:
        tds_rate = 0
        tds_amount = 0.0
    else:
        # Bug 2: Drops 20% Section 206AA fallback when PAN is empty/invalid
        tds_rate = 10
        # Bug 3: Uses standard float round(val, 2) causing banker's rounding drift
        tds_amount = round(amount * (tds_rate / 100.0), 2)

    net_payable = round(amount - tds_amount, 2)

    return {
        "ledger_tx_id": str(uuid.uuid4()),
        "computed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "section": section,
        "pan_valid": valid_pan,
        "tds_rate_pct": tds_rate,
        "gross_amount": round(float(amount), 2),
        "tds_amount": tds_amount,
        "net_payable": net_payable,
    }
''',
        "fixed_code": '''import datetime
import re
import uuid
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def compute_tds_migrated(amount: float, pan: Optional[str] = None, section: str = "194J") -> dict:
    """Verified behavioral-equivalent TDS engine with 206AA fallback and HALF_UP math."""
    if amount is None or amount <= 0:
        raise ValueError("Amount must be positive")

    amount_paise = int(
        (Decimal(str(amount)) * Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )

    normalized_pan = pan.strip().upper() if isinstance(pan, str) else ""
    valid_pan = bool(PAN_REGEX.match(normalized_pan))

    threshold_paise = 3000000 if section == "194J" else 1000000
    if amount_paise <= threshold_paise:
        tds_rate = 0
        tds_paise = 0
    else:
        tds_rate = 10 if valid_pan else 20
        tds_paise = int(
            (Decimal(amount_paise) * Decimal(tds_rate) / Decimal("100")).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )

    net_paise = amount_paise - tds_paise

    return {
        "ledger_tx_id": str(uuid.uuid4()),
        "computed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "section": section,
        "pan_valid": valid_pan,
        "tds_rate_pct": tds_rate,
        "gross_amount": float(Decimal(amount_paise) / Decimal("100")),
        "tds_amount": float(Decimal(tds_paise) / Decimal("100")),
        "net_payable": float(Decimal(net_paise) / Decimal("100")),
    }
''',
        "sample_traces": [
            {
                "input": {"amount": 50000.0, "pan": "ABCDE1234F", "section": "194J"},
                "expected_legacy_output": {
                    "section": "194J",
                    "pan_valid": True,
                    "tds_rate_pct": 10,
                    "gross_amount": 50000.0,
                    "tds_amount": 5000.0,
                    "net_payable": 45000.0,
                },
            },
            {
                "input": {"amount": 25000.0, "pan": "ABCDE1234F", "section": "194J"},
                "expected_legacy_output": {
                    "section": "194J",
                    "pan_valid": True,
                    "tds_rate_pct": 0,
                    "gross_amount": 25000.0,
                    "tds_amount": 0.0,
                    "net_payable": 25000.0,
                },
            },
            {
                "input": {"amount": 40000.0, "pan": None, "section": "194J"},
                "expected_legacy_output": {
                    "section": "194J",
                    "pan_valid": False,
                    "tds_rate_pct": 20,
                    "gross_amount": 40000.0,
                    "tds_amount": 8000.0,
                    "net_payable": 32000.0,
                },
            },
        ],
        "ai_unit_tests": '''def test_valid_pan_above_threshold_194j(fn):
    res = fn(amount=50000.0, pan="ABCDE1234F", section="194J")
    assert res["tds_rate_pct"] == 10
    assert res["tds_amount"] == 5000.0
    assert res["net_payable"] == 45000.0


def test_below_threshold_zero_tds(fn):
    res = fn(amount=25000.0, pan="XYZPQ9876K", section="194J")
    assert res["tds_rate_pct"] == 0
    assert res["tds_amount"] == 0.0
    assert res["net_payable"] == 25000.0


def test_other_section_standard_pan(fn):
    res = fn(amount=20000.0, pan="LMNOP5432Q", section="194C")
    assert res["tds_rate_pct"] == 10
    assert res["tds_amount"] == 2000.0


def test_lowercase_pan_trimmed(fn):
    res = fn(amount=60000.0, pan=" abcde1234f ")
    assert res["pan_valid"] is True
    assert res["tds_amount"] == 6000.0


def test_round_lakh_payout(fn):
    res = fn(amount=100000.0, pan="PQRST1111Z")
    assert res["tds_amount"] == 10000.0
    assert res["net_payable"] == 90000.0
''',
        "volatile_fields_hint": ["ledger_tx_id", "computed_at"],
    },
    "upi_settlement": {
        "id": "upi_settlement",
        "title": "UPI / NEFT Settlement Fee & Cut-off Window Calculator",
        "short_title": "3. UPI / NEFT Settlement Engine",
        "domain": "Payments / Banking Rails",
        "description": (
            "Calculates UPI/NEFT merchant settlement fees + 18% GST and T+0 vs T+1 "
            "settlement windows across the 18:00 IST NEFT cut-off boundary."
        ),
        "entrypoint_legacy": "calculate_settlement_legacy",
        "entrypoint_migrated": "calculate_settlement_migrated",
        "legacy_code": '''import datetime
import uuid
from decimal import Decimal, ROUND_HALF_UP


def calculate_settlement_legacy(amount: float, channel: str = "UPI", hour_ist: int = 14) -> dict:
    """Legacy NPCI / RBI settlement fee and cut-off calculator."""
    if amount is None or amount <= 0:
        raise ValueError("Invalid settlement amount")
    if hour_ist is None or hour_ist < 0 or hour_ist > 23:
        raise ValueError("Invalid IST hour")

    channel_norm = (channel or "").strip().upper()
    if channel_norm not in ("UPI", "NEFT"):
        raise ValueError("Unsupported channel")

    amount_paise = int(
        (Decimal(str(amount)) * Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )

    if channel_norm == "UPI":
        base_fee_paise = 0 if amount_paise <= 200000 else 500
        settlement_window = "T+0"
    else:
        if amount_paise <= 1000000:
            base_fee_paise = 250
        elif amount_paise <= 10000000:
            base_fee_paise = 500
        else:
            base_fee_paise = 1500
        # RBI cut-off: strictly before 18:00 IST is T+0; >= 18 is T+1
        settlement_window = "T+0" if hour_ist < 18 else "T+1"

    gst_paise = int(
        (Decimal(base_fee_paise) * Decimal("18") / Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    total_fee_paise = base_fee_paise + gst_paise
    net_paise = amount_paise - total_fee_paise

    return {
        "settlement_ref": str(uuid.uuid4()),
        "queued_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "channel": channel_norm,
        "settlement_window": settlement_window,
        "gross_amount": float(Decimal(amount_paise) / Decimal("100")),
        "fee_amount": float(Decimal(total_fee_paise) / Decimal("100")),
        "net_amount": float(Decimal(net_paise) / Decimal("100")),
        "status": "QUEUED",
    }
''',
        "migrated_code": '''import datetime
import uuid


def calculate_settlement_migrated(amount: float, channel: str = "UPI", hour_ist: int = 14) -> dict:
    """AI-migrated settlement calculator (off-by-one cut-off & swallowed zero check)."""
    # Bug 1: Swallows <= 0 amount validation instead of raising ValueError
    if amount is None or amount <= 0:
        return {"net_amount": 0.0, "fee_amount": 0.0, "status": "SKIPPED"}
    if hour_ist is None or hour_ist < 0 or hour_ist > 23:
        raise ValueError("Invalid IST hour")

    channel_norm = (channel or "").strip().upper()
    if channel_norm not in ("UPI", "NEFT"):
        raise ValueError("Unsupported channel")

    if channel_norm == "UPI":
        # Bug 2: Uses >= 2000.0 instead of > 2000.0 for UPI merchant fee slab
        base_fee = 5.0 if amount >= 2000.0 else 0.0
        settlement_window = "T+0"
    else:
        if amount <= 10000.0:
            base_fee = 2.5
        elif amount <= 100000.0:
            base_fee = 5.0
        else:
            base_fee = 15.0
        # Bug 3: Off-by-one hour boundary (<= 18 instead of < 18)
        settlement_window = "T+0" if hour_ist <= 18 else "T+1"

    total_fee = round(base_fee * 1.18, 2)
    net_amount = round(amount - total_fee, 2)

    return {
        "settlement_ref": str(uuid.uuid4()),
        "queued_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "channel": channel_norm,
        "settlement_window": settlement_window,
        "gross_amount": round(float(amount), 2),
        "fee_amount": total_fee,
        "net_amount": net_amount,
        "status": "QUEUED",
    }
''',
        "fixed_code": '''import datetime
import uuid
from decimal import Decimal, ROUND_HALF_UP


def calculate_settlement_migrated(amount: float, channel: str = "UPI", hour_ist: int = 14) -> dict:
    """Verified behavioral-equivalent settlement fee and cut-off calculator."""
    if amount is None or amount <= 0:
        raise ValueError("Invalid settlement amount")
    if hour_ist is None or hour_ist < 0 or hour_ist > 23:
        raise ValueError("Invalid IST hour")

    channel_norm = (channel or "").strip().upper()
    if channel_norm not in ("UPI", "NEFT"):
        raise ValueError("Unsupported channel")

    amount_paise = int(
        (Decimal(str(amount)) * Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )

    if channel_norm == "UPI":
        base_fee_paise = 0 if amount_paise <= 200000 else 500
        settlement_window = "T+0"
    else:
        if amount_paise <= 1000000:
            base_fee_paise = 250
        elif amount_paise <= 10000000:
            base_fee_paise = 500
        else:
            base_fee_paise = 1500
        settlement_window = "T+0" if hour_ist < 18 else "T+1"

    gst_paise = int(
        (Decimal(base_fee_paise) * Decimal("18") / Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    total_fee_paise = base_fee_paise + gst_paise
    net_paise = amount_paise - total_fee_paise

    return {
        "settlement_ref": str(uuid.uuid4()),
        "queued_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "channel": channel_norm,
        "settlement_window": settlement_window,
        "gross_amount": float(Decimal(amount_paise) / Decimal("100")),
        "fee_amount": float(Decimal(total_fee_paise) / Decimal("100")),
        "net_amount": float(Decimal(net_paise) / Decimal("100")),
        "status": "QUEUED",
    }
''',
        "sample_traces": [
            {
                "input": {"amount": 1500.0, "channel": "UPI", "hour_ist": 10},
                "expected_legacy_output": {
                    "channel": "UPI",
                    "settlement_window": "T+0",
                    "gross_amount": 1500.0,
                    "fee_amount": 0.0,
                    "net_amount": 1500.0,
                    "status": "QUEUED",
                },
            },
            {
                "input": {"amount": 50000.0, "channel": "NEFT", "hour_ist": 14},
                "expected_legacy_output": {
                    "channel": "NEFT",
                    "settlement_window": "T+0",
                    "gross_amount": 50000.0,
                    "fee_amount": 5.9,
                    "net_amount": 49994.1,
                    "status": "QUEUED",
                },
            },
            {
                "input": {"amount": 150000.0, "channel": "NEFT", "hour_ist": 20},
                "expected_legacy_output": {
                    "channel": "NEFT",
                    "settlement_window": "T+1",
                    "gross_amount": 150000.0,
                    "fee_amount": 17.7,
                    "net_amount": 149982.3,
                    "status": "QUEUED",
                },
            },
        ],
        "ai_unit_tests": '''def test_upi_small_payment_zero_fee(fn):
    res = fn(amount=1500.0, channel="UPI", hour_ist=10)
    assert res["fee_amount"] == 0.0
    assert res["settlement_window"] == "T+0"
    assert res["net_amount"] == 1500.0


def test_upi_high_value_fee_with_gst(fn):
    res = fn(amount=5000.0, channel="UPI", hour_ist=22)
    assert res["fee_amount"] == 5.9
    assert res["net_amount"] == 4994.1


def test_neft_mid_slab_same_day(fn):
    res = fn(amount=50000.0, channel="NEFT", hour_ist=14)
    assert res["fee_amount"] == 5.9
    assert res["settlement_window"] == "T+0"


def test_neft_high_slab_after_hours(fn):
    res = fn(amount=150000.0, channel="NEFT", hour_ist=20)
    assert res["fee_amount"] == 17.7
    assert res["settlement_window"] == "T+1"


def test_neft_small_slab_morning(fn):
    res = fn(amount=5000.0, channel="NEFT", hour_ist=9)
    assert res["fee_amount"] == 2.95
    assert res["settlement_window"] == "T+0"
''',
        "volatile_fields_hint": ["settlement_ref", "queued_at"],
    },
}


def list_fixtures() -> List[Dict[str, Any]]:
    """Return ordered list of fixture summaries and payloads."""
    ordered_keys = ["gst_billing", "tds_ledger", "upi_settlement"]
    return [FIXTURES[k] for k in ordered_keys if k in FIXTURES]


def get_fixture(fixture_id: str) -> Dict[str, Any] | None:
    """Return a single fixture by ID."""
    return FIXTURES.get(fixture_id)
