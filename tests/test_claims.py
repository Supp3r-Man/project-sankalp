"""Automated tests for CO-POL-014 claim validation rules."""
from agent.tools import batch_record, evaluate_claim


def test_unknown_batch_returns_not_found():
    res = batch_record("FAKE9999")
    assert res["found"] is False


def test_duplicate_claim_is_rejected():
    res = evaluate_claim(
        stockist_code="STK0025",
        batch_no="F2440122",
        qty_claimed=272,
        claim_date_str="2026-05-15",
        original_invoice_ref="INV/N01/2407/00123",
    )
    assert res["decision"] == "REJECT"
    dup = next(c for c in res["checks"] if c["rule"] == "duplicate_check")
    assert dup["status"] == "FAIL"


def test_missing_batch_routes_to_person():
    res = evaluate_claim(
        stockist_code="STK0025",
        batch_no="FAKE9999",
        qty_claimed=10,
        claim_date_str="2026-05-15",
    )
    assert res["decision"] == "NEEDS_A_PERSON"


def test_past_90_day_window_is_rejected():
    # F2440122 expires 2026-05-31; claiming in Oct 2026 is > 90 days past expiry
    res = evaluate_claim(
        stockist_code="STK0025",
        batch_no="F2440122",
        qty_claimed=10,
        claim_date_str="2026-10-01",
        original_invoice_ref="INV/TEST/001",
    )
    assert res["decision"] == "REJECT"
    win = next(c for c in res["checks"] if c["rule"] == "claim_window")
    assert win["status"] == "FAIL"


def test_missing_invoice_ref_needs_approval():
    res = evaluate_claim(
        stockist_code="STK0025",
        batch_no="F2440122",
        qty_claimed=10,
        claim_date_str="2026-05-15",
        original_invoice_ref="",
    )
    inv = next(c for c in res["checks"] if c["rule"] == "invoice_ref")
    assert inv["status"] == "NEEDS_APPROVAL"