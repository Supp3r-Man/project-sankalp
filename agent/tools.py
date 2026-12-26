"""Deterministic data lookups and policy checks. Exact facts come from here."""
import csv
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from langchain_core.tools import tool

import config

DATA = Path(__file__).resolve().parent.parent / "data"


def _clean(val: str) -> str:
    return (val or "").strip().upper()


def _parse_date(val: str) -> date | None:
    if not val or not val.strip():
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(val.strip(), fmt).date()
        except ValueError:
            continue
    return None


@lru_cache(maxsize=1)
def _batches() -> dict:
    with open(DATA / "sku_master.csv", newline="", encoding="utf-8") as f:
        skus = {_clean(r["sku_code"]): r for r in csv.DictReader(f)}
    with open(DATA / "batch_master.csv", newline="", encoding="utf-8") as f:
        out = {}
        for r in csv.DictReader(f):
            code = _clean(r["sku_code"])
            out[_clean(r["batch_no"])] = {**skus.get(code, {}), **r, "sku_code": code}
        return out


@lru_cache(maxsize=1)
def _claims() -> list[dict]:
    path = DATA / "expiry_claims.csv"
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@lru_cache(maxsize=1)
def _sales_by_stockist_batch() -> dict[tuple[str, str], int]:
    """Total packs (invoiced + free) supplied per (stockist_code, batch_no)."""
    path = DATA / "primary_sales.csv"
    if not path.exists():
        return {}
    totals: dict[tuple[str, str], int] = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            st = _clean(r.get("stockist_code", ""))
            bt = _clean(r.get("batch_no", ""))
            if not bt:
                continue
            qty = int(float(r.get("invoiced_qty") or 0)) + int(float(r.get("free_qty") or 0))
            totals[(st, bt)] = totals.get((st, bt), 0) + qty
    return totals


def batch_record(batch_no: str) -> dict:
    row = _batches().get(_clean(batch_no))
    if row is None:
        return {"found": False, "batch_no": batch_no, "reason": "No such batch in batch_master.csv"}
    return {"found": True, **row}


