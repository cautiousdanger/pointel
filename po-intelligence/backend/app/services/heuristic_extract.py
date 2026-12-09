"""Rule-based PO field extraction from PDF text/tables (no LLM required).

Captures whatever is present in the document — not a fixed field list.
Never invents values. Skips SLA/terms tables that are not product lines.
"""

from __future__ import annotations

import re
from typing import Any

from app.services.pdf_reader import PdfDocument

_PO_NUMBER_RE = re.compile(
    r"(?i)(?:p\.?\s*o\.?\s*no\.?|po\.?\s*no\.?|purchase\s*order\s*(?:no\.?|number))\s*[:\-]?\s*"
    r"([A-Z0-9][A-Z0-9\-\/ ]{4,80})"
)
_PO_NSE_FUNCTION_RE = re.compile(
    r"(?i)Function\s*PO\s*Number\s*:?\s*([A-Z0-9][A-Z0-9\-]{5,40})"
)
_PO_NSE_RE = re.compile(r"(?i)\b(PO-NSEIL[^\n,]{5,60})")
# Indian / large amounts only — never bare line-item serials like "1"
_MONEY_AMT = r"([0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?|[0-9]{4,}(?:\.[0-9]+)?)"
_PO_GEMC_RE = re.compile(
    r"(?i)(?:Contract\s*No\.?|अनुबंध[^\n]{0,40}Contract\s*No\.?)\s*[:|]?\s*(GEMC[-_]?\d{10,})"
)
_PO_GEMC_ANY_RE = re.compile(r"(?i)\b(GEMC[-_]?\d{10,})\b")
_PO_BASL_RE = re.compile(r"(?i)\b(BASL[A-Za-z0-9\-\/]{8,80})\b")
_PO_LMC_RE = re.compile(r"(?i)\b(LMC/PO/[A-Za-z0-9\-\/]+)\b")
_CURRENCY_RE = re.compile(r"\b(INR|USD|EUR|GBP|AED|SAR|SGD|Indian\s+Rupee)\b", re.I)
_AMOUNT_RE = re.compile(
    r"(?i)(?:grand\s*total|total\s*po\s*value|total\s*order\s*value|net\s*(?:total|value|amount)|"
    r"total\s*amount(?:\s*payable)?|amount\s*payable|invoice\s*(?:value|amount)|po\s*value|"
    r"taxable\s*(?:value|amount))\s*[:\-]?\s*"
    r"(?:INR|USD|Rs\.?|₹|\$)?\s*([0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?|\*{2,})"
)

_DATE_VALUE_RE = re.compile(
    r"(?i)^(?:"
    r"\d{1,2}[\-/\.]\d{1,2}[\-/\.]\d{2,4}"
    r"|\d{1,2}[\-/\.][A-Za-z]{3}[\-/\.]\d{2,4}"
    r"|[A-Za-z]{3}[\-/\.]\d{1,2}[\-/\.]\d{2,4}"
    r"|\d{4}[\-/\.]\d{1,2}[\-/\.]\d{1,2}"
    r"|\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}"
    r"|[A-Za-z]{3}-\d{1,2}-\d{4}"
    r")$"
)

_LABEL_WORDS = re.compile(
    r"(?i)^(po\s*date|rev\s*(?:no|date)|effective(?:\s+(?:from|to)\s+date)?|"
    r"contract(?:\s*no)?|internal\s*ref(?:\s*no)?|partner(?:\s*(?:name|code))?|"
    r"gst(?:\s*(?:number|no))?|pan(?:\s*(?:number|no))?|contact(?:\s*person)?|"
    r"email|currency|ship\s*to|bill\s*to|address|&\s*address|"
    r"significance|header|chapter(?:\s*heading)?|hsn(?:\s*(?:number|no))?|"
    r"sac(?:\s*(?:number|no))?|issued\s*date|need\s*by|payment\s*terms)$"
)

_LABEL_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("PO Date", re.compile(r"(?i)(?:po\s*date|issued\s*date)\s*[:\-]?\s*([^\n]{4,40})"), "date"),
    ("Rev Date", re.compile(r"(?i)rev\s*date\s*[:\-]?\s*([^\n:]{0,40})"), "date"),
    ("Need By Date", re.compile(r"(?i)need\s*by\s*date\s*[:\-]?\s*([^\n]{4,40})"), "date"),
    (
        "Effective From Date",
        re.compile(
            r"(?i)effective\s*from\s*date(?:\s*\([^)]*\))?\s*[:\-]?\s*([^\n]{4,40})"
        ),
        "date",
    ),
    (
        "Effective To Date",
        re.compile(
            r"(?i)effective\s*to\s*date(?:\s*\([^)]*\))?\s*[:\-]?\s*([^\n]{4,40})"
        ),
        "date",
    ),
    ("PO Type", re.compile(r"(?i)po\s*type\s*[:\-]?\s*([A-Za-z0-9 \-]{3,40})"), "text"),
    ("Rev No", re.compile(r"(?i)rev\s*no\.?\s*[:\-]?\s*([A-Za-z0-9\.\-]{1,20})"), "text"),
    (
        "Contract No",
        re.compile(r"(?i)contract\s*no\.?\s*[:\-]?\s*([A-Za-z0-9\-\/]{2,60})"),
        "text",
    ),
    (
        "Internal Ref No",
        re.compile(r"(?i)internal\s*ref\s*no\.?\s*[:\-]?\s*([A-Za-z0-9\-\/]{2,80})"),
        "text",
    ),
    (
        "Partner Code",
        re.compile(r"(?i)partner\s*code\s*[:\-]?\s*([A-Za-z0-9\-]{2,40})"),
        "text",
    ),
    (
        "Supplier Code",
        re.compile(r"(?i)supplier\s*code\s*[:\-]?\s*([A-Za-z0-9\-]{2,40})"),
        "text",
    ),
    (
        "Vendor Code",
        re.compile(r"(?i)vendor\s*code\s*[:\-]?\s*([A-Za-z0-9\-\/]{2,40})"),
        "text",
    ),
    (
        "GSTN",
        re.compile(r"(?i)gstn\s*[:\-]?\s*([0-9A-Z]{10,20})"),
        "text",
    ),
    (
        "GST Number",
        re.compile(r"(?i)gst(?:in)?\s*(?:number|no\.?)?\s*[:\-]?\s*([0-9A-Z]{8,20})"),
        "text",
    ),
    (
        "PAN Number",
        re.compile(r"(?i)pan\s*(?:number|no\.?)\s*[:\-]?\s*([A-Z0-9]{6,15})"),
        "text",
    ),
    (
        "Contact Person",
        re.compile(r"(?i)contact\s*person\s*[:\-]?\s*([^\n]{3,80})"),
        "text",
    ),
    ("Buyer Name", re.compile(r"(?i)buyer\s*name\s*[:\-]?\s*([^\n]{3,80})"), "text"),
    ("User Name", re.compile(r"(?i)user\s*name\s*[:\-]?\s*([^\n]{3,80})"), "text"),
    (
        "Payment Terms",
        re.compile(r"(?i)payment\s*terms\s*[:\-]?\s*([^\n]{5,200})"),
        "text",
    ),
    (
        "PO Description",
        re.compile(r"(?i)po\s*description\s*[:\-]?\s*([^\n]{5,200})"),
        "text",
    ),
    ("Email", re.compile(r"(?i)e-?mail\s*[:\-]?\s*([^\s\n]{5,80})"), "text"),
    ("Currency", re.compile(r"(?i)currency\s*[:\-]?\s*([A-Za-z ]{3,30})"), "text"),
]

