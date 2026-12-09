"""Post-extract enrichment: fill blanks from source_text / line math before DB save.

Runs on every Drive/upload ingest so chat can answer dates, net value, terms, etc.
Never invents values that are not present in text or line items.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

_AMT = (
    r"(?P<amt>[0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?)"
)

_MONEY_LABEL_RE = re.compile(
    r"(?i)(?P<label>"
    r"grand\s*total|net\s*(?:value|amount|total)|total\s*(?:order\s*)?value|"
    r"total\s*inclusive(?:\s*\([^)]*\))?|"
    r"total\s*amount(?:\s*\([^)]*\))?(?:\s*(?:excluding|including)\s*tax)?|"
    r"amount\s*payable|invoice\s*(?:value|amount)|"
    r"po\s*value|taxable\s*(?:value|amount)|sub\s*-?\s*totals?|"
    r"total\s*price(?:\s*not\s*exceeding)?|"
    r"cgst|sgst|igst|gst\s*amount"
    r")\s*[:\-]?\s*(?:INR|USD|Rs\.?|₹|\$)?\s*"
    + _AMT
)

# "total price not exceeding INR 98,19,889.20" / "INR 98,19,889.20 which is inclusive"
_INR_AMOUNT_RE = re.compile(
    r"(?i)(?:total\s*price(?:\s*not\s*exceeding)?|not\s*exceeding|"
    r"grand\s*total|net\s*(?:value|amount)|total\s*amount|"
    r"total\s*inclusive(?:\s*\([^)]*\))?|"
    r"order\s*value|contract\s*value)\s*"
    r"(?:of\s+|is\s+|[:\-]\s*)?(?:INR|Rs\.?|₹)\s*"
    + _AMT
)

_BARE_INR_RE = re.compile(
    r"(?i)(?:INR|Rs\.?|₹)\s*" + _AMT + r"(?=[^\d]|$)"
)

_DATE_LABEL_RE = re.compile(
    r"(?i)(?P<label>"
    r"po\s*date|order\s*date|document\s*date|issued?\s*date|invoice\s*date|"
    r"generated\s*date|effective\s*(?:from|date)|contract\s*date"
    r")\s*[:\-|]?\s*"
    r"(?P<date>"
    r"\d{1,2}[\-/\.][A-Za-z]{3}[\-/\.]\d{2,4}"
    r"|\d{1,2}[\-/\.]\d{1,2}[\-/\.]\d{2,4}"
    r"|\d{4}[\-/\.]\d{1,2}[\-/\.]\d{1,2}"
    r"|\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}"
    r"|[A-Za-z]{3}-\d{1,2}-\d{4}"
    r")"
)

# Hero-style: "Purchase Order No :\n29.08.2025\nDate :"
_PO_NO_THEN_DATE_RE = re.compile(
    r"(?i)Purchase\s+Order\s+No\.?\s*:?\s*(?:\n|\r|\s)*"
    r"(\d{1,2}\.\d{1,2}\.\d{4})"
)

_TERMS_BLOCK_RE = re.compile(
    r"(?i)((?:payment\s*terms|terms\s*&?\s*conditions|po\s*terms|general\s*terms)"
    r"[^\n]{0,80}\n(?:.*\n){2,40})"
)


def _to_float(raw: str | None) -> float | None:
    if not raw:
        return None
    s = str(raw).replace(",", "").replace(" ", "").strip()
    if not s or set(s) <= {"*", "-", "."}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def _title_label(label: str) -> str:
    return re.sub(r"\s+", " ", label.strip()).title()


def _pick_best_amount(candidates: list[float]) -> float | None:
    """Prefer realistic PO totals (ignore tiny noise / absurd outliers)."""
    usable = [a for a in candidates if a is not None and 1_000 <= a <= 5_000_000_000]
    if not usable:
        return None
    # Prefer largest plausible document total (grand total usually max)
    return max(usable)


def enrich_extraction(extraction: dict[str, Any]) -> dict[str, Any]:
    """Fill missing header/line fields from source_text and simple arithmetic."""
    header = dict(extraction.get("header") or {})
    extras = dict(header.get("extra_fields") or {}) if isinstance(header.get("extra_fields"), dict) else {}
    lines = list(extraction.get("line_items") or [])
    source = extraction.get("source_text")
    if not isinstance(source, str) or not source.strip():
        source = ""
    extraction["source_text"] = source[:200_000] if source else extraction.get("source_text")

    money_candidates: list[float] = []

    # --- Money labels from document text → extras + grand_total ---
    for m in _MONEY_LABEL_RE.finditer(source):
        label = _title_label(m.group("label"))
        amt = _to_float(m.group("amt"))
        if amt is None:
            continue
        extras.setdefault(label, amt)
        money_candidates.append(amt)
        key_l = label.lower()
        if header.get("grand_total") is None and any(
            k in key_l
            for k in (
                "grand total",
                "net value",
                "net amount",
                "net total",
                "total amount",
                "total order",
                "po value",
                "amount payable",
                "total price",
            )
        ):
            # Prefer "including tax" / grand over excluding when both appear later via max
            header["grand_total"] = amt
        if header.get("subtotal") is None and "sub" in key_l and "total" in key_l:
            header["subtotal"] = amt
        if header.get("subtotal") is None and "excluding tax" in key_l:
            header["subtotal"] = amt

    for m in _INR_AMOUNT_RE.finditer(source):
        amt = _to_float(m.group("amt"))
        if amt is None:
            continue
        money_candidates.append(amt)
        extras.setdefault("Document Amount (INR)", amt)
        if header.get("grand_total") is None:
            header["grand_total"] = amt

    if header.get("grand_total") is None:
        for key in (
            "Grand Total",
            "Net Value",
            "Net Amount",
            "Total Order Value",
            "Total Amount",
            "Total Amount Including Tax (Inr)",
            "Po Value",
            "Document Amount (INR)",
            "Total Price",
        ):
            if extras.get(key) is not None:
                header["grand_total"] = extras[key]
                break

    if header.get("grand_total") is None:
        best = _pick_best_amount(money_candidates)
        # Only use bare INR scan if still empty — take largest near "total"
        if best is None:
            near_total: list[float] = []
            for m in _BARE_INR_RE.finditer(source):
                amt = _to_float(m.group("amt"))
                if amt is None:
                    continue
                window = source[max(0, m.start() - 80) : m.start()].lower()
                if "total" in window or "value" in window or "price" in window or "payable" in window:
                    near_total.append(amt)
            best = _pick_best_amount(near_total)
        if best is not None:
            header["grand_total"] = best
            extras.setdefault("Grand Total", best)

    # --- Dates ---
    if not header.get("po_date"):
        for m in _DATE_LABEL_RE.finditer(source):
            label = _title_label(m.group("label"))
            date_s = m.group("date").strip()
            extras.setdefault(label, date_s)
            if re.search(r"(?i)po\s*date|order\s*date|document\s*date|issued|generated|contract\s*date", label):
                header["po_date"] = date_s
                break
        if not header.get("po_date"):
            m = _DATE_LABEL_RE.search(source)
            if m:
                header["po_date"] = m.group("date").strip()
                extras.setdefault(_title_label(m.group("label")), header["po_date"])
        if not header.get("po_date"):
            hero = _PO_NO_THEN_DATE_RE.search(source)
            if hero:
                header["po_date"] = hero.group(1)
                extras.setdefault("PO Date", header["po_date"])

    # --- Currency ---
    if not header.get("currency"):
        if re.search(r"(?i)\b(INR|Rs\.?|₹|Indian\s+Rupee)\b", source):
            header["currency"] = "INR"
        elif re.search(r"(?i)\bUSD\b|\$", source):
            header["currency"] = "USD"

    # --- Terms ---
    if not (header.get("terms_text") or "").strip():
        tm = _TERMS_BLOCK_RE.search(source)
        if tm:
            terms = re.sub(r"[ \t]+", " ", tm.group(1)).strip()
            terms = re.sub(r"\n{3,}", "\n\n", terms)
            header["terms_text"] = terms[:6000]

    # --- Line math ---
    for li in lines:
        if not isinstance(li, dict):
            continue
        qty = _dec(li.get("quantity"))
        unit = _dec(li.get("unit_price"))
        total = _dec(li.get("line_total"))
        if total is None and qty is not None and unit is not None:
            li["line_total"] = float(qty * unit)
        li_x = dict(li.get("extra_fields") or {}) if isinstance(li.get("extra_fields"), dict) else {}
        for key, value in list(li.items()):
            if key in {
                "serial_no",
                "description",
                "product_details",
                "quantity",
                "unit_price",
                "line_total",
                "tax",
                "source_page",
                "confidence",
                "extra_fields",
            }:
                continue
            if value not in (None, "", [], {}):
                li_x.setdefault(str(key), value)
        li["extra_fields"] = li_x

    # --- Grand total from lines if still blank ---
    if header.get("grand_total") is None:
        totals: list[Decimal] = []
        for li in lines:
            if not isinstance(li, dict):
                continue
            t = _dec(li.get("line_total"))
            if t is not None and t > 0:
                totals.append(t)
        if totals:
            s = sum(totals)
            if len(totals) >= 2 and len(totals) % 2 == 0:
                half = len(totals) // 2
                a = sum(totals[:half])
                b = sum(totals[half:])
                if a == b and a > 0:
                    s = a
            header["grand_total"] = float(s)
            extras.setdefault("Grand Total (from line items)", float(s))

    if extras.get("Grand Total") is None and header.get("grand_total") is not None:
        extras["Grand Total"] = header["grand_total"]
    if extras.get("Net Value") is None and header.get("grand_total") is not None:
        if not any(str(k).lower().startswith("net") for k in extras):
            extras["Net Value"] = header["grand_total"]

    # Subtotal from line totals when still blank
    if header.get("subtotal") is None:
        line_sums: list[Decimal] = []
        for li in lines:
            if not isinstance(li, dict):
                continue
            t = _dec(li.get("line_total"))
            if t is not None and t > 0:
                line_sums.append(t)
        if line_sums:
            header["subtotal"] = float(sum(line_sums))

    # Amount-in-words fallback
    if header.get("grand_total") is None and source:
        from app.services.accuracy_boost import parse_amount_in_words  # noqa: PLC0415

        words_amt = parse_amount_in_words(source)
        if words_amt is not None:
            header["grand_total"] = words_amt
            extras.setdefault("Grand Total (from words)", words_amt)

    header["extra_fields"] = extras
    extraction["header"] = header
    extraction["line_items"] = lines
    if source and not extraction.get("source_text"):
        extraction["source_text"] = source[:200_000]
    # Deep harvest: Vendor Code, GSTN, PAN, dates/amounts from scrambled PDF text
    from app.services.field_harvest import apply_harvest_to_extraction  # noqa: PLC0415

    extraction = apply_harvest_to_extraction(extraction)
    extraction["enriched"] = True
    return extraction


def enrich_po_row_from_source(po: Any) -> bool:
    """Backfill an already-saved PoMaster from its source_text / line items.

    Returns True if any field was updated.
    """
    from app.services.validator import parse_po_date  # noqa: PLC0415

    changed = False
    source = (getattr(po, "source_text", None) or "")[:200_000]
    fake = {
        "header": {
            "po_number": po.po_number,
            "po_date": str(po.po_date) if po.po_date else None,
            "currency": po.currency,
            "grand_total": float(po.grand_total) if po.grand_total is not None else None,
            "subtotal": float(po.subtotal) if po.subtotal is not None else None,
            "tax_total": float(po.tax_total) if po.tax_total is not None else None,
            "terms_text": po.terms_text,
            "extra_fields": dict(po.extra_fields or {}),
        },
        "line_items": [
            {
                "quantity": float(li.quantity) if li.quantity is not None else None,
                "unit_price": float(li.unit_price) if li.unit_price is not None else None,
                "line_total": float(li.line_total) if li.line_total is not None else None,
                "description": li.description,
                "extra_fields": dict(li.extra_fields or {}),
            }
            for li in list(po.line_items or [])
        ],
        "source_text": source,
    }
    enriched = enrich_extraction(fake)
    header = enriched.get("header") or {}

    if po.grand_total is None and header.get("grand_total") is not None:
        po.grand_total = _dec(header.get("grand_total"))
        changed = True
    if po.subtotal is None and header.get("subtotal") is not None:
        po.subtotal = _dec(header.get("subtotal"))
        changed = True
    if po.tax_total is None and header.get("tax_total") is not None:
        po.tax_total = _dec(header.get("tax_total"))
        changed = True
    if not po.currency and header.get("currency"):
        po.currency = header.get("currency")
        changed = True
    if not (po.terms_text or "").strip() and header.get("terms_text"):
        po.terms_text = header.get("terms_text")
        changed = True
    if not po.po_date and header.get("po_date"):
        parsed = parse_po_date(header.get("po_date"))
        if parsed and parsed.year <= date.today().year + 1:
            po.po_date = parsed
            changed = True
    if not po.po_date and source:
        hero = _PO_NO_THEN_DATE_RE.search(source)
        if hero:
            parsed = parse_po_date(hero.group(1))
            if parsed and parsed.year <= date.today().year + 1:
                po.po_date = parsed
                changed = True

    from app.services.field_harvest import apply_harvest_to_po  # noqa: PLC0415

    if apply_harvest_to_po(po):
        changed = True

    new_extras = dict(header.get("extra_fields") or {})
    old_extras = dict(po.extra_fields or {})
    merged = {
        **old_extras,
        **{k: v for k, v in new_extras.items() if k not in old_extras or old_extras.get(k) in (None, "")},
    }
    if merged != old_extras:
        po.extra_fields = merged
        changed = True

    for li, enriched_li in zip(list(po.line_items or []), enriched.get("line_items") or []):
        if li.line_total is None and enriched_li.get("line_total") is not None:
            li.line_total = _dec(enriched_li.get("line_total"))
            changed = True
        if li.unit_price is None and enriched_li.get("unit_price") is not None:
            li.unit_price = _dec(enriched_li.get("unit_price"))
            changed = True

    return changed