def evaluate_claim(
    stockist_code: str,
    batch_no: str,
    qty_claimed: int,
    claim_date_str: str,
    original_invoice_ref: str = "",
) -> dict:
    """Run every deterministic CO-POL-014 check on one claim."""
    st = _clean(stockist_code)
    bt = _clean(batch_no)
    claim_dt = _parse_date(claim_date_str)
    checks = []
    decision = "ELIGIBLE"

    # 1. Batch lookup
    batch = _batches().get(bt)
    if not batch:
        return {
            "decision": "NEEDS_A_PERSON",
            "reason": "Batch not found in batch_master.csv (may be pre-Oct 2023 archive).",
            "checks": [{"rule": "batch_exists", "status": "NOT_FOUND", "source": "batch_master.csv"}],
        }

    pts = float(batch.get("pts_inr") or 0)
    claim_value = round(qty_claimed * pts, 2)
    expiry_dt = _parse_date(batch.get("expiry_date", ""))

    # 2. Claim window check (CO-POL-014 §5.2)
    if expiry_dt and claim_dt:
        days_past_expiry = (claim_dt - expiry_dt).days
        if days_past_expiry > config.EXPIRED_MAX_DAYS_PAST:
            decision = "REJECT"
            checks.append({
                "rule": "claim_window",
                "status": "FAIL",
                "detail": f"Claimed {days_past_expiry} days after expiry (limit {config.EXPIRED_MAX_DAYS_PAST} days).",
                "source": config.POLICY_REFS["window"],
            })
        elif days_past_expiry < -config.NEAR_EXPIRY_WINDOW_DAYS:
            decision = "REJECT"
            checks.append({
                "rule": "claim_window",
                "status": "FAIL",
                "detail": f"Claimed {abs(days_past_expiry)} days before expiry (too early; NE starts at {config.NEAR_EXPIRY_WINDOW_DAYS} days).",
                "source": config.POLICY_REFS["window"],
            })
        else:
            checks.append({
                "rule": "claim_window",
                "status": "PASS",
                "detail": f"{days_past_expiry} days relative to expiry ({expiry_dt}).",
                "source": config.POLICY_REFS["window"],
            })

    # 3. Duplicate check (CO-POL-014 §5.6)
    dupes = [
        r.get("claim_no", "")
        for r in _claims()
        if _clean(r.get("stockist_code", "")) == st and _clean(r.get("batch_no", "")) == bt
    ]
    if dupes:
        decision = "REJECT"
        checks.append({
            "rule": "duplicate_check",
            "status": "FAIL",
            "detail": f"Prior claim(s) exist for {st} + {bt}: {', '.join(dupes)}.",
            "source": f"expiry_claims.csv | {config.POLICY_REFS['duplicate']}",
        })
    else:
        checks.append({
            "rule": "duplicate_check",
            "status": "PASS",
            "detail": "No prior claim found for this stockist and batch.",
            "source": f"expiry_claims.csv | {config.POLICY_REFS['duplicate']}",
        })

    # 4. Quantity limit check (CO-POL-014 §5.5)
    supplied = _sales_by_stockist_batch().get((st, bt), 0)
    if supplied == 0:
        if decision != "REJECT":
            decision = "NEEDS_A_PERSON"
        checks.append({
            "rule": "quantity_limit",
            "status": "NOT_FOUND",
            "detail": f"No primary sales record found for {st} + {bt}.",
            "source": f"primary_sales.csv | {config.POLICY_REFS['qty_limit']}",
        })
    elif qty_claimed > supplied:
        decision = "REJECT"
        checks.append({
            "rule": "quantity_limit",
            "status": "FAIL",
            "detail": f"Claimed {qty_claimed} packs > {supplied} packs supplied (invoiced + free).",
            "source": f"primary_sales.csv | {config.POLICY_REFS['qty_limit']}",
        })
    else:
        checks.append({
            "rule": "quantity_limit",
            "status": "PASS",
            "detail": f"Claimed {qty_claimed} packs <= {supplied} packs supplied.",
            "source": f"primary_sales.csv | {config.POLICY_REFS['qty_limit']}",
        })

    # 5. Missing invoice reference (CO-POL-014 §5.4 v4.2)
    if not original_invoice_ref or not original_invoice_ref.strip():
        if decision != "REJECT":
            decision = "NEEDS_A_PERSON"
        checks.append({
            "rule": "invoice_ref",
            "status": "NEEDS_APPROVAL",
            "detail": "Missing invoice reference; requires purchase ledger + written Area Manager approval.",
            "source": config.POLICY_REFS["missing_invoice"],
        })
    else:
        checks.append({
            "rule": "invoice_ref",
            "status": "PASS",
            "detail": f"Invoice ref provided: {original_invoice_ref}.",
            "source": config.POLICY_REFS["missing_invoice"],
        })

    return {
        "decision": decision,
        "stockist_code": st,
        "batch_no": bt,
        "sku_code": batch["sku_code"],
        "qty_claimed": qty_claimed,
        "pts_inr": pts,
        "claim_value_inr": claim_value,
        "checks": checks,
        "valuation_source": f"sku_master.csv | {config.POLICY_REFS['valuation']}",
    }


@tool
def lookup_batch(batch_no: str) -> dict:
    """Look up one batch in the batch master."""
    return batch_record(batch_no)


@tool
def check_expiry_claim(
    stockist_code: str,
    batch_no: str,
    qty_claimed: int,
    claim_date: str,
    original_invoice_ref: str = "",
) -> dict:
    """Validate an expiry/NE claim against CO-POL-014 rules (window, duplicate, quantity, invoice)."""
    return evaluate_claim(stockist_code, batch_no, qty_claimed, claim_date, original_invoice_ref)


TOOLS = [lookup_batch, check_expiry_claim]