_SKIP_DESC = re.compile(
    r"(?i)^(igst|cgst|sgst|total\s*line|total\s*po|bill\s*to|ship\s*to|special\s*instruction|"
    r"partner\s*will|buyer\s*name|annexure|page\s*\d|s\.?\s*no|item\s*/?\s*item|"
    r"module\s*components|software|service|sla\s*terms|penalty|uptime|subtotal|"
    r"round\s*off|external\s*notes|terms\s*&?\s*conditions|po\s+terms|"
    r"total\s+amount\s+in\s+words|this\s+po\s+is\s+digitally)"
)
_SKIP_DESC_CONTAINS = re.compile(
    r"(?i)external\s*notes|terms\s*&?\s*conditions|digitally\s+approved|"
    r"uptime\s*\(%\)|penalty\s+will\s+be\s+levied|vendor\s+to\s+follow\s+the\s+below|"
    r"liquidated\s+damages|freight\s+charges\s+and\s+air\s+freight|force\s+majeure|"
    r"po\s+terms\s*&?\s*cont|material\s+quantity\s+will\s+be\s+accepted|"
    r"security\s+gate\s+entry|delay\s+clause|total\s+amount\s+in\s+words"
)

_SLA_HEADER = re.compile(
    r"(?i)sla\s*terms|penalty\s*terms|uptime\s*commitment|sr\.?\s*no"
)

_CORE_COL = {"sno", "desc", "qty", "price", "total"}

_JUNK_VALUES = re.compile(
    r"(?i)^(&\s*address|address|bill\s*to|ship\s*to|contract|internal|header|"
    r"significance|n/?a|null|none|-|—|\.|software|service|module\s*components)$"
)

_PART_CODE_RE = re.compile(r"^[0-9]{2,4}-[A-Z0-9]{3,6}$", re.I)


def _parse_amount(raw: str | None) -> float | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if cleaned in {"*", "*****", "-", "—", "N/A", "NA"} or set(cleaned) <= {"*"}:
        return None
    try:
        return float(re.sub(r"[^\d\.,]", "", cleaned).replace(",", "") or "")
    except ValueError:
        return None


