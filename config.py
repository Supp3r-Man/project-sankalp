"""Policy constants from CO-POL-014 v4.2 and SC-AGR-CF-003."""

# CO-POL-014 Section 5.2: Claim windows (in days)
NEAR_EXPIRY_WINDOW_DAYS = 90   # up to 90 days before expiry
EXPIRED_MAX_DAYS_PAST = 90     # hard reject if > 90 days after expiry
BREAKAGE_MAX_DAYS = 7          # within 7 days of invoice
SHORT_SUPPLY_MAX_DAYS = 7      # within 7 days of invoice

# CO-POL-014 Section 5.6: SLAs
CFA_VERIFICATION_WORKING_DAYS = 10
FINANCE_CN_CALENDAR_DAYS = 30

# CO-POL-014 Section 7.1: Residual shelf life at dispatch
MIN_RSL_FRACTION = 0.60
CFA_BLOCK_DAYS_BEFORE_EXPIRY = 60

POLICY_REFS = {
    "window": "CO-POL-014 §5.2",
    "missing_invoice": "CO-POL-014 §5.4 (v4.2, effective 01 Apr 2025)",
    "qty_limit": "CO-POL-014 §5.5",
    "duplicate": "CO-POL-014 §5.6 & SC-AGR-CF-003 §2.6",
    "valuation": "CO-POL-014 §5.7",
}