"""Harvest high-value PO fields from source_text for DB extras + header fill.

Handles scrambled PDF text orders (e.g. value before 'Vendor Code' / 'Date' labels).
Rejects junk captures so chat does not store 'Address' / 'M/s' as codes.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.services.validator import parse_po_date

_AMT = r"([0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?|[0-9]{4,}(?:\.[0-9]+)?)"
# Allow "INR", "(INR)", "Rs." before amounts on annexure tables
_CUR = r"(?:\(?\s*(?:INR|Rs\.?|₹)\s*\)?)?"


def _clean(value: str | None, *, max_len: int = 120) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip(" :|\t\r\n.,;")
    if not text:
        return None
    return text[:max_len]


def _looks_like_code(value: str) -> bool:
    v = value.strip()
    if len(v) < 3 or len(v) > 24:
        return False
    junk = {
        "of",
        "m/s",
        "ms",
        "f5",
        "cache",
        "the",
        "for",
        "and",
        "vendor",
        "code",
        "address",
        "company",
        "date",
        "no",
        "number",
    }
    if v.lower() in junk:
        return False
    if re.fullmatch(r"[A-Za-z]{1,3}", v):
        return False
    # Prefer codes with digits
    return bool(re.search(r"\d", v)) or bool(re.fullmatch(r"[A-Z]{1,5}\d[\w\-\/]{2,}", v, re.I))


def _looks_like_gstin(value: str) -> bool:
    return bool(re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]", value.strip().upper()))


def _looks_like_pan(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", value.strip().upper()))


def _to_float(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        return float(str(raw).replace(",", "").replace(" ", ""))
    except ValueError:
        return None


def harvest_fields(source: str) -> dict[str, Any]:
    """Return {extras: dict, header_hints: dict} from raw PDF text."""
    text = source or ""
    extras: dict[str, Any] = {}
    header: dict[str, Any] = {}

    # --- Vendor / Partner / Supplier codes ---
    # Value BEFORE label (Hero): "204595\nVendor Code :"
    m = re.search(r"(?i)(?:^|\n)\s*([A-Za-z0-9\-\/]{3,20})\s*\n\s*Vendor\s*Code\s*:", text)
    if m and _looks_like_code(m.group(1)):
        extras["Vendor Code"] = m.group(1).strip()
    if "Vendor Code" not in extras:
        m = re.search(r"(?i)\bVendor\s*Code\s*[:|]?\s*([A-Za-z0-9\-\/]{3,20})", text)
        if m and _looks_like_code(m.group(1)):
            extras["Vendor Code"] = m.group(1).strip()

    m = re.search(r"(?i)\bPartner\s*Code\s*[:|]?\s*([A-Za-z0-9\-\/]{3,20})", text)
    if m and _looks_like_code(m.group(1)):
        extras["Partner Code"] = m.group(1).strip()

    m = re.search(r"(?i)\bSupplier\s*Code\s*[:|]?\s*([A-Za-z0-9\-\/]{3,20})", text)
    if m and _looks_like_code(m.group(1)):
        extras["Supplier Code"] = m.group(1).strip()

    # --- GSTN / GSTIN / PAN ---
    for label, pat in (
        ("GSTN", r"(?i)\bGSTN\s*[:|]?\s*([0-9A-Z]{15})"),
        ("GST Number", r"(?i)\bGST(?:IN)?\s*(?:Number|No\.?)?\s*[:|]?\s*([0-9A-Z]{15})"),
    ):
        m = re.search(pat, text)
        if m and _looks_like_gstin(m.group(1)):
            extras[label] = m.group(1).upper()
            break
    # Broad GSTIN shape anywhere near GST
    if "GSTN" not in extras and "GST Number" not in extras:
        m = re.search(r"(?i)\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9])\b", text)
        if m:
            extras["GSTN"] = m.group(1).upper()

    m = re.search(r"(?i)\bPAN\s*(?:Number|No\.?)?\s*[:|]?\s*([A-Z]{5}[0-9]{4}[A-Z])", text)
    if m and _looks_like_pan(m.group(1)):
        extras["PAN Number"] = m.group(1).upper()
    if "PAN Number" not in extras:
        m = re.search(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b", text)
        if m and _looks_like_pan(m.group(1)):
            extras["PAN Number"] = m.group(1).upper()

    # --- Dates ---
    date_candidates: list[str] = []
    for pat in (
        r"(?i)Order\s*Date\s*[:|]?\s*(\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})",
        r"(?i)(?:PO|Issued|Document|Invoice)\s*Date\s*[:|]?\s*"
        r"(\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})",
        r"(?i)Purchase\s+Order\s+No\.?\s*:?\s*(?:\n|\r|\s)*(\d{1,2}\.\d{1,2}\.\d{4})",
        r"(?i)(?:^|\n)\s*(\d{1,2}\.\d{1,2}\.\d{4})\s*\n\s*Date\s*:",
    ):
        m = re.search(pat, text)
        if m:
            date_candidates.append(m.group(1))
    for raw in date_candidates:
        parsed = parse_po_date(raw)
        if parsed and parsed.year <= date.today().year + 1:
            extras.setdefault("PO Date", raw)
            header["po_date"] = raw
            break

    # --- Amounts ---
    # Prefer explicit inclusive / payable totals (NSE annexure "Total Inclusive").
    preferred_total: float | None = None
    for pat in (
        rf"(?i)total\s*inclusive(?:\s*\([^)]*\))?\s*[:|]?\s*{_CUR}\s*{_AMT}",
        rf"(?i)total\s*(?:amount\s*)?(?:including|incl\.?)\s*(?:of\s*)?(?:tax(?:es)?|gst)\s*"
        rf"[:|]?\s*{_CUR}\s*{_AMT}",
        rf"(?i)(?:grand\s*)?total\s*(?:amount\s*)?payable\s*[:|]?\s*{_CUR}\s*{_AMT}",
        rf"(?i)amount\s*payable\s*[:|]?\s*{_CUR}\s*{_AMT}",
    ):
        m = re.search(pat, text)
        if not m:
            continue
        amt = _to_float(m.group(1))
        if amt and 1_000 <= amt <= 5_000_000_000:
            preferred_total = amt
            extras.setdefault("Total Inclusive", amt)
            break

    # Subtotal / tax from BOM-style columns when present
    wo = re.search(
        rf"(?i)total\s*(?:w/?o|without|excl(?:uding)?)\s*(?:taxes|tax|gst)\s*"
        rf"[:|]?\s*{_CUR}\s*{_AMT}",
        text,
    )
    if wo:
        sub = _to_float(wo.group(1))
        if sub and 1_000 <= sub <= 5_000_000_000:
            header.setdefault("subtotal", sub)
            extras.setdefault("Total Without Tax", sub)
    tax_m = re.search(
        rf"(?i)(?:taxes?\s+and\s+octroi|tax\s*total|gst\s*total|total\s*tax(?:es)?)\s*"
        rf"[:|]?\s*{_CUR}\s*{_AMT}",
        text,
    )
    if tax_m:
        tax_v = _to_float(tax_m.group(1))
        if tax_v and 0 < tax_v <= 5_000_000_000:
            header.setdefault("tax_total", tax_v)
            extras.setdefault("Tax Total", tax_v)

    amount_candidates: list[float] = []
    for pat in (
        rf"(?i)total\s*price(?:\s*not\s*exceeding)?\s*{_CUR}\s*{_AMT}",
        rf"(?i)(?:grand\s*total|net\s*(?:value|amount)|total\s*order\s*value|"
        rf"total\s*amount(?:\s*\([^)]*\))?|total\s*inclusive(?:\s*\([^)]*\))?)\s*"
        rf"[:|]?\s*{_CUR}\s*{_AMT}",
        rf"(?i)(?:INR|Rs\.?|₹)\s*{_AMT}(?=[^\d]|$)",
    ):
        for m in re.finditer(pat, text):
            amt = _to_float(m.group(1))
            if amt and 1_000 <= amt <= 5_000_000_000:
                amount_candidates.append(amt)
    # OCR-broken NSE annexure: three consecutive amounts (W/O tax, tax, inclusive)
    if preferred_total is None or header.get("subtotal") is None:
        for m in re.finditer(rf"{_AMT}\s+{_AMT}\s+{_AMT}", text):
            a, b, c = (_to_float(m.group(i)) for i in (1, 2, 3))
            if not a or not b or not c:
                continue
            if a < 1_000_000 or c < a:
                continue
            if abs((a + b) - c) / max(c, 1.0) > 0.05:
                continue
            header.setdefault("subtotal", a)
            header.setdefault("tax_total", b)
            extras.setdefault("Total Without Tax", a)
            extras.setdefault("Tax Total", b)
            extras.setdefault("Total Inclusive", c)
            preferred_total = preferred_total or c
            break

    if preferred_total is not None:
        header["grand_total"] = preferred_total
        extras["Grand Total"] = preferred_total
    elif amount_candidates:
        best = max(amount_candidates)
        extras.setdefault("Grand Total", best)
        header["grand_total"] = best

    # --- Amount in words when numeric total still blank ---
    if header.get("grand_total") is None:
        from app.services.accuracy_boost import parse_amount_in_words  # noqa: PLC0415

        words_amt = parse_amount_in_words(text)
        if words_amt is not None:
            header["grand_total"] = words_amt
            extras.setdefault("Grand Total", words_amt)
            extras.setdefault("Grand Total (from words)", words_amt)

    # --- Currency ---
    if re.search(r"(?i)\b(INR|Rs\.?|₹|Indian\s+Rupee)\b", text):
        header["currency"] = "INR"
        extras.setdefault("Currency", "INR")
    elif re.search(r"(?i)\bUSD\b", text):
        header["currency"] = "USD"
        extras.setdefault("Currency", "USD")

    # --- Payment terms (short) ---
    m = re.search(r"(?i)Payment\s*Terms?\s*[:|]?\s*([^\n]{5,160})", text)
    if m:
        terms = _clean(m.group(1), max_len=160)
        if terms and not re.match(r"(?i)^(shipment|dispatch|mode|company|address|code)\b", terms):
            extras["Payment Terms"] = terms
            header.setdefault("terms_text", terms)

    # --- HSN / SAC (real codes only) ---
    m = re.search(r"(?i)\bHSN\s*(?:/?\s*SAC)?\s*[:|]?\s*([0-9]{4,8})\b", text)
    if m:
        extras["HSN"] = m.group(1)
    m = re.search(r"(?i)\bSAC\s*(?:Number|No\.?)?\s*[:|]?\s*([0-9]{4,8})\b", text)
    if m:
        extras["SAC"] = m.group(1)
    m = re.search(r"(?i)HSN\s*Code\s*[:|]?\s*[^\d]{0,20}([0-9]{6,8})", text)
    if m:
        extras.setdefault("HSN", m.group(1))

    # --- Addresses (multi-line blocks) ---
    addr_specs = (
        ("Vendor Address", r"(?is)Vendor\s*Address\s*[:|]?\s*((?:[^\n]{3,100}\n?){1,4})"),
        ("Supplier Address", r"(?is)Supplier\s*Address\s*[:|]?\s*((?:[^\n]{3,100}\n?){1,4})"),
        ("Billing Address", r"(?is)Billing\s*Address\s*[:|]?\s*((?:[^\n]{3,120}\n?){1,5})"),
        ("Ship To Address", r"(?is)Ship\s*To(?:\s*Address)?\s*[:|]?\s*((?:[^\n]{3,120}\n?){1,5})"),
        ("Bill To Address", r"(?is)Bill\s*To(?:\s*Address)?\s*[:|]?\s*((?:[^\n]{3,120}\n?){1,5})"),
        ("Partner Address", r"(?is)Partner\s*Name\s*&?\s*Address\s*[:|]?\s*((?:[^\n]{3,100}\n?){1,4})"),
        ("Corporate Office", r"(?is)Corporate\s*Office\s*[:|]?\s*((?:[^\n]{5,120}\n?){1,3})"),
    )
    for key, pat in addr_specs:
        m = re.search(pat, text)
        if not m:
            continue
        block = re.sub(r"[ \t]+", " ", m.group(1)).strip()
        block = re.sub(r"\n{2,}", "\n", block)
        # Reject if it's clearly the next label only
        if re.match(r"(?i)^(shipping|billing|address|date|gst|vendor|uom)\b", block):
            continue
        if len(block) >= 12:
            extras[key] = block[:500]

    # Single-line Address under vendor/customer sections
    m = re.search(r"(?im)^Address\s*[:|]?\s*(L-?\d+[^\n]{5,100}|[A-Z0-9][^\n]{10,120})$", text)
    if m and "Vendor Address" not in extras and "Supplier Address" not in extras:
        extras["Address"] = _clean(m.group(1), max_len=200) or m.group(1)[:200]

    # --- Delivery / need-by / PO date from combined lines ---
    m = re.search(
        r"(?i)(?:PO\s*Number\s*/\s*Date|Po\s*Number\s*/\s*Date)\s*[:|]?\s*"
        r"[A-Za-z0-9\-\/]+\s*/\s*(\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})",
        text,
    )
    if m and not header.get("po_date"):
        raw = m.group(1)
        parsed = parse_po_date(raw)
        if parsed and parsed.year <= date.today().year + 1:
            extras.setdefault("PO Date", raw)
            header["po_date"] = raw

    m = re.search(r"(?i)Delivery\s*Date\s*[:|]?\s*([0-9]{1,2}[-/.][0-9]{1,2}[-/.][0-9]{2,4}|[0-9]{1,2}\s+[A-Za-z]{3,9},?\s+[0-9]{4})", text)
    if m:
        extras["Delivery Date"] = _clean(m.group(1)) or m.group(1)
    m = re.search(r"(?i)PO\s*Release\s*Date\s*[:|]?\s*([0-9]{1,2}[-/.][0-9]{1,2}[-/.][0-9]{2,4})", text)
    if m:
        extras["PO Release Date"] = m.group(1)
        if not header.get("po_date"):
            parsed = parse_po_date(m.group(1))
            if parsed and parsed.year <= date.today().year + 1:
                header["po_date"] = m.group(1)
                extras.setdefault("PO Date", m.group(1))

    # Function PO Number / Date lines (NSE)
    m = re.search(
        r"(?i)Function\s*Po\s*Number\s*[:|]?\s*([A-Za-z0-9\-]+)\s+PO\s*Date\s*[:|]?\s*"
        r"(\d{1,2}[-/][A-Za-z]{3}[-/]\d{2,4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})",
        text,
    )
    if m:
        extras.setdefault("Function PO Number", m.group(1))
        if not header.get("po_date"):
            parsed = parse_po_date(m.group(2))
            if parsed:
                header["po_date"] = m.group(2)
                extras.setdefault("PO Date", m.group(2))

    # --- Order / quote numbers ---
    m = re.search(r"(?i)Order\s*Number\s*[:|]?\s*([A-Z0-9][A-Z0-9\-]{4,40})", text)
    if m:
        extras["Order Number"] = m.group(1)
    m = re.search(r"(?i)Quote\s*Number\s*[:|]?\s*([0-9]{5,12})", text)
    if m:
        extras["Quote Number"] = m.group(1)
    m = re.search(r"(?i)PO\s*Reference\s*[:|]?\s*([0-9A-Z\-\/]{4,30})", text)
    if m:
        extras["PO Reference"] = m.group(1)

    # --- Extra amount phrases (IBM / Yamaha / Vodafone) ---
    for label, pat in (
        ("Total Revenue Opportunity", rf"(?i)Total\s*Revenue\s*Opportunity\s*[:|]?\s*(?:INR|Rs\.?|₹)?\s*{_AMT}"),
        ("Software As A Service Total", rf"(?i)Software\s*As\s*A\s*Service\s*Total\s*[:|]?\s*(?:INR|Rs\.?|₹)?\s*{_AMT}"),
        ("Total Amount Including Tax", rf"(?i)Total\s*amount\s*including\s*tax[^\n]{{0,40}}(?:INR|Rs\.?|₹)?\s*{_AMT}"),
        ("Total Amount Excluding Tax", rf"(?i)Total\s*amount\s*excluding\s*tax[^\n]{{0,40}}(?:INR|Rs\.?|₹)?\s*{_AMT}"),
        ("Total Purchase Order Value", rf"(?i)Total\s*Purchase\s*Order\s*Value\s*[:|]?\s*(?:INR|Rs\.?|₹)?\s*{_AMT}"),
        ("Total PO Value", rf"(?i)Total\s*PO\s*Value\s*[:|]?\s*(?:INR|Rs\.?|₹)?\s*{_AMT}"),
    ):
        m = re.search(pat, text)
        if not m:
            continue
        amt = _to_float(m.group(1))
        if amt and 1000 <= amt <= 5_000_000_000:
            extras[label] = amt
            if header.get("grand_total") is None:
                header["grand_total"] = amt
                extras.setdefault("Grand Total", amt)
            if "Excluding" in label and header.get("subtotal") is None:
                header["subtotal"] = amt
                extras.setdefault("Subtotal", amt)

    # CGST/SGST/IGST amounts
    for tax_key in ("CGST", "SGST", "IGST"):
        m = re.search(rf"(?i)\b{tax_key}\b[^\n]{{0,30}}(?:INR|Rs\.?|₹)?\s*{_AMT}", text)
        if m:
            amt = _to_float(m.group(1))
            if amt is not None and amt >= 0:
                extras[tax_key] = amt
    if header.get("tax_total") is None:
        tax_parts = [extras[k] for k in ("CGST", "SGST", "IGST") if isinstance(extras.get(k), (int, float))]
        if tax_parts:
            header["tax_total"] = float(sum(tax_parts))
            extras.setdefault("Tax Total", header["tax_total"])

    # --- Buyer / Contact / Email / Mobile ---
    m = re.search(r"(?i)Buyer\s*Name\s*[:|]?\s*([A-Za-z][A-Za-z .]{2,60})", text)
    if m:
        extras["Buyer Name"] = _clean(m.group(1)) or m.group(1)
    m = re.search(r"(?i)Contact\s*Person\s*[:|]?\s*([A-Za-z][A-Za-z .]{2,60})", text)
    if m and not re.search(r"(?i)contact\s*(no|number|person)", m.group(1)):
        extras["Contact Person"] = _clean(m.group(1)) or m.group(1)
    m = re.search(r"(?i)Your\s*Person\s*Responsible\s*[:|]?\s*([^\n]{5,80})", text)
    if m:
        extras["Person Responsible"] = _clean(m.group(1), max_len=80) or m.group(1)[:80]
    emails = re.findall(r"(?i)\b([A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,})\b", text)
    if emails:
        extras.setdefault("Email", emails[0])
        # Prefer buyer/vendor-looking emails
        for em in emails:
            if re.search(r"(?i)buyer|vendor|purchase|procur", em):
                extras["Buyer Email"] = em
                break
        if len(emails) > 1:
            extras.setdefault("Email 2", emails[1])
    m = re.search(r"(?i)(?:Mobile|Phone|Tel(?:ephone)?)\s*[:|]?\s*([+\d][\d\s\-]{8,18})", text)
    if m:
        phone = re.sub(r"\s+", " ", m.group(1)).strip()
        if len(re.sub(r"\D", "", phone)) >= 10:
            extras["Phone"] = phone

    # Postal / ZIP
    m = re.search(r"(?i)Postal\s*/?\s*Zip\s*Code\s*[:|]?\s*(\d{5,8})", text)
    if m:
        extras["Postal/Zip Code"] = m.group(1)

    # --- Universal Label: value harvest (fill gaps only) ---
    from app.services.accuracy_boost import harvest_all_labels  # noqa: PLC0415

    _CODE_KEYS = {"Vendor Code", "Partner Code", "Supplier Code"}
    for k, v in harvest_all_labels(text).items():
        if k in _CODE_KEYS and not _looks_like_code(str(v)):
            continue
        if k not in extras or extras.get(k) in (None, ""):
            extras[k] = v

    # Drop Nones
    extras = {k: v for k, v in extras.items() if v not in (None, "", [])}
    header = {k: v for k, v in header.items() if v not in (None, "", [])}
    return {"extras": extras, "header_hints": header}


def harvest_line_prices(source: str, line_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Best-effort fill of unit_price / line_total from PDF text near each description."""
    text = source or ""
    if not text or not line_items:
        return line_items

    # Collect (qty, unit, total) triples from common PO table row patterns
    triples: list[tuple[float | None, float | None, float | None]] = []
    row_pat = re.compile(
        rf"(?im)(?:^|\n)\s*"
        rf"(?:\d{{1,3}}[\.\)]?\s+)?"
        rf".{{0,80}}?"
        rf"(?:{_AMT})\s+"
        rf"(?:{_AMT})\s+"
        rf"(?:{_AMT})\s*$"
    )
    for m in row_pat.finditer(text):
        a, b, c = _to_float(m.group(1)), _to_float(m.group(2)), _to_float(m.group(3))
        # Prefer qty small, price+total larger
        if a is not None and b is not None and c is not None:
            if a <= 100000 and b >= 1 and c >= 1:
                triples.append((a, b, c))

    # Rate / Amount labelled pairs near a description fragment
    for li in line_items:
        if not isinstance(li, dict):
            continue
        if li.get("unit_price") is not None and li.get("line_total") is not None:
            continue
        desc = (li.get("description") or li.get("product_details") or "").strip()
        if len(desc) < 6:
            continue
        frag = re.escape(desc[:40].strip())
        window = re.search(rf"(?is).{{0,40}}{frag}.{{0,220}}", text)
        chunk = window.group(0) if window else ""
        if not chunk:
            # try last significant token
            tokens = [t for t in re.split(r"\W+", desc) if len(t) >= 5]
            for tok in tokens[-3:]:
                window = re.search(rf"(?is).{{0,20}}{re.escape(tok)}.{{0,180}}", text)
                if window:
                    chunk = window.group(0)
                    break
        if not chunk:
            continue
        rate_m = re.search(rf"(?i)(?:rate|unit\s*price|price)\s*[:|]?\s*(?:INR|Rs\.?|₹)?\s*{_AMT}", chunk)
        amt_m = re.search(rf"(?i)(?:amount|line\s*total|net\s*value|value)\s*[:|]?\s*(?:INR|Rs\.?|₹)?\s*{_AMT}", chunk)
        qty_m = re.search(rf"(?i)(?:qty|quantity)\s*[:|]?\s*{_AMT}", chunk)
        if li.get("unit_price") is None and rate_m:
            li["unit_price"] = _to_float(rate_m.group(1))
        if li.get("line_total") is None and amt_m:
            li["line_total"] = _to_float(amt_m.group(1))
        if li.get("quantity") is None and qty_m:
            li["quantity"] = _to_float(qty_m.group(1))
        # Derive missing side of qty * unit = total
        qty = _to_float(str(li.get("quantity"))) if li.get("quantity") is not None else None
        unit = _to_float(str(li.get("unit_price"))) if li.get("unit_price") is not None else None
        total = _to_float(str(li.get("line_total"))) if li.get("line_total") is not None else None
        if total is None and qty is not None and unit is not None:
            li["line_total"] = float(qty * unit)
        elif unit is None and qty not in (None, 0) and total is not None:
            li["unit_price"] = float(total) / float(qty)

    # If still missing prices and we have matching triple count, assign in order
    need = [li for li in line_items if isinstance(li, dict) and (li.get("unit_price") is None or li.get("line_total") is None)]
    if need and triples and len(triples) >= len(need):
        for li, (q, u, t) in zip(need, triples):
            if li.get("quantity") is None and q is not None:
                li["quantity"] = q
            if li.get("unit_price") is None and u is not None:
                li["unit_price"] = u
            if li.get("line_total") is None and t is not None:
                li["line_total"] = t

    return line_items


def apply_harvest_to_extraction(extraction: dict[str, Any]) -> dict[str, Any]:
    """Merge harvested fields into an extraction payload (non-destructive)."""
    source = extraction.get("source_text") or ""
    harvested = harvest_fields(source if isinstance(source, str) else "")
    header = dict(extraction.get("header") or {})
    extras = dict(header.get("extra_fields") or {}) if isinstance(header.get("extra_fields"), dict) else {}

    for k, v in harvested["extras"].items():
        if k not in extras or extras.get(k) in (None, ""):
            extras[k] = v

    hints = harvested["header_hints"]
    if not header.get("po_date") and hints.get("po_date"):
        header["po_date"] = hints["po_date"]
    if header.get("grand_total") is None and hints.get("grand_total") is not None:
        header["grand_total"] = hints["grand_total"]
    if header.get("subtotal") is None and hints.get("subtotal") is not None:
        header["subtotal"] = hints["subtotal"]
    if header.get("tax_total") is None and hints.get("tax_total") is not None:
        header["tax_total"] = hints["tax_total"]
    if not header.get("currency") and hints.get("currency"):
        header["currency"] = hints["currency"]
    if not (header.get("terms_text") or "").strip() and hints.get("terms_text"):
        header["terms_text"] = hints["terms_text"]

    # Promote vendor code aliases
    if extras.get("Vendor Code") and not extras.get("Partner Code"):
        extras.setdefault("Partner Code", extras["Vendor Code"])

    header["extra_fields"] = extras
    extraction["header"] = header

    # Fill missing line unit_price / line_total from PDF text when possible
    lines = list(extraction.get("line_items") or [])
    if lines:
        extraction["line_items"] = harvest_line_prices(source if isinstance(source, str) else "", lines)
    return extraction


def apply_harvest_to_po(po: Any) -> bool:
    """Backfill PoMaster from source_text harvest. Returns True if changed."""
    from decimal import Decimal  # noqa: PLC0415

    source = getattr(po, "source_text", None) or ""
    harvested = harvest_fields(source)
    changed = False
    extras = dict(po.extra_fields or {})
    # Drop junk codes previously stored ("of", "M/s", "F5", …)
    for key in ("Vendor Code", "Partner Code", "Supplier Code"):
        cur = extras.get(key)
        if cur not in (None, "") and not _looks_like_code(str(cur)):
            extras.pop(key, None)
            changed = True
    for k, v in harvested["extras"].items():
        if k not in extras or extras.get(k) in (None, ""):
            extras[k] = v
            changed = True
        elif k in {"Vendor Code", "Partner Code", "Supplier Code"} and _looks_like_code(str(v)):
            if str(extras.get(k)) != str(v):
                extras[k] = v
                changed = True
    if extras != (po.extra_fields or {}):
        po.extra_fields = extras
        changed = True

    hints = harvested["header_hints"]
    if not po.po_date and hints.get("po_date"):
        parsed = parse_po_date(hints["po_date"])
        if parsed and parsed.year <= date.today().year + 1:
            po.po_date = parsed
            changed = True
    if po.grand_total is None and hints.get("grand_total") is not None:
        try:
            po.grand_total = Decimal(str(hints["grand_total"]))
            changed = True
        except Exception:  # noqa: BLE001
            pass
    if po.subtotal is None and hints.get("subtotal") is not None:
        try:
            po.subtotal = Decimal(str(hints["subtotal"]))
            changed = True
        except Exception:  # noqa: BLE001
            pass
    if po.tax_total is None and hints.get("tax_total") is not None:
        try:
            po.tax_total = Decimal(str(hints["tax_total"]))
            changed = True
        except Exception:  # noqa: BLE001
            pass
    if not po.currency and hints.get("currency"):
        po.currency = hints["currency"]
        changed = True
    if not (po.terms_text or "").strip() and hints.get("terms_text"):
        po.terms_text = str(hints["terms_text"])[:2000]
        changed = True

    # Line prices from source text
    lines = list(getattr(po, "line_items", None) or [])
    if lines and (getattr(po, "source_text", None) or ""):
        fake_lines = [
            {
                "quantity": float(li.quantity) if li.quantity is not None else None,
                "unit_price": float(li.unit_price) if li.unit_price is not None else None,
                "line_total": float(li.line_total) if li.line_total is not None else None,
                "description": li.description,
                "product_details": getattr(li, "product_details", None),
            }
            for li in lines
        ]
        filled = harvest_line_prices(po.source_text or "", fake_lines)
        for li, fl in zip(lines, filled):
            if li.unit_price is None and fl.get("unit_price") is not None:
                try:
                    li.unit_price = Decimal(str(fl["unit_price"]))
                    changed = True
                except Exception:  # noqa: BLE001
                    pass
            if li.line_total is None and fl.get("line_total") is not None:
                try:
                    li.line_total = Decimal(str(fl["line_total"]))
                    changed = True
                except Exception:  # noqa: BLE001
                    pass
            if li.quantity is None and fl.get("quantity") is not None:
                try:
                    li.quantity = Decimal(str(fl["quantity"]))
                    changed = True
                except Exception:  # noqa: BLE001
                    pass
    return changed