def _first_group(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.search(text)
    if not match:
        return None
    value = match.group(1).strip().strip(":")
    if not value or set(value) <= {"*", "-", "."}:
        return None
    return value


def _norm(cell: Any) -> str:
    return str(cell or "").replace("\n", " ").strip()


def _clean_label(label: str) -> str:
    label = re.sub(r"\s+", " ", label).strip(" :-\t")
    return label[:80] if label else ""


def _sanitize_extra_value(value: str | None, kind: str = "text") -> str | None:
    if not value:
        return None
    value = re.sub(r"\s+", " ", value).strip(" :-\t|")
    if not value or set(value) <= {"*", "-", ".", "—"}:
        return None
    if _JUNK_VALUES.match(value) or _LABEL_WORDS.match(value):
        return None
    if kind == "date":
        # Accept common printed date forms including "16 October, 2026" / "Mar-23-2027"
        m = re.search(
            r"(?i)"
            r"(?:\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4})"
            r"|(?:[A-Za-z]{3}-\d{1,2}-\d{4})"
            r"|(?:\d{1,2}[\-/\.][A-Za-z]{3}[\-/\.]\d{2,4})"
            r"|(?:\d{1,2}[\-/\.]\d{1,2}[\-/\.]\d{2,4})"
            r"|(?:\d{4}[\-/\.]\d{1,2}[\-/\.]\d{1,2})",
            value,
        )
        if m:
            return m.group(0)
        token = value.split()[0]
        return token if _DATE_VALUE_RE.match(token) else None
    if re.search(
        r"(?i)^(rev\s*date|contract\s*no|internal\s*ref|gst\s*no|effective|po\s*type|"
        r"ship\s*to|bill\s*to|currency|need\s*by)\b",
        value,
    ):
        return None
    return value[:200]


def _partner_name_from_text(text: str) -> str | None:
    m = re.search(
        r"(?i)(?:^|\n)\s*([A-Za-z][A-Za-z0-9 &.,'\-]{2,60})\s*\n+\s*\(?\s*Partner\s*Code",
        text,
    )
    if m:
        name = _sanitize_extra_value(m.group(1))
        if name and "bharti" not in name.lower() and "airtel" not in name.lower():
            return name
    m = re.search(
        r"(?i)((?:CACHE\s+DIGITECH|Cache\s+Technologies)[^\n]{0,40})",
        text,
    )
    if m:
        return _sanitize_extra_value(m.group(1))
    m = re.search(r"(?i)contact\s*person\s*[:\-]?\s*([^\n]{3,80})", text)
    if m:
        return _sanitize_extra_value(m.group(1))
    return None


def _customer_from_text(text: str) -> str | None:
    if re.search(r"(?i)pearl\s+global", text):
        return "Pearl Global Industries Limited"
    if re.search(r"(?i)bharti\s+airtel", text):
        return "BHARTI AIRTEL SERVICES LIMITED"
    if re.search(r"(?i)national\s+stock\s+exchange|NSEIL", text):
        return "NSEIL - National Stock Exchange of India Ltd."
    if re.search(r"(?i)last\s+mile\s+care", text):
        return "Last Mile Care Pvt. Ltd."
    # GeM Organisation Name
    m = re.search(
        r"(?i)Organisation\s*Name\s*:\s*([^\n]{5,120})",
        text,
    )
    if m:
        org = _sanitize_extra_value(m.group(1))
        if org:
            if re.search(r"(?i)C-?DAC|Advanced\s+Computing", org):
                return "C-DAC"
            return org
    if re.search(r"(?i)\bC-?DAC\b|centre\s+for\s+development\s+of\s+advanced\s+computing", text):
        return "C-DAC"
    # Pearl / similar SERVICE PO layout: company under Delivery Address
    m = re.search(
        r"(?i)Delivery\s*Address\s*.{0,40}?\n+\s*([A-Z][A-Za-z0-9 &.,'\-]{4,80}(?:Limited|Ltd\.?))",
        text,
    )
    if m:
        name = _sanitize_extra_value(m.group(1))
        if name and "cache" not in name.lower():
            return name
    return None


def _supplier_name_from_text(text: str) -> str | None:
    # GeM Seller Company Name
    m = re.search(r"(?i)Company\s*Name\s*:\s*([^\n]{3,100})", text)
    if m:
        name = _sanitize_extra_value(m.group(1))
        if name and len(name) > 3:
            return name
    m = re.search(
        r"(?i)Supplier\s*Name\s*\n+\s*([A-Z][A-Za-z0-9 &.,'\-]{3,80}(?:PVT\.?\s*LTD\.?|LIMITED|LTD\.?)?)",
        text,
    )
    if m:
        return _sanitize_extra_value(m.group(1))
    m = re.search(
        r"(?i)((?:CACHE\s+DIGITECH|CACHE\s+TECHNOLOGIES|Cache\s+Technologies|NETWEB\s+TECHNOLOGIES)[^\n]{0,40})",
        text,
    )
    if m:
        return _sanitize_extra_value(m.group(1))
    return None


def _simple_order_detail_lines(text: str, page_number: int = 1) -> list[dict[str, Any]]:
    """Parse simple Order Details lists (Last Mile Care / SKU tables without prices)."""
    if not re.search(r"(?i)Order\s*Details|Description\s*/\s*SKU", text):
        return []
    section = text
    sec = re.search(
        r"(?is)(?:Order\s*Details|Description\s*/\s*SKU)(.*?)(?:Total\s*Order\s*Value|Terms\s*&?\s*C|\Z)",
        text,
    )
    if sec:
        section = sec.group(1)

    lines = [ln.strip() for ln in section.splitlines()]
    # Drop header labels
    while lines and re.search(
        r"(?i)^(sl\.?\s*no\.?|description|sku|qty\.?|amount)", lines[0]
    ):
        lines.pop(0)

    items: list[dict[str, Any]] = []
    i = 0
    while i < len(lines):
        if not re.fullmatch(r"\d+", lines[i] or ""):
            i += 1
            continue
        serial = int(lines[i])
        i += 1
        desc_parts: list[str] = []
        while i < len(lines) and not re.fullmatch(r"\d+(?:\.\d+)?", lines[i] or ""):
            if lines[i]:
                desc_parts.append(lines[i])
            i += 1
        if i >= len(lines):
            break
        qty = _parse_amount(lines[i])
        i += 1  # consume qty
        # Optional blank amount cell already skipped by empty-line handling above
        desc = re.sub(r"\s+", " ", " ".join(desc_parts)).strip(" /-")
        if not desc or len(desc) < 3:
            continue
        if re.search(r"(?i)^(qty|amount|description|sl\.?\s*no)", desc):
            continue
        items.append(
            {
                "serial_no": serial,
                "description": desc,
                "product_details": None,
                "quantity": qty,
                "unit_price": None,
                "line_total": None,
                "tax": None,
                "source_page": page_number,
                "extra_fields": {},
            }
        )
    return items


def _gem_product_lines_from_text(text: str, page_number: int = 1) -> list[dict[str, Any]]:
    """Parse GeM contract 'Product Details' blocks (Product Name / Brand / qty / price)."""
    if not re.search(r"(?i)Product\s*Name\s*:", text):
        return []

    section = text
    sec = re.search(
        r"(?is)Product\s*Details\s*(.*?)(?:Total\s*Order\s*Value|Consignee\s*Detail|Terms\s+and\s+Conditions|\Z)",
        text,
    )
    if sec:
        section = sec.group(1)

    # Supports both plain and bilingual GeM lines:
    #   Product Name : SIEM
    #   उvपाद का नाम |Product Name : Tyrone ...
    pattern = re.compile(
        r"(?ms)^\s*(\d+)\s*\n"
        r"[^\n]*?Product\s*Name\s*:\s*([^\n]+)\n"
        r"(.*?)(?=^\s*\d+\s*\n[^\n]*?Product\s*Name\s*:|Total\s*Order\s*Value|\Z)"
    )
    _UOM = r"Job|Set|Lot|Nos?|EA|Unit|Pieces?"
    items: list[dict[str, Any]] = []
    for m in pattern.finditer(section):
        serial = int(m.group(1))
        product = m.group(2).strip()
        block = m.group(3)
        brand_m = re.search(r"(?i)Brand\s*:\s*([^\n]+)", block)
        brand = (brand_m.group(1).strip() if brand_m else "") or None
        # Strip bilingual label leftovers from brand
        if brand and "|" in brand:
            brand = brand.split("|")[-1].strip()
        cat_m = re.search(r"(?i)Category\s*Name[^:]*:\s*([^\n]+)", block)
        category = (cat_m.group(1).strip() if cat_m else None)

        qty = None
        uom = None
        unit_price = None
        line_total = None
        # Typical GeM footer of a product block:
        # 1 / Job / 3,903,690 / NA / 3,903,690
        # 8 / pieces / 2,391,836.43 / NA / 19,134,691.44
        money = list(
            re.finditer(
                rf"(?im)^\s*(\d+)\s*$\n"
                rf"^\s*({_UOM})\s*$\n"
                rf"^\s*([\d,]+(?:\.\d+)?)\s*$\n"
                rf"^\s*NA\s*$\n"
                rf"^\s*([\d,]+(?:\.\d+)?)\s*$",
                block,
            )
        )
        if money:
            last = money[-1]
            qty = _parse_amount(last.group(1))
            uom = last.group(2)
            unit_price = _parse_amount(last.group(3))
            line_total = _parse_amount(last.group(4))
        else:
            # Fallback: last two money-looking numbers
            nums = re.findall(r"(?m)^\s*([\d,]{2,}(?:\.\d+)?)\s*$", block)
            if nums:
                line_total = _parse_amount(nums[-1])
                if len(nums) >= 2:
                    unit_price = _parse_amount(nums[-2])
            uom_m = re.search(rf"(?im)^\s*({_UOM})\s*$", block)
            if uom_m:
                uom = uom_m.group(1)
            qty_m = re.search(rf"(?im)^\s*(\d+)\s*$\n^\s*(?:{_UOM})\s*$", block)
            if qty_m:
                qty = _parse_amount(qty_m.group(1))

        desc = product
        if brand and brand.lower() not in {"job", "na", "n/a", "it is bundle"}:
            desc = f"{product} — {brand}"
        elif brand:
            desc = product

        extras: dict[str, str] = {"Product Name": product}
        if brand:
            extras["Brand"] = brand
        if category:
            extras["Category"] = category
        if uom:
            extras["UOM"] = uom

        items.append(
            {
                "serial_no": serial,
                "description": desc,
                "product_details": brand,
                "quantity": qty,
                "unit_price": unit_price,
                "line_total": line_total,
                "tax": None,
                "source_page": page_number,
                "extra_fields": extras,
            }
        )
    return items


def _terms_from_text(text: str) -> str | None:
    m = re.search(
        r"(?is)PO\s+Terms\s*&?\s*Contitions?\s*(.*?)(?:Delay\s+Clause:|Prepared\s+By|Page\s+\d|$)",
        text,
    )
    if not m:
        return None
    terms = re.sub(r"[ \t]+", " ", m.group(1)).strip()
    terms = re.sub(r"\n{3,}", "\n\n", terms)
    return terms[:4000] if terms else None


def _header_extras_from_text(text: str) -> dict[str, str]:
    flat = re.sub(r"(?i)(effective)\s*\n+\s*(from|to)\s*\n*\s*(date)", r"\1 \2 \3", text)
    flat = re.sub(r"(?i)(need\s*by)\s*/?\s*\n+\s*(activity\s*end\s*date)", r"\1 / \2", flat)
    flat = re.sub(r"(?i)(issued)\s*\n+\s*(date)", r"\1 \2", flat)
    flat = re.sub(r"(?i)(payment)\s*\n+\s*(terms)", r"\1 \2", flat)
    flat = re.sub(r"(?i)(po)\s*\n+\s*(description)", r"\1 \2", flat)

    extras: dict[str, str] = {}
    for label, pattern, kind in _LABEL_PATTERNS:
        raw = _first_group(pattern, flat)
        value = _sanitize_extra_value(raw, kind)
        if value:
            extras[label] = value

    partner = _partner_name_from_text(text)
    if partner:
        extras["Partner Name"] = partner

    m = re.search(
        r"(?i)Shipping\s*Address\s*\n+([^\n]{3,80}(?:\n[^\n]{3,80}){0,4})",
        text,
    )
    if m:
        ship = re.sub(r"\s+", " ", m.group(1)).strip()
        if ship and len(ship) < 220:
            extras["Shipping Address"] = ship

    for label in ("Ship To", "Bill To"):
        m = re.search(
            rf"(?i){re.escape(label)}\s+(BHARTI\s+AIRTEL[^\n,]{{0,80}})",
            flat,
        )
        if not m:
            m = re.search(
                rf"(?i){re.escape(label)}\s*\n+\s*((?:BHARTI\s+AIRTEL|[A-Z][A-Z0-9 &]{{4,60}})\s*(?:LIMITED|LTD|PVT|PRIVATE)?)",
                text,
            )
        if m:
            value = _sanitize_extra_value(m.group(1))
            if (
                value
                and len(value) < 100
                and "eway" not in value.lower()
                and "invoice" not in value.lower()
            ):
                extras[label] = value
    return extras


def _is_sla_table(labels: list[str]) -> bool:
    joined = " | ".join(labels).lower()
    if "sla" in joined or "penalty" in joined:
        return True
    if _SLA_HEADER.search(joined) and "module" not in joined and "sku" not in joined:
        # Sr.No + long terms text tables
        if "terms" in joined or "condition" in joined:
            return True
    return False


def _find_header_row(table: list[list[Any]]) -> tuple[int, list[str]] | None:
    for idx, row in enumerate(table[:12]):
        cells = [_norm(c).lower() for c in row]
        joined = " | ".join(cells)
        # Dell / BOM config tables
        if (
            any(re.search(r"module|component|category", c) for c in cells)
            and any(re.search(r"desc", c) for c in cells)
            and any(re.search(r"qty|quantity|sku", c) for c in cells)
        ):
            return idx, [_norm(c) for c in row]
        has_sno = any(re.search(r"s\.?\s*no|serial", c) for c in cells)
        has_item = any(re.search(r"item|desc|particular|product", c) for c in cells)
        has_qty = any(re.search(r"qty|quantity", c) for c in cells)
        if (has_sno and has_item) or (has_item and has_qty) or ("item / item description" in joined):
            labels = [_norm(c) for c in row]
            if _is_sla_table(labels):
                continue
            return idx, labels
    return None


def _column_map(header: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for i, h in enumerate(header):
        hl = h.lower()
        if re.search(r"s\.?\s*no|serial|^#$", hl) and "sno" not in mapping:
            mapping["sno"] = i
        elif re.search(r"module|component|category", hl) and "category" not in mapping:
            mapping["category"] = i
        elif re.search(r"sku|part\s*code|item\s*code", hl) and "sku" not in mapping:
            mapping["sku"] = i
        elif re.search(r"desc|particular|product|^item$|item\s*name", hl) and "desc" not in mapping:
            mapping["desc"] = i
        elif re.search(r"qty|quantity", hl) and "qty" not in mapping:
            mapping["qty"] = i
        elif re.search(r"unit\s*price|rate|^price$", hl) and "price" not in mapping:
            mapping["price"] = i
        elif re.search(r"line\s*total|amount|value|total", hl) and "total" not in mapping:
            mapping["total"] = i
        elif re.search(r"uom|unit$", hl) and "uom" not in mapping:
            mapping["uom"] = i
    # If BOM-style and no desc but category exists, description is usually col 1
    if "desc" not in mapping and "category" in mapping:
        # prefer a non-category/non-qty column as description
        used = set(mapping.values())
        for i, h in enumerate(header):
            if i not in used and h.strip():
                mapping["desc"] = i
                break
    return mapping


def _looks_like_bom_row(cells: list[str], mapping: dict[str, int]) -> bool:
    """Dell config row: category + description + SKU + qty."""
    if "sku" not in mapping and "category" not in mapping:
        return False
    cat_i = mapping.get("category", 0)
    desc_i = mapping.get("desc", 1)
    sku_i = mapping.get("sku")
    qty_i = mapping.get("qty")
    cat = cells[cat_i] if cat_i < len(cells) else ""
    desc = cells[desc_i] if desc_i < len(cells) else ""
    sku = cells[sku_i] if sku_i is not None and sku_i < len(cells) else ""
    qty = cells[qty_i] if qty_i is not None and qty_i < len(cells) else ""
    if not desc or len(desc) < 3:
        return False
    if _SKIP_DESC.search(desc) or _SKIP_DESC.search(cat):
        return False
    if sku and (_PART_CODE_RE.match(sku.replace(" ", "")) or re.search(r"\d{2,4}-[A-Z0-9]{3,}", sku, re.I)):
        return True
    if cat and desc and qty and re.match(r"^\d+(\.\d+)?$", qty.strip()):
        return True
    return False


def _is_line_row(cells: list[str], mapping: dict[str, int]) -> bool:
    if _looks_like_bom_row(cells, mapping):
        return True
    desc_i = mapping.get("desc", 1)
    sno_i = mapping.get("sno", 0)
    desc = cells[desc_i] if desc_i < len(cells) else ""
    sno = cells[sno_i] if sno_i < len(cells) else ""
    if not desc or _SKIP_DESC.search(desc) or _SKIP_DESC_CONTAINS.search(desc):
        return False
    if len(desc) < 8:
        return False
    # Reject SLA-looking prose rows (long sentences with no product markers)
    if len(desc) > 180 and not re.search(
        r"(?i)server|gpu|amc|hardware|license|support|poweredge|nvidia|procurement|"
        r"mangaed|managed\s+services|it\s+infra",
        desc,
    ):
        return False
    if re.match(r"^\d+(\s+\d+)*$", sno.strip()) or re.search(
        r"(?i)b2b|amc|support|server|license|service|hardware|software|gpu|procurement|"
        r"mangaed|managed\s+services|it\s+infra",
        desc,
    ):
        return True
    return bool(re.match(r"^\d+$", sno.strip()))


def _split_merged_line_values(*columns: str) -> list[list[str]]:
    """Split table cells that pdfplumber merged as '1\\n2' / 'desc1\\ndesc2'."""
    parts = [[p.strip() for p in (col or "").split("\n") if p.strip()] for col in columns]
    n = max((len(p) for p in parts), default=0)
    if n <= 1:
        return []
    out: list[list[str]] = []
    for i in range(n):
        out.append([(p[i] if i < len(p) else (p[-1] if p else "")) for p in parts])
    return out


def _default_airtel_labels(width: int) -> list[str]:
    labels = [
        "S.No",
        "Item / Item Description",
        "Need By / Activity End Date",
        "Qty",
        "UOM",
        "Unit Price",
        "Line Total",
    ]
    while len(labels) < width:
        labels.append(f"Column {len(labels) + 1}")
    return labels[:width]


def _default_airtel_mapping(width: int) -> dict[str, int]:
    mapping = {"sno": 0, "desc": 1}
    if width >= 4:
        mapping["qty"] = 3
    if width >= 6:
        mapping["price"] = 5
    if width >= 7:
        mapping["total"] = 6
    return mapping


def _default_bom_labels(width: int) -> list[str]:
    labels = ["Module Components", "Description", "SKU", "Qty"]
    while len(labels) < width:
        labels.append(f"Column {len(labels) + 1}")
    return labels[:width]


def _default_bom_mapping(width: int) -> dict[str, int]:
    mapping = {"category": 0, "desc": 1}
    if width >= 3:
        mapping["sku"] = 2
    if width >= 4:
        mapping["qty"] = 3
    return mapping


def _clean_description(raw: str) -> tuple[str, dict[str, str]]:
    """Split product description from embedded SAC/HSN/chapter meta."""
    extras: dict[str, str] = {}
    text = raw or ""
    sac = re.search(r"(?i)SAC\s*(?:Number|No\.?)?\s*[:\-]?\s*([0-9]{4,10})", text)
    hsn = re.search(r"(?i)HSN\s*(?:Number|No\.?)?\s*[:\-]?\s*([0-9][0-9A-Z\-]{3,19})", text)
    if sac:
        extras["SAC Number"] = sac.group(1)
    if hsn:
        extras["HSN Number"] = hsn.group(1)

    cleaned = re.sub(r"(?i)\s*Chapter\s*Heading\s*:?\s*", " ", text)
    cleaned = re.sub(r"(?i)\s*HSN\s*(?:Number|No\.?)\s*:?\s*[0-9\-]*", " ", cleaned)
    cleaned = re.sub(r"(?i)\s*SAC\s*(?:Number|No\.?)\s*:?\s*[0-9]*", " ", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\s*\n\s*", "\n", cleaned).strip(" \n:-")
    return cleaned, extras


def _row_extra_fields(
    cells: list[str],
    labels: list[str],
    mapping: dict[str, int],
) -> dict[str, str]:
    """Keep every non-empty table column that is not already a core field."""
    used_idxs = {mapping[k] for k in _CORE_COL if k in mapping}
    extras: dict[str, str] = {}
    for idx, value in enumerate(cells):
        if idx in used_idxs:
            continue
        cleaned = _sanitize_extra_value(value)
        if not cleaned:
            continue
        # Prefer semantic names for known mapped extras
        if mapping.get("category") == idx:
            label = "Module / Category"
        elif mapping.get("sku") == idx:
            label = "SKU"
            cleaned = re.sub(r"\s+", "", cleaned)
        elif mapping.get("uom") == idx:
            label = "UOM"
        else:
            label = _clean_label(labels[idx] if idx < len(labels) else f"Column {idx + 1}")
        if not label:
            continue
        if re.search(r"(?i)need\s*by", label):
            label = "Need By / Activity End Date"
        extras[label] = cleaned[:500]

    desc_i = mapping.get("desc")
    if desc_i is not None and desc_i < len(cells):
        _, from_desc = _clean_description(cells[desc_i])
        for k, v in from_desc.items():
            extras.setdefault(k, v)
    return extras


def _nse_commercial_lines_from_text(text: str, page_number: int = 1) -> list[dict[str, Any]]:
    """Parse NSE Order Indent commercial line(s) from page-1 text.

    Technical BOM pages (PowerEdge parts) are intentionally ignored — they are
    not commercial PO lines.
    """
    items: list[dict[str, Any]] = []
    # Stop before SubTotal / terms so we only see the commercial grid
    section = text
    cut = re.search(r"(?i)\bSubTotal\b|\bRoundOff\b|\bExternal Notes\b", text)
    if cut:
        section = text[: cut.start()]

    # NSE qty is almost always decimal-form (1.00000). Avoid matching "5 years".
    pattern = re.compile(
        r"(?is)\b(\d+)\s+(\d{2,6})\s+([A-Za-z][A-Za-z0-9 /&\-]{1,40})\s+"
        r"(Procurement\s+of.+?)\s+"
        r"(?:([\d,]{3,}(?:\.\d+)?)\s+)?"  # optional unit price (not a tiny year digit)
        r"([0-9]+\.[0-9]{2,})\s*"
        r"(EA|Nos?|Number|Lot|Set|Job)?"
        r"(?:\s+([\d,]{3,}(?:\.\d+)?))?",  # optional line total
    )
    for m in pattern.finditer(section):
        serial = int(m.group(1))
        item_code = m.group(2)
        item_name = m.group(3).strip()
        desc_body = re.sub(r"\s+", " ", m.group(4)).strip(" \n/-")
        unit_price = _parse_amount(m.group(5)) if m.group(5) else None
        qty = _parse_amount(m.group(6))
        uom = m.group(7)
        line_total = _parse_amount(m.group(8)) if m.group(8) else None

        extras: dict[str, str] = {"Item Code": item_code, "Item Name": item_name}
        if uom:
            extras["UOM"] = uom
        items.append(
            {
                "serial_no": serial,
                "description": f"{item_name} — {desc_body}",
                "product_details": None,
                "quantity": qty,
                "unit_price": unit_price,
                "line_total": line_total,
                "tax": None,
                "source_page": page_number,
                "extra_fields": extras,
            }
        )

    if items:
        return items

    # Fallback: looser single-line match used previously
    m = re.search(
        r"(?is)\b1\s+(\d{2,6})\s+([A-Za-z][A-Za-z ]{2,40})\s+"
        r"(Procurement\s+of[^\n]{10,300}(?:\n(?!SubTotal|RoundOff|This PO)[^\n]+)*)\s+"
        r"([0-9]+\.[0-9]{2,})\s*(EA|Nos?)?",
        text,
    )
    if not m:
        return items
    desc_body = re.sub(r"\s+", " ", m.group(3)).strip()
    desc = f"{m.group(2).strip()} — {desc_body}"
    extras = {"Item Code": m.group(1), "Item Name": m.group(2).strip()}
    if m.group(5):
        extras["UOM"] = m.group(5)
    items.append(
        {
            "serial_no": 1,
            "description": desc,
            "product_details": None,
            "quantity": _parse_amount(m.group(4)),
            "unit_price": None,
            "line_total": None,
            "tax": None,
            "source_page": page_number,
            "extra_fields": extras,
        }
    )
    return items


def _nse_annexure_triple_totals(text: str) -> dict[str, float | None]:
    """OCR often splits NSE annexure headers from values; recover W/O+tax+inclusive triples."""
    out: dict[str, float | None] = {"subtotal": None, "grand_total": None, "tax_total": None}
    for m in re.finditer(rf"{_MONEY_AMT}\s+{_MONEY_AMT}\s+{_MONEY_AMT}", text):
        a = _parse_amount(m.group(1))
        b = _parse_amount(m.group(2))
        c = _parse_amount(m.group(3))
        if not a or not b or not c:
            continue
        if a < 1_000_000 or c < a:
            continue
        # Inclusive ≈ without-tax + tax (allow rounding / octroi slack)
        if abs((a + b) - c) / max(c, 1.0) > 0.05:
            continue
        out["subtotal"] = a
        out["tax_total"] = b
        out["grand_total"] = c
        return out
    return out


def _nse_totals_from_text(text: str) -> dict[str, float | None]:
    """Pull SubTotal / Total / Total Inclusive from NSE Order Indent + annexures."""
    out: dict[str, float | None] = {"subtotal": None, "grand_total": None, "tax_total": None}
    # Prefer annexure "Total Inclusive (INR)" over bare page-1 Total
    _cur = r"(?:\(?\s*(?:INR|Rs\.?|₹)\s*\)?)?"
    inclusive = re.search(
        rf"(?i)total\s*inclusive(?:\s*\([^)]*\))?\s*:?\s*{_cur}\s*{_MONEY_AMT}",
        text,
    )
    if inclusive:
        amt = _parse_amount(inclusive.group(1))
        if amt and amt >= 1_000:
            out["grand_total"] = amt
    incl_tax = re.search(
        rf"(?i)total\s*(?:amount\s*)?(?:including|incl\.?)\s*(?:of\s*)?(?:tax(?:es)?|gst)\s*"
        rf":?\s*{_cur}\s*{_MONEY_AMT}",
        text,
    )
    if out["grand_total"] is None and incl_tax:
        amt = _parse_amount(incl_tax.group(1))
        if amt and amt >= 1_000:
            out["grand_total"] = amt

    sub = re.search(
        rf"(?i)(?:SubTotal|total\s*(?:w/?o|without|excl(?:uding)?)\s*(?:taxes|tax|gst))"
        rf"\s*:?\s*{_cur}\s*{_MONEY_AMT}",
        text,
    )
    if sub:
        amt = _parse_amount(sub.group(1))
        if amt and amt >= 1_000:
            out["subtotal"] = amt
    tax = re.search(
        rf"(?i)(?:taxes?\s+and\s+octroi|tax\s*total|total\s*tax(?:es)?)\s*:?\s*"
        rf"{_cur}\s*{_MONEY_AMT}",
        text,
    )
    if tax:
        amt = _parse_amount(tax.group(1))
        if amt and amt > 0:
            out["tax_total"] = amt

    # Broken table layout: labels on one block, "4,75,00,000  85,50,000  5,60,50,000" elsewhere
    if out["grand_total"] is None or out["subtotal"] is None:
        triple = _nse_annexure_triple_totals(text)
        if out["grand_total"] is None and triple.get("grand_total") is not None:
            out["grand_total"] = triple["grand_total"]
        if out["subtotal"] is None and triple.get("subtotal") is not None:
            out["subtotal"] = triple["subtotal"]
        if out["tax_total"] is None and triple.get("tax_total") is not None:
            out["tax_total"] = triple["tax_total"]

    if out["grand_total"] is None:
        tot = re.search(
            rf"(?i)(?:^|\n)\s*Total\s*:?\s*{_MONEY_AMT}",
            text,
        )
        if tot:
            amt = _parse_amount(tot.group(1))
            if amt and amt >= 1_000:
                out["grand_total"] = amt
    return out


def _lines_from_tables(pdf: PdfDocument) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    auto_serial = 1
    last_bom_mapping: dict[str, int] | None = None
    last_bom_labels: list[str] | None = None

    for page in pdf.pages:
        for table in page.tables or []:
            if not table:
                continue

            width = max((len(r) for r in table), default=0)
            found = _find_header_row(table)
            mapping: dict[str, int] | None = None
            labels: list[str] | None = None
            start = 0
            is_bom = False

            if found:
                header_idx, labels = found
                if _is_sla_table(labels):
                    continue
                mapping = _column_map([c.lower() for c in labels])
                start = header_idx + 1
                is_bom = "sku" in mapping or "category" in mapping
                if is_bom:
                    last_bom_mapping = mapping
                    last_bom_labels = labels
            else:
                # Continuation BOM pages often lose the header row
                sample = [_norm(c) for c in (table[0] if table else [])]
                if (
                    last_bom_mapping
                    and last_bom_labels
                    and width >= 3
                    and _looks_like_bom_row(sample + [""] * 4, last_bom_mapping)
                ):
                    mapping = last_bom_mapping
                    labels = last_bom_labels
                    start = 0
                    is_bom = True
                elif width >= 4 and any(
                    _PART_CODE_RE.match(_norm(r[2]).replace(" ", ""))
                    for r in table[:5]
                    if len(r) > 2 and _norm(r[2])
                ):
                    mapping = _default_bom_mapping(width)
                    labels = _default_bom_labels(width)
                    start = 0
                    is_bom = True
                    last_bom_mapping = mapping
                    last_bom_labels = labels
                else:
                    # Airtel-style fallback only when first cell looks like a serial
                    first = _norm(table[0][0]) if table and table[0] else ""
                    if re.match(r"^\d+$", first) and width >= 5:
                        mapping = _default_airtel_mapping(width)
                        labels = _default_airtel_labels(width)
                        start = 0
                    else:
                        continue

            if not mapping or "desc" not in mapping or not labels:
                continue

            for row in table[start:]:
                raw_cells = [str(c or "") for c in row]
                cells = [_norm(c) for c in raw_cells]
                if not any(cells):
                    continue
                # Section banners in BOM (Software / Service)
                if len([c for c in cells if c]) == 1 and _SKIP_DESC.search(cells[0] if cells else ""):
                    continue
                if not _is_line_row(cells, mapping):
                    continue

                desc_i = mapping["desc"]
                sno_i = mapping.get("sno", 0)
                uom_i = mapping.get("uom")
                # Delivery / Need By often lives in an unmapped column next to qty
                delivery_i = None
                for i, lab in enumerate(labels):
                    if re.search(r"(?i)delivery|need\s*by", lab or ""):
                        delivery_i = i
                        break

                raw_desc = raw_cells[desc_i] if desc_i < len(raw_cells) else ""
                raw_sno = raw_cells[sno_i] if sno_i < len(raw_cells) else ""
                raw_uom = raw_cells[uom_i] if uom_i is not None and uom_i < len(raw_cells) else ""
                raw_delivery = (
                    raw_cells[delivery_i]
                    if delivery_i is not None and delivery_i < len(raw_cells)
                    else ""
                )
                raw_qty = (
                    raw_cells[mapping["qty"]]
                    if "qty" in mapping and mapping["qty"] < len(raw_cells)
                    else ""
                )
                raw_price = (
                    raw_cells[mapping["price"]]
                    if "price" in mapping and mapping["price"] < len(raw_cells)
                    else ""
                )
                raw_total = (
                    raw_cells[mapping["total"]]
                    if "total" in mapping and mapping["total"] < len(raw_cells)
                    else ""
                )

                split_rows = _split_merged_line_values(
                    raw_sno, raw_desc, raw_delivery, raw_uom, raw_qty, raw_price, raw_total
                )
                if not split_rows:
                    split_rows = [[raw_sno, raw_desc, raw_delivery, raw_uom, raw_qty, raw_price, raw_total]]

                for parts in split_rows:
                    sno_raw, part_desc, part_delivery, part_uom, part_qty, part_price, part_total = parts
                    description, desc_extras = _clean_description(_norm(part_desc))
                    if not description:
                        continue
                    if _SKIP_DESC.search(description) or _SKIP_DESC_CONTAINS.search(description):
                        continue

                    try:
                        serial_no = int(re.sub(r"\D", "", sno_raw) or auto_serial)
                    except ValueError:
                        serial_no = auto_serial

                    desc_key = re.sub(r"\s+", " ", description.lower())[:100]
                    key = f"{serial_no}:{desc_key}"
                    if key in seen:
                        continue
                    seen.add(key)

                    extras = dict(desc_extras)
                    if part_uom.strip():
                        extras["UOM"] = _norm(part_uom)
                    if part_delivery.strip():
                        extras["Need By / Activity End Date"] = _norm(part_delivery)
                        extras["Delivery Date"] = _norm(part_delivery)

                    # Keep other mapped extras from the full (possibly merged) row once
                    cells_for_extras = list(cells)
                    cells_for_extras[desc_i] = _norm(part_desc)
                    row_extras = _row_extra_fields(cells_for_extras, labels, mapping)
                    for k, v in row_extras.items():
                        extras.setdefault(k, v)
                    # Prefer split delivery/uom over merged "date1 date2"
                    if part_delivery.strip():
                        extras["Need By / Activity End Date"] = _norm(part_delivery)
                        extras["Delivery Date"] = _norm(part_delivery)
                    if part_uom.strip():
                        extras["UOM"] = _norm(part_uom)
                    # Drop merged serial leftovers like "1 2"
                    if " " in str(extras.get("Sr No") or ""):
                        extras.pop("Sr No", None)

                    items.append(
                        {
                            "serial_no": serial_no,
                            "description": description,
                            "product_details": None,
                            "quantity": _parse_amount(part_qty),
                            "unit_price": _parse_amount(part_price),
                            "line_total": _parse_amount(part_total),
                            "tax": None,
                            "source_page": page.page_number,
                            "extra_fields": extras,
                        }
                    )
                    auto_serial += 1
    return items


def _resolve_po_number(text: str) -> str | None:
    # NSE "Function PO Number: 2526NSCCLIT270" (before generic Purchase Order prose)
    nse_fn = _first_group(_PO_NSE_FUNCTION_RE, text)
    if nse_fn:
        return nse_fn.strip()
    # Prefer explicit Contract No. over bare GEMC hits in experience / multi-PO lists
    gemc = _first_group(_PO_GEMC_RE, text)
    if not gemc:
        # Skip experience catalogs that only list many POs in a summary table
        is_catalog = bool(
            re.search(
                r"(?i)Purchase\s+Order\s+No\.?\s*&?\s*Date|Brief\s+Description\s+of\s+Project|"
                r"All\s+Po\s+copies|Name\s+of\s+Project",
                text,
            )
        ) and not re.search(r"(?i)Product\s*Name\s*:", text)
        if not is_catalog:
            gemc = _first_group(_PO_GEMC_ANY_RE, text)
    if gemc:
        return gemc.upper().replace("_", "-")
    nse = _first_group(_PO_NSE_RE, text)
    if nse:
        return re.sub(r"\s+", " ", nse).strip()
    basl = _first_group(_PO_BASL_RE, text)
    if basl:
        return basl.strip()
    lmc = _first_group(_PO_LMC_RE, text)
    if lmc:
        return lmc.strip()
    raw = _first_group(_PO_NUMBER_RE, text)
    if not raw:
        # Bare long numeric PO (Pearl / SAP style)
        m = re.search(r"(?i)\bPO\s*(?:NO|NUMBER)?\s*[:\-]?\s*(\d{7,})\b", text)
        if m:
            return m.group(1)
        return None
    # Avoid capturing filename-like junk / prose fragments
    cleaned = re.sub(r"\s+", " ", raw).strip()
    if len(cleaned) > 80 or "masked" in cleaned.lower():
        return None
    if re.search(r"(?i)^(copy|invoice|along|with|page|date|details?)$", cleaned):
        return None
    if " " in cleaned and not re.search(r"(?i)BASL|NSEIL|GEMC|LMC/", cleaned):
        # Likely grabbed a sentence; keep only token with digits
        token = next((t for t in cleaned.split() if re.search(r"\d{5,}", t)), None)
        return token
    return cleaned


def heuristic_extract_from_pdf(pdf: PdfDocument) -> dict[str, Any]:
    """Extract whatever fields are visible in text/tables without an LLM."""
    from app.services.accuracy_boost import (  # noqa: PLC0415
        detect_po_template,
        parse_amount_in_words,
        synthesize_lines_from_text,
    )

    full_text = "\n".join(p.text or "" for p in pdf.pages)
    template = detect_po_template(full_text, pdf.file_path.name if pdf.file_path else None)
    currency_match = _CURRENCY_RE.search(full_text)
    currency = None
    if currency_match:
        raw = currency_match.group(1)
        currency = "INR" if "rupee" in raw.lower() else raw.upper()

    extras = _header_extras_from_text(full_text)
    po_date = extras.pop("PO Date", None) or extras.pop("Order Date", None) or None
    if not po_date:
        gen = re.search(
            r"(?i)(?:Generated|Issued|Document|Order|PO|Invoice)\s*Date\s*[:|]?\s*"
            r"(\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}"
            r"|\d{1,2}[-/.][A-Za-z]{3}[-/.]\d{2,4}"
            r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
            r"|\d{4}[-/.]\d{1,2}[-/.]\d{1,2})",
            full_text,
        )
        if gen:
            po_date = gen.group(1)
            extras.setdefault("Document Date", po_date)
    if not po_date:
        # Hero-style: value appears before the Date label in extracted text
        hero = re.search(
            r"(?i)Purchase\s+Order\s+No\.?\s*:?\s*(?:\n|\r|\s)*"
            r"(\d{1,2}\.\d{1,2}\.\d{4})",
            full_text,
        )
        if hero:
            po_date = hero.group(1)
            extras.setdefault("PO Date", po_date)
    if extras.get("Currency") and not currency:
        cur = extras["Currency"]
        currency = "INR" if "rupee" in cur.lower() else cur
    if not currency and re.search(r"(?i)Product\s*Details|Contract\s*No.*GEMC", full_text):
        currency = "INR"

    vendor = extras.get("Partner Name") or _supplier_name_from_text(full_text)
    customer = _customer_from_text(full_text)
    if customer and "Customer" not in extras:
        extras["Customer"] = customer
    if customer and "Bill To" not in extras:
        extras["Bill To"] = customer
    if vendor and "Partner Name" not in extras:
        extras["Partner Name"] = vendor
    # Drop mis-captured Contact Person values that are just the next label
    contact = extras.get("Contact Person")
    if contact and re.search(r"(?i)^(payment|delivery|supplier|billing|currency)", contact):
        extras.pop("Contact Person", None)

    header = {
        "po_number": _resolve_po_number(full_text),
        "customer_name": customer,
        "vendor_name": vendor,
        "bidder_name": None,
        "po_date": po_date,
        "currency": currency,
        "subtotal": None,
        "tax_total": None,
        "grand_total": _parse_amount(_first_group(_AMOUNT_RE, full_text)),
        "terms_text": _terms_from_text(full_text),
        "extra_fields": extras,
    }

    # GeM contracts: parse Product Name blocks from text (tables are unreliable)
    gem_items = _gem_product_lines_from_text(full_text)
    simple_items = _simple_order_detail_lines(full_text)
    is_nse = template == "NSE" or bool(re.search(r"(?i)PO-NSEIL|Order\s+Indent", full_text))

    # NSE Order Indent: commercial page-1 line(s) only — never dump technical BOM
    if is_nse:
        page1 = pdf.pages[0].text if pdf.pages else ""
        line_items = _nse_commercial_lines_from_text(page1 or full_text[:5000], 1)
        # Scan full text too — Total Inclusive often lives on annexure pages
        nse_tot = _nse_totals_from_text(full_text)
        page1_tot = _nse_totals_from_text(page1 or full_text[:5000])
        if nse_tot.get("subtotal") is None and page1_tot.get("subtotal") is not None:
            nse_tot["subtotal"] = page1_tot["subtotal"]
        if nse_tot.get("grand_total") is None and page1_tot.get("grand_total") is not None:
            nse_tot["grand_total"] = page1_tot["grand_total"]
        if nse_tot.get("tax_total") is None and page1_tot.get("tax_total") is not None:
            nse_tot["tax_total"] = page1_tot["tax_total"]
        if nse_tot.get("subtotal") is not None:
            header["subtotal"] = nse_tot["subtotal"]
        if nse_tot.get("tax_total") is not None:
            header["tax_total"] = nse_tot["tax_total"]
        if nse_tot.get("grand_total") is not None:
            header["grand_total"] = nse_tot["grand_total"]
        # Note BOM exists in PDF without treating parts as PO lines
        bom_hint = re.search(r"(?i)Technical\s+BOM|PowerEdge|BOM\s+will\s+be|Bill\s+of\s+Materials", full_text)
        if bom_hint:
            header.setdefault("extra_fields", {})
            if isinstance(header["extra_fields"], dict):
                header["extra_fields"]["Technical BOM"] = (
                    "Present in PDF annex — not listed as commercial line items"
                )
    else:
        line_items = _lines_from_tables(pdf)
        if gem_items:
            line_items = gem_items
        elif simple_items and (
            not line_items
            or len(simple_items) >= len(line_items)
            or all(not (x.get("description") or "").strip() for x in line_items)
        ):
            line_items = simple_items

    # Template / text synthesis when tables yielded nothing usable
    if not line_items:
        synth = synthesize_lines_from_text(full_text, template=template)
        if synth:
            line_items = synth

    # Drop empty / junk lines that would render as N/A in the UI
    line_items = [
        li
        for li in line_items
        if (li.get("description") or "").strip()
        and len((li.get("description") or "").strip()) >= 3
        and not re.match(
            r"(?i)^(brand|brand type|catalogue status|selling as|category name)\b",
            (li.get("description") or "").strip(),
        )
    ]
    # GeM total
    tot = re.search(
        r"(?i)Total\s*Order\s*Value\s*(?:\(in\s*INR\))?\s*([\d,]+(?:\.\d+)?)",
        full_text,
    )
    if tot:
        header["grand_total"] = _parse_amount(tot.group(1))
    # Amount in words when numeric grand total still blank
    if header.get("grand_total") is None:
        words_amt = parse_amount_in_words(full_text)
        if words_amt is not None:
            header["grand_total"] = words_amt
            extras.setdefault("Grand Total (from words)", words_amt)
    # Derive subtotal from line totals when blank
    if header.get("subtotal") is None and line_items:
        sums = [
            float(li["line_total"])
            for li in line_items
            if isinstance(li.get("line_total"), (int, float)) and li["line_total"]
        ]
        if sums:
            header["subtotal"] = float(sum(sums))
            if header.get("grand_total") is None:
                header["grand_total"] = header["subtotal"]
    for idx, li in enumerate(line_items, start=1):
        if li.get("serial_no") is None:
            li["serial_no"] = idx
    extras.setdefault("PO Template", template)
    header["extra_fields"] = extras
    return {
        "sha256": pdf.sha256,
        "filename": pdf.file_path.name,
        "page_count": pdf.page_count,
        "is_scanned": pdf.is_scanned,
        "header": header,
        "line_items": line_items,
        "source_text": full_text,
        "extraction_method": "heuristic",
        "po_template": template,
    }
