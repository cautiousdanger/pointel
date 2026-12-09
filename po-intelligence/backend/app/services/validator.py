"""Validation and confidence scoring for extracted PO data."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from app.services.constants import VALID_CURRENCIES

ValidationStatus = Literal["success", "needs_review", "failed"]
LINE_TOTAL_TOLERANCE = Decimal("0.05")
SUM_TOLERANCE_RATIO = Decimal("0.02")


def _to_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def parse_po_date(value: Any) -> date | None:
    """Parse common PO date string formats (incl. '26 March, 2024')."""
    if value is None:
        return None
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    # Normalize odd separators / newlines from PDF extraction
    text = re.sub(r"\s+", " ", text).strip(" .;|")
    for fmt in (
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d.%m.%Y",
        "%m/%d/%Y",
        "%d %b %Y",
        "%d %b, %Y",
        "%d-%b-%Y",
        "%d %B %Y",
        "%d %B, %Y",
        "%B %d, %Y",
        "%B %d %Y",
        "%b %d, %Y",
        "%b %d %Y",
        "%d-%B-%Y",
        "%d/%b/%Y",
        "%d/%B/%Y",
    ):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    # "26-Mar-2024" / "26.03.2024"
    m = re.match(
        r"(?i)^(\d{1,2})[\-/\.\s]+([A-Za-z]{3,9}|\d{1,2})[\-/\.\s]+(\d{2,4})$",
        text,
    )
    if m:
        day, mid, year_s = m.group(1), m.group(2), m.group(3)
        year = int(year_s)
        if year < 100:
            year += 2000
        if mid.isdigit():
            try:
                return date(year, int(mid), int(day))
            except ValueError:
                return None
        for fmt in ("%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(f"{int(day)} {mid} {year}", fmt).date()
            except ValueError:
                continue
    return None


def po_number_in_source(po_number: str | None, source_text: str) -> bool | None:
    """Check PO number appears verbatim in source (case-sensitive as printed)."""
    if not po_number:
        return None
    return po_number in (source_text or "")


def validate_currency(currency: str | None) -> bool | None:
    if currency is None:
        return None
    code = currency.strip().upper()
    if not code:
        return None
    return code in VALID_CURRENCIES


def validate_extraction(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate header + lines; return status, confidence, and issue list."""
    header = payload.get("header") or {}
    lines = payload.get("line_items") or []
    source_text = str(payload.get("source_text") or "")

    issues: list[str] = []
    checks_passed = 0
    checks_total = 0

    po_number = header.get("po_number")
    checks_total += 1
    pn_ok = po_number_in_source(po_number, source_text) if po_number else None
    if pn_ok is True:
        checks_passed += 1
    elif pn_ok is False:
        issues.append("po_number_not_found_in_source")

    checks_total += 1
    parsed_date = parse_po_date(header.get("po_date"))
    if header.get("po_date") is None:
        issues.append("po_date_missing")
    elif parsed_date is None:
        issues.append("po_date_unparseable")
    else:
        checks_passed += 1

    checks_total += 1
    cur_ok = validate_currency(header.get("currency"))
    if header.get("currency") is None:
        issues.append("currency_missing")
    elif cur_ok is False:
        issues.append("currency_invalid")
    elif cur_ok is True:
        checks_passed += 1

    line_sum = Decimal("0")
    line_issues = 0
    for index, line in enumerate(lines):
        qty = _to_decimal(line.get("quantity"))
        price = _to_decimal(line.get("unit_price"))
        total = _to_decimal(line.get("line_total"))
        if qty is not None and price is not None and total is not None:
            expected = (qty * price).quantize(Decimal("0.01"))
            diff = abs(expected - total)
            if diff > LINE_TOTAL_TOLERANCE:
                line_issues += 1
                issues.append(f"line_{index}_qty_price_mismatch")
            else:
                line_sum += total
        elif total is not None:
            line_sum += total

    grand = _to_decimal(header.get("grand_total"))
    subtotal = _to_decimal(header.get("subtotal"))
    compare_total = grand if grand is not None else subtotal
    if compare_total is not None and lines:
        checks_total += 1
        if compare_total == 0:
            ratio_ok = line_sum == 0
        else:
            ratio = abs(line_sum - compare_total) / abs(compare_total)
            ratio_ok = ratio <= SUM_TOLERANCE_RATIO
        if ratio_ok:
            checks_passed += 1
        else:
            issues.append("line_totals_sum_mismatch")

    if not lines:
        issues.append("no_line_items")

    # Line price gap: PDF mentions rates/amounts but lines lack unit_price/line_total
    rate_hint = bool(
        re.search(r"(?i)\b(rate|unit\s*price|qty|quantity|amount|line\s*total)\b", source_text)
    )
    money_hint = bool(
        re.search(
            r"(?i)(?:INR|Rs\.?|₹)\s*[0-9]{1,3}(?:,[0-9]{2,3})+|[0-9]{5,}(?:\.[0-9]+)?",
            source_text,
        )
    )
    if lines:
        missing_price = sum(
            1
            for line in lines
            if _to_decimal(line.get("unit_price")) is None
            or _to_decimal(line.get("line_total")) is None
        )
        if rate_hint and money_hint and missing_price > 0:
            issues.append("line_price_gap")
    elif rate_hint and money_hint:
        issues.append("line_price_gap")

    if grand is None and money_hint:
        issues.append("blank_grand_total_with_money_in_text")

    confidence = float(checks_passed / checks_total) if checks_total else 0.0
    if line_issues:
        confidence = max(0.0, confidence - 0.05 * line_issues)
    if "no_line_items" in issues:
        confidence = max(0.0, confidence - 0.15)
    if "line_price_gap" in issues:
        confidence = max(0.0, confidence - 0.1)
    if "blank_grand_total_with_money_in_text" in issues:
        confidence = max(0.0, confidence - 0.1)

    status: ValidationStatus
    hard_gaps = {
        "no_line_items",
        "line_price_gap",
        "blank_grand_total_with_money_in_text",
    }
    if confidence >= 0.85 and not line_issues and not (hard_gaps & set(issues)):
        status = "success"
    elif confidence >= 0.5 or hard_gaps & set(issues):
        status = "needs_review"
    else:
        status = "failed"

    return {
        "status": status,
        "confidence": round(confidence, 3),
        "issues": issues,
        "parsed_po_date": parsed_date.isoformat() if parsed_date else None,
        "currency_valid": cur_ok,
        "po_number_verified": pn_ok,
        "line_items_count": len(lines),
    }