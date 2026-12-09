"""Accuracy boosters: template detect, amount-in-words, text line synthesis, universal labels, Ollama verify."""

from __future__ import annotations

import json
import re
from typing import Any

from app.core.logging import get_logger

logger = get_logger(__name__)

_AMT = r"([0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?|[0-9]{4,}(?:\.[0-9]+)?)"

_ONES = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_SCALES = {
    "hundred": 100,
    "thousand": 1_000,
    "lakh": 100_000,
    "lac": 100_000,
    "lakhs": 100_000,
    "lacs": 100_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
    "million": 1_000_000,
    "billion": 1_000_000_000,
}

_JUNK_LABEL = re.compile(
    r"(?i)^(page|note|chapter|header|significance|annexure|sl\.?\s*no|s\.?\s*no|"
    r"table|column|section|remarks?|continued|www\.|http|overview|navigation|"
    r"basic\s*business|login|select\s*responsibility)$"
)
_JUNK_VALUE = re.compile(
    r"(?i)^(date|gstn?|vendor\s*code|bill\s*to|ship\s*to|address|payment|"
    r"null|n/?a|none|—|-|\*|yes|no|true|false)$"
)
_HINDI_HEAVY = re.compile(r"[\u0900-\u097F]{3,}")


def detect_po_template(text: str, filename: str | None = None) -> str:
    """Return template key: BASL, TCL, NSE, Yamaha, Hero, GeM, IBM, Samsung, PDPL, HPMedia, generic."""
    blob = f"{filename or ''}\n{text or ''}"
    checks = (
        ("GeM", r"(?i)\bGEMC[-_]?\d{10,}\b|Government\s+e[- ]?Marketplace"),
        ("BASL", r"(?i)\bBASL[-A-Za-z0-9\/]|Bharti\s+Airtel\s+Services"),
        ("NSE", r"(?i)\bPO-NSEIL|Order\s+Indent|National\s+Stock\s+Exchange"),
        ("Yamaha", r"(?i)\bYAMAHA\b|India\s+Yamaha\s+Motor"),
        ("Hero", r"(?i)\bHero\s+MotoCorp|Purchase\s+Order\s+No\.?\s*:?\s*\d{7,}"),
        ("TCL", r"(?i)\bTata\s+Communications|PO55000\d+"),
        ("IBM", r"(?i)\bIBM\b|Cloudability|Total\s+Revenue\s+Opportunity"),
        ("Samsung", r"(?i)\bSamsung\b|PO31000\d+"),
        ("PDPL", r"(?i)\bPO/PDPL/|Pearl\s+Global|PDPL"),
        ("HPMedia", r"(?i)\bHP\s+Media|PO4057223|Hybrid\s+Cloud"),
        ("LMC", r"(?i)\bLMC/PO/|Last\s+Mile\s+Care"),
    )
    for name, pat in checks:
        if re.search(pat, blob):
            return name
    return "generic"


def _words_to_int(phrase: str) -> int | None:
    tokens = re.findall(r"[a-z]+", phrase.lower())
    if not tokens:
        return None
    total = 0
    current = 0
    for tok in tokens:
        if tok in ("and", "only", "rupees", "rupee", "rs", "inr", "paise"):
            continue
        if tok in _ONES:
            current += _ONES[tok]
        elif tok in _TENS:
            current += _TENS[tok]
        elif tok == "hundred":
            current = (current or 1) * 100
        elif tok in _SCALES and tok != "hundred":
            scale = _SCALES[tok]
            current = (current or 1) * scale
            total += current
            current = 0
        else:
            continue
    total += current
    return total if total > 0 else None


def parse_amount_in_words(text: str) -> float | None:
    """Parse Indian/English amount-in-words near common PO total labels."""
    if not text:
        return None
    patterns = (
        r"(?is)(?:Total\s*(?:Purchase\s*Order\s*)?Value|Total\s*PO\s*Value|"
        r"Total\s*Amount|Grand\s*Total|Amount)\s*(?:\(In\s*Words\)|in\s*words)\s*"
        r"[:|]?\s*([A-Za-z0-9\s,\-]{8,180})",
        r"(?is)(?:Rupees|INR)\s+([A-Za-z\s\-]+?(?:only|crore|lakh|thousand|hundred))"
        r"(?:\s+only)?",
    )
    candidates: list[float] = []
    for pat in patterns:
        for m in re.finditer(pat, text):
            raw = m.group(1)
            # Stop at newline-ish garbage
            raw = re.split(r"(?i)\b(?:we are|partner|special|page|gst|pan)\b", raw)[0]
            raw = re.sub(r"\s+", " ", raw).strip(" :|.,")
            if len(raw) < 8:
                continue
            val = _words_to_int(raw)
            if val and 100 <= val <= 5_000_000_000:
                candidates.append(float(val))
    return max(candidates) if candidates else None


def synthesize_lines_from_text(text: str, *, template: str = "generic") -> list[dict[str, Any]]:
    """Best-effort line items from plain/OCR text when tables are empty."""
    if not text or len(text) < 40:
        return []
    items: list[dict[str, Any]] = []

    # Pattern: serial + description + qty + rate + amount (common commercial rows)
    row_re = re.compile(
        r"(?im)^(?:\s*)(\d{1,3})(?:[.]|\))?\s+"
        r"(.{8,120}?)\s+"
        + _AMT
        + r"\s+"
        + _AMT
        + r"\s+"
        + _AMT
        + r"\s*$"
    )
    for m in row_re.finditer(text):
        desc = re.sub(r"\s+", " ", m.group(2)).strip(" -|")
        if re.match(r"(?i)^(total|subtotal|tax|cgst|sgst|igst|page)\b", desc):
            continue
        qty = _to_float(m.group(3))
        unit = _to_float(m.group(4))
        total = _to_float(m.group(5))
        if qty is None or unit is None or total is None:
            continue
        if qty > 1_000_000 and unit < 1000:
            # swapped: large "qty" is likely amount
            continue
        items.append(
            {
                "serial_no": int(m.group(1)),
                "description": desc[:300],
                "product_details": None,
                "quantity": qty,
                "unit_price": unit,
                "line_total": total,
                "tax": None,
                "source_page": None,
                "extra_fields": {"source": "text_synth", "template": template},
            }
        )

    # Yamaha / simple: description then amounts on following tokens
    if not items and template in {"Yamaha", "generic", "LMC", "PDPL"}:
        soft = re.compile(
            r"(?im)^(?:\s*)(\d{1,3})(?:[.]|\))?\s+([A-Za-z][^\n]{10,100}?)\s+"
            r"(?:"
            + _AMT
            + r")?\s*(?:"
            + _AMT
            + r")?\s*(?:"
            + _AMT
            + r")?\s*$"
        )
        for m in soft.finditer(text):
            nums = [g for g in m.groups()[2:] if g]
            if len(nums) < 1:
                continue
            desc = re.sub(r"\s+", " ", m.group(2)).strip()
            if re.match(r"(?i)^(total|tax|amount|hsn|gst)\b", desc):
                continue
            parsed = [_to_float(n) for n in nums]
            parsed = [p for p in parsed if p is not None]
            qty = parsed[0] if parsed else None
            unit = parsed[1] if len(parsed) > 1 else None
            total = parsed[2] if len(parsed) > 2 else None
            if total is None and qty is not None and unit is not None:
                total = float(qty) * float(unit)
            items.append(
                {
                    "serial_no": int(m.group(1)),
                    "description": desc[:300],
                    "product_details": None,
                    "quantity": qty,
                    "unit_price": unit,
                    "line_total": total,
                    "tax": None,
                    "source_page": None,
                    "extra_fields": {"source": "text_soft", "template": template},
                }
            )

    # BASL-style: code - description + number (license qty) — prices often blank in text
    if not items and template == "BASL":
        basl = re.compile(
            r"(?im)^\s*(\d{1,3})\s+([A-Z0-9]{5,}\s*[-–]\s*[^\n]{5,80})\s+"
            r"(\d{1,2}[-/][A-Z]{3}[-/]\d{2,4})?\s*([0-9]{1,9})\s+(Number|Nos?|EA|Pcs?)\b",
            re.I,
        )
        for m in basl.finditer(text):
            items.append(
                {
                    "serial_no": int(m.group(1)),
                    "description": re.sub(r"\s+", " ", m.group(2)).strip()[:300],
                    "product_details": None,
                    "quantity": _to_float(m.group(4)),
                    "unit_price": None,
                    "line_total": None,
                    "tax": None,
                    "source_page": None,
                    "extra_fields": {
                        "source": "basl_text",
                        "UOM": m.group(5),
                        "Need By": m.group(3) or None,
                    },
                }
            )

    # Deduplicate by description
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for li in items:
        key = re.sub(r"\W+", "", (li.get("description") or "").lower())[:60]
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(li)
    return out[:80]


def _to_float(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        return float(str(raw).replace(",", "").replace(" ", ""))
    except ValueError:
        return None


def harvest_all_labels(source: str) -> dict[str, Any]:
    """Capture Label: value lines into extras with junk filtering."""
    extras: dict[str, Any] = {}
    if not source:
        return extras
    # Cap scan size to avoid pathological regex time on huge OCR dumps
    source = source[:80_000]
    for m in re.finditer(
        r"(?im)^[ \t]*([A-Za-z][A-Za-z0-9 /&()\-]{2,48}?)\s*[:|]\s*(.{2,240})$",
        source,
    ):
        label = re.sub(r"\s+", " ", m.group(1)).strip()
        value = re.sub(r"\s+", " ", m.group(2)).strip()
        if not label or not value or len(value) < 2:
            continue
        if _JUNK_LABEL.search(label) or _JUNK_VALUE.match(value):
            continue
        if _HINDI_HEAVY.search(value) and not re.search(r"[A-Za-z0-9]{3,}", value):
            continue
        if len(label) > 48 or len(value) > 240:
            continue
        if re.match(r"(?i)^(the |a |an |this |please |login)", value):
            continue
        # Skip prose blobs
        if value.count(" ") > 28:
            continue
        key = label.title() if label.lower() != label else label
        key = re.sub(r"\s+", " ", key)
        if key not in extras:
            extras[key] = value[:240]
    return extras


def ollama_verify_fill(extraction: dict[str, Any], llm: Any | None = None) -> dict[str, Any]:
    """Fill null header extras via local Ollama; ground every value in source_text."""
    try:
        from app.services.llm_client import OllamaClient  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return extraction

    client = llm if llm is not None else OllamaClient()
    if not getattr(client, "is_available", lambda: False)():
        return extraction

    source = (extraction.get("source_text") or "")[:12000]
    header = dict(extraction.get("header") or {})
    extras = dict(header.get("extra_fields") or {}) if isinstance(header.get("extra_fields"), dict) else {}
    missing = []
    for k in ("po_date", "grand_total", "currency", "customer_name", "vendor_name", "subtotal", "tax_total"):
        if header.get(k) in (None, ""):
            missing.append(k)
    if not missing and len(extras) > 8:
        return extraction

    schema = {
        "type": "object",
        "properties": {
            "fills": {
                "type": "object",
                "additionalProperties": {"type": ["string", "number", "null"]},
            }
        },
        "required": ["fills"],
    }
    prompt = (
        "Fill ONLY missing PO fields from the document text. "
        "Do not invent. Use null if not clearly present. "
        f"Missing keys: {missing}. "
        "Also add any clear Label:value pairs under fills using document labels.\n\n"
        f"Current header JSON:\n{json.dumps({k: header.get(k) for k in ('po_number','po_date','grand_total','currency','customer_name','vendor_name')}, default=str)}\n\n"
        f"Document text:\n{source}"
    )
    try:
        out = client.chat_json(
            [
                {"role": "system", "content": "Extract only grounded PO fields. Never invent amounts."},
                {"role": "user", "content": prompt},
            ],
            schema,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("ollama_verify_failed", error=str(exc))
        return extraction

    fills = out.get("fills") if isinstance(out, dict) else None
    if not isinstance(fills, dict):
        return extraction

    source_l = source.lower()
    source_nums = re.sub(r"[^\d.]", "", source)

    def _grounded(val: Any) -> bool:
        if val in (None, ""):
            return False
        if isinstance(val, (int, float)):
            token = str(int(val)) if float(val).is_integer() else str(val)
            return token.replace(".", "")[:8] in source_nums or f"{val:,}" in source or str(val) in source
        s = str(val).strip()
        if len(s) < 2:
            return False
        return s.lower()[:40] in source_l or s[:40] in source

    for key, val in fills.items():
        if not _grounded(val):
            continue
        kl = str(key).lower().replace(" ", "_")
        if kl in {"po_date", "date"} and not header.get("po_date"):
            header["po_date"] = str(val)
            extras.setdefault("PO Date", str(val))
        elif kl in {"grand_total", "total", "total_amount", "net_value"} and header.get("grand_total") is None:
            try:
                header["grand_total"] = float(str(val).replace(",", ""))
                extras.setdefault("Grand Total", header["grand_total"])
            except ValueError:
                extras.setdefault(str(key), val)
        elif kl in {"subtotal"} and header.get("subtotal") is None:
            try:
                header["subtotal"] = float(str(val).replace(",", ""))
            except ValueError:
                pass
        elif kl in {"tax_total", "tax"} and header.get("tax_total") is None:
            try:
                header["tax_total"] = float(str(val).replace(",", ""))
            except ValueError:
                pass
        elif kl in {"currency"} and not header.get("currency"):
            header["currency"] = str(val).upper()[:8]
        elif kl in {"customer_name", "customer", "bill_to"} and not header.get("customer_name"):
            header["customer_name"] = str(val)[:120]
            extras.setdefault("Customer", header["customer_name"])
        elif kl in {"vendor_name", "vendor", "supplier", "partner_name"} and not header.get("vendor_name"):
            header["vendor_name"] = str(val)[:120]
            extras.setdefault("Partner Name", header["vendor_name"])
        else:
            title = str(key).strip()
            if title and title not in extras:
                extras[title] = val if not isinstance(val, str) else val[:240]

    header["extra_fields"] = extras
    extraction["header"] = header
    extraction["ollama_verified"] = True
    return extraction


def ocr_assist_empty_lines(pdf: Any, extraction: dict[str, Any]) -> dict[str, Any]:
    """If line_items empty, OCR first few content pages and synthesize lines."""
    import os  # noqa: PLC0415

    lines = list(extraction.get("line_items") or [])
    if lines:
        return extraction
    source = extraction.get("source_text") or ""
    template = detect_po_template(source, getattr(getattr(pdf, "file_path", None), "name", None))
    synth = synthesize_lines_from_text(source, template=template)
    if synth:
        extraction["line_items"] = synth
        extraction["line_synth"] = "source_text"
        return extraction

    if os.environ.get("ACCURACY_SKIP_OCR", "").strip() in {"1", "true", "yes"}:
        return extraction

    path = getattr(pdf, "file_path", None)
    if path is None:
        return extraction
    try:
        from app.services.ocr import ocr_pdf_page  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return extraction

    pages = list(getattr(pdf, "pages", []) or [])
    ocr_chunks: list[str] = []
    # OCR at most first 2 pages (PaddleOCR is slow; enough for commercial header/lines)
    for page in pages[:2]:
        pno = getattr(page, "page_number", None) or 1
        # Skip OCR when page already has substantial text
        existing = (getattr(page, "text", None) or "").strip()
        if len(existing) >= 400:
            ocr_chunks.append(existing)
            continue
        text = ocr_pdf_page(path, int(pno))
        if text:
            ocr_chunks.append(text)
    if not ocr_chunks:
        return extraction
    ocr_text = "\n".join(ocr_chunks)
    # Merge into source for later harvest
    extraction["source_text"] = (source + "\n\n--- OCR ASSIST ---\n" + ocr_text)[:200_000]
    synth = synthesize_lines_from_text(ocr_text, template=template)
    if synth:
        extraction["line_items"] = synth
        extraction["line_synth"] = "ocr"
    return extraction
