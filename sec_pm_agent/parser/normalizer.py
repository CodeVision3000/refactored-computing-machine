"""
Text-to-typed-value normalization for PDF cell contents.

All values come out of pdfplumber as raw strings. This module handles
the various formats used in SEC reports: currency with commas, parenthetical
negatives, dashes for blank/zero, and date strings.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Optional


_BLANK_PATTERNS = frozenset(["", "-", "—", "–", "*", "n/a", "n/a", "none"])


def parse_number(text: str | None) -> Optional[Decimal]:
    """
    Convert a PDF cell value to Decimal.

    Handles:
      "1,234,567"        → Decimal("1234567")
      "(456,789)"        → Decimal("-456789")   (parentheses = negative)
      "1,234.56"         → Decimal("1234.56")
      "-"  / ""          → None
      "12.5 %"           → Decimal("12.5")      (strips % suffix)
    """
    if text is None:
        return None
    text = text.strip()
    if text.lower() in _BLANK_PATTERNS:
        return None

    # Strip % suffix
    text = text.rstrip("%").strip()

    # Detect negative via parentheses
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1].strip()

    # Remove currency symbol and thousands separators
    text = text.replace("$", "").replace(",", "").strip()

    # Handle trailing/leading dashes that survived
    if not text or text in _BLANK_PATTERNS:
        return None

    try:
        val = Decimal(text)
        return -val if negative else val
    except InvalidOperation:
        return None


def parse_date_str(text: str | None) -> Optional[str]:
    """
    Return a normalized date string, or None if blank/unparseable.
    Preserves the original format as a string since we only need it
    for display/comparison, not arithmetic.

    Common formats in this report:
      "7/2024"    (month/year)
      "9/12/2025" (month/day/year)
      "2/28/2026"
      "12/15/2025"
    """
    if text is None:
        return None
    text = text.strip()
    if text.lower() in _BLANK_PATTERNS:
        return None
    return text


def clean_text(text: str | None) -> str:
    """Strip and normalize whitespace from a text cell."""
    if text is None:
        return ""
    return " ".join(text.split())


def is_blank(text: str | None) -> bool:
    """Return True if cell text represents a blank/absent value."""
    if text is None:
        return True
    return text.strip().lower() in _BLANK_PATTERNS


# ---------------------------------------------------------------------------
# Row label normalization
# ---------------------------------------------------------------------------

# Map the raw label text from the PDF to internal field names.
# Keys use lowercase + stripped for matching flexibility.
_LABEL_MAP: dict[str, str] = {
    "labor hours": "labor_hours",
    "labor premium time hours": "labor_premium_hours",
    "total labor hours": "total_labor_hours",
    "cost variance due to hours": "cost_variance_hours",
    "labor": "labor_cost",
    "labor premium time": "labor_premium_cost",
    "total labor": "total_labor",
    "average labor rate": "avg_labor_rate",
    "cost variance due to rate": "cost_variance_rate",
    "materials": "materials",
    "major equipment packages": "major_equipment",
    "subcontractors": "subcontractors",
    "sec rentals": "sec_rentals",
    "third party rentals": "third_party_rentals",
    "general expenses": "general_expenses",
    "contingency": "contingency",
    "management reserve": "management_reserve",
    "total material & services": "total_material_services",
    "total material and services": "total_material_services",
    # Summary rows — the job number is embedded in these labels in the PDF
    # e.g. "Job UI24038- Total Cost" — we match by suffix
    "total cost": "total_cost",
    "margin": "margin",
    "total contract": "total_contract",
}

# Footer field patterns
_FOOTER_LEFT = {
    "start month": "start_month",
    "projected completion date": "projected_completion_date",
}
_FOOTER_RIGHT = {
    "billed to date": "billed_to_date",
    "cash receipts to date": "cash_receipts_to_date",
    "cash expended to date": "cash_expended_to_date",
    "net cash flow": "net_cash_flow",
}
_FOOTER_FAR_RIGHT = {
    "last projection date": "last_projection_date",
    "last units completed": "last_units_completed",
    "last labor posted": "last_labor_posted",
    "current open a/p": "current_open_ap",
    "current open a/p:": "current_open_ap",
}


def normalize_row_label(raw_label: str) -> Optional[str]:
    """
    Map a raw PDF row label to an internal field name.
    Returns None if the label is not recognized.
    """
    if not raw_label:
        return None
    key = clean_text(raw_label).lower()

    # Direct match
    if key in _LABEL_MAP:
        return _LABEL_MAP[key]

    # Suffix match for "Job XXXX- Total Cost" / "Job XXXX- Margin" patterns
    for suffix, field in [
        ("total cost", "total_cost"),
        ("- total cost", "total_cost"),
        ("margin", "margin"),
        ("- margin", "margin"),
    ]:
        if key.endswith(suffix):
            return field

    return None


def normalize_footer_key(raw_key: str) -> tuple[Optional[str], bool]:
    """
    Match a footer label to its field name.
    Returns (field_name, is_numeric) or (None, False) if not recognized.
    """
    key = clean_text(raw_key).lower().rstrip(":")
    for patterns, is_num in [
        (_FOOTER_LEFT, False),
        (_FOOTER_RIGHT, True),
        (_FOOTER_FAR_RIGHT, False),
    ]:
        if key in patterns:
            field = patterns[key]
            # Determine if numeric
            numeric = field in {
                "billed_to_date", "cash_receipts_to_date",
                "cash_expended_to_date", "net_cash_flow", "current_open_ap",
            }
            return field, numeric
    return None, False
