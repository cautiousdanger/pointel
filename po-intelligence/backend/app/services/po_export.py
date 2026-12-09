"""Export purchase orders to Excel, Word, and CSV for download.

Exports are document-driven: only fields present on the PO (including
extra_fields) are written — no fixed empty columns for missing data.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from openpyxl import Workbook
from docx import Document as WordDocument
from docx.shared import Pt

from app.models.po import PoLineItem, PoMaster

ExportFormat = Literal["xlsx", "docx", "csv"]


def _val(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _has(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        s = value.strip()
        return bool(s) and s not in {"-", "—", "N/A", "null"} and set(s) != {"*"}
    return True


def _categories(po: PoMaster) -> str:
    names = sorted(
        {
            m.category.name
            for m in (po.technology_maps or [])
            if m.category is not None and m.category.name
        }
    )
    return ", ".join(names)


def _header_pairs(po: PoMaster) -> list[tuple[str, Any]]:
    """Core + document-specific header fields that actually have values."""
    vendor = po.vendor.name if po.vendor and po.vendor.name else ""
    customer = po.customer.name if po.customer else ""
    # Partner Name from document extras fills vendor when no linked vendor row
    extras_map = dict(po.extra_fields or {})
    if not vendor and _has(extras_map.get("Partner Name")):
        vendor = str(extras_map.get("Partner Name"))

    pairs: list[tuple[str, Any]] = [
        ("PO Number", po.po_number),
        ("Customer", customer),
        ("Vendor", vendor),
        ("Bidder", po.bidder_name),
        ("PO Date", po.po_date),
        ("Currency", po.currency),
        ("Subtotal", po.subtotal),
        ("Tax Total", po.tax_total),
        ("Grand Total", po.grand_total),
        ("Categories", _categories(po) or None),
        ("Terms", po.terms_text),
    ]
    seen = {k.lower() for k, v in pairs if _has(v)}
    for key, raw in (po.extra_fields or {}).items():
        if not _has(raw):
            continue
        if key.lower() in seen:
            continue
        pairs.append((str(key), raw))
        seen.add(key.lower())
    return [(k, v) for k, v in pairs if _has(v)]


def _line_extra_keys(items: list[PoLineItem]) -> list[str]:
    keys: list[str] = []
    seen: set[str] = set()
    for li in items:
        for k, v in (li.extra_fields or {}).items():
            if _has(v) and k not in seen:
                seen.add(k)
                keys.append(k)
    return keys


# Fixed Title Case headings for per-PO Excel (always written, even if blank).
PER_PO_MASTER_HEADERS: list[str] = [
    "PO ID",
    "PO Number",
    "Customer",
    "Vendor",
    "Bidder",
    "PO Date",
    "Currency",
    "Subtotal",
    "Tax Total",
    "Grand Total",
    "Extraction Status",
    "Confidence",
    "Categories",
    "Document ID",
    "Terms",
]

PER_PO_LINE_HEADERS: list[str] = [
    "PO ID",
    "PO Number",
    "Serial No",
    "Description",
    "Product Details",
    "Quantity",
    "Unit Price",
    "Line Total",
    "Tax",
    "Source Page",
]


def export_single_po_headed_xlsx(po: PoMaster) -> bytes:
    """One-PO workbook with fixed Title Case headings (blank cells kept)."""
    wb = Workbook()
    master = wb.active
    master.title = "PO_Master"
    lines = wb.create_sheet("Line_Items")

    extras = dict(po.extra_fields or {})
    extra_keys = [k for k, v in extras.items() if _has(v)]
    line_extra_keys = _line_extra_keys(list(po.line_items or []))

    master_headers = [*PER_PO_MASTER_HEADERS, *extra_keys]
    line_headers = [*PER_PO_LINE_HEADERS, *line_extra_keys]
    master.append(master_headers)
    lines.append(line_headers)

    vendor = po.vendor.name if po.vendor and po.vendor.name else ""
    if not vendor and _has(extras.get("Partner Name")):
        vendor = str(extras.get("Partner Name"))

    master.append(
        [
            po.id,
            po.po_number or "",
            po.customer.name if po.customer else "",
            vendor,
            po.bidder_name or "",
            _val(po.po_date),
            po.currency or "",
            _val(po.subtotal),
            _val(po.tax_total),
            _val(po.grand_total),
            po.extraction_status or "",
            _val(po.confidence),
            _categories(po),
            po.document_id or "",
            po.terms_text or "",
            *[_val(extras.get(k, "")) for k in extra_keys],
        ]
    )

    for li in po.line_items or []:
        li_extras = li.extra_fields or {}
        lines.append(
            [
                po.id,
                po.po_number or "",
                li.serial_no,
                li.description or "",
                li.product_details or "",
                _val(li.quantity),
                _val(li.unit_price),
                _val(li.line_total),
                _val(li.tax),
                li.source_page,
                *[_val(li_extras.get(k, "")) for k in line_extra_keys],
            ]
        )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_pos_to_xlsx(pos: list[PoMaster]) -> bytes:
    """Workbook with PO_Master + Line_Items sheets (dynamic columns)."""
    # Single-PO export always uses fixed Title Case headings for chat/Excel search.
    if len(pos) == 1:
        return export_single_po_headed_xlsx(pos[0])

    wb = Workbook()
    master = wb.active
    master.title = "PO_Master"
    lines = wb.create_sheet("Line_Items")

    # Collect union of header extra keys and line extra keys across POs
    header_extra_keys: list[str] = []
    line_extra_keys: list[str] = []
    seen_h: set[str] = set()
    seen_l: set[str] = set()
    for po in pos:
        for k, v in (po.extra_fields or {}).items():
            if _has(v) and k not in seen_h:
                seen_h.add(k)
                header_extra_keys.append(k)
        for k in _line_extra_keys(list(po.line_items or [])):
            if k not in seen_l:
                seen_l.add(k)
                line_extra_keys.append(k)

    master_headers = [
        "PO ID",
        "PO Number",
        "Customer",
        "Vendor",
        "Bidder",
        "PO Date",
        "Currency",
        "Subtotal",
        "Tax Total",
        "Grand Total",
        "Extraction Status",
        "Confidence",
        "Categories",
        "Document ID",
        *header_extra_keys,
    ]
    line_headers = [
        "PO ID",
        "PO Number",
        "Serial No",
        "Description",
        "Product Details",
        "Quantity",
        "Unit Price",
        "Line Total",
        "Tax",
        "Source Page",
        *line_extra_keys,
    ]
    master.append(master_headers)
    lines.append(line_headers)

    for po in pos:
        extras = po.extra_fields or {}
        vendor = po.vendor.name if po.vendor and po.vendor.name else ""
        if not vendor and _has(extras.get("Partner Name")):
            vendor = str(extras.get("Partner Name"))
        master.append(
            [
                po.id,
                po.po_number,
                po.customer.name if po.customer else "",
                vendor,
                po.bidder_name or "",
                _val(po.po_date),
                po.currency or "",
                _val(po.subtotal),
                _val(po.tax_total),
                _val(po.grand_total),
                po.extraction_status,
                _val(po.confidence),
                _categories(po),
                po.document_id or "",
                *[_val(extras.get(k, "")) for k in header_extra_keys],
            ]
        )
        for li in po.line_items or []:
            li_extras = li.extra_fields or {}
            lines.append(
                [
                    po.id,
                    po.po_number,
                    li.serial_no,
                    li.description or "",
                    li.product_details or "",
                    _val(li.quantity),
                    _val(li.unit_price),
                    _val(li.line_total),
                    _val(li.tax),
                    li.source_page,
                    *[_val(li_extras.get(k, "")) for k in line_extra_keys],
                ]
            )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

def export_pos_to_csv(pos: list[PoMaster]) -> bytes:
    """Flat CSV: one row per line item with document-specific columns."""
    line_extra_keys: list[str] = []
    seen_l: set[str] = set()
    header_extra_keys: list[str] = []
    seen_h: set[str] = set()
    for po in pos:
        for k, v in (po.extra_fields or {}).items():
            if _has(v) and k not in seen_h:
                seen_h.add(k)
                header_extra_keys.append(k)
        for k in _line_extra_keys(list(po.line_items or [])):
            if k not in seen_l:
                seen_l.add(k)
                line_extra_keys.append(k)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "po_number",
            "customer",
            "vendor",
            "po_date",
            "currency",
            "grand_total",
            "extraction_status",
            "categories",
            *header_extra_keys,
            "serial_no",
            "description",
            "product_details",
            "quantity",
            "unit_price",
            "line_total",
            "tax",
            "source_page",
            *line_extra_keys,
        ]
    )
    for po in pos:
        customer = po.customer.name if po.customer else ""
        hextras = po.extra_fields or {}
        vendor = po.vendor.name if po.vendor and po.vendor.name else ""
        if not vendor and _has(hextras.get("Partner Name")):
            vendor = str(hextras.get("Partner Name"))
        cats = _categories(po)
        items = list(po.line_items or [])
        header_vals = [
            po.po_number,
            customer,
            vendor,
            _val(po.po_date),
            po.currency or "",
            _val(po.grand_total),
            po.extraction_status,
            cats,
            *[_val(hextras.get(k, "")) for k in header_extra_keys],
        ]
        if not items:
            writer.writerow(
                header_vals
                + ["", "", "", "", "", "", "", ""]
                + [""] * len(line_extra_keys)
            )
            continue
        for li in items:
            li_extras = li.extra_fields or {}
            writer.writerow(
                header_vals
                + [
                    li.serial_no,
                    li.description or "",
                    li.product_details or "",
                    _val(li.quantity),
                    _val(li.unit_price),
                    _val(li.line_total),
                    _val(li.tax),
                    li.source_page,
                ]
                + [_val(li_extras.get(k, "")) for k in line_extra_keys]
            )
    return buf.getvalue().encode("utf-8-sig")


def export_pos_to_docx(pos: list[PoMaster]) -> bytes:
    """Word document with only fields found in each PO."""
    doc = WordDocument()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    for index, po in enumerate(pos):
        if index:
            doc.add_page_break()
        doc.add_heading(f"Purchase Order {po.po_number}", level=1)
        for label, value in _header_pairs(po):
            if label == "Terms":
                doc.add_heading("Terms", level=2)
                doc.add_paragraph(str(value))
            else:
                doc.add_paragraph(f"{label}: {_val(value)}")

        doc.add_heading("Line Items", level=2)
        items = list(po.line_items or [])
        if not items:
            doc.add_paragraph("No line items.")
            continue

        extra_keys = _line_extra_keys(items)
        col_names = ["#", "Description", "Qty", "Unit Price", "Line Total", *extra_keys]
        table = doc.add_table(rows=1, cols=len(col_names))
        table.style = "Table Grid"
        hdr = table.rows[0].cells
        for i, name in enumerate(col_names):
            hdr[i].text = name
        for li in items:
            row = table.add_row().cells
            row[0].text = str(li.serial_no or "")
            desc = li.description or ""
            if li.product_details:
                desc = f"{desc}\n{li.product_details}".strip()
            row[1].text = desc
            row[2].text = str(_val(li.quantity)) if _has(li.quantity) else ""
            row[3].text = str(_val(li.unit_price)) if _has(li.unit_price) else ""
            row[4].text = str(_val(li.line_total)) if _has(li.line_total) else ""
            li_extras = li.extra_fields or {}
            for i, key in enumerate(extra_keys):
                row[5 + i].text = str(_val(li_extras.get(key, "")))

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def export_pos(pos: list[PoMaster], fmt: ExportFormat) -> tuple[bytes, str, str]:
    """Return (content, media_type, filename_suffix)."""
    if fmt == "xlsx":
        return export_pos_to_xlsx(pos), (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ), "xlsx"
    if fmt == "docx":
        return export_pos_to_docx(pos), (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ), "docx"
    if fmt == "csv":
        return export_pos_to_csv(pos), "text/csv; charset=utf-8", "csv"
    raise ValueError(f"Unsupported format: {fmt}")


# --- Combined Drive/all-POs flat workbook (one row per PO) ---

_NA = "NA"

_COMBINED_CORE_HEADERS: list[str] = [
    "PO Number",
    "Customer Name",
    "Year",
    "Vendor Name",
    "Vendor Code",
    "Contact Person",
    "Contact Number",
    "Currency",
    "Bid Value Without Tax",
    "Tax Total",
    "Bid Value With Tax",
    "Item Count",
    "Item Description",
    "Quantity",
    "Unit",
    "Unit Price",
    "Line Total",
    "Line Tax",
    "Categories",
]

_VENDOR_CODE_KEYS = ("Vendor Code", "Partner Code", "Supplier Code", "vendor_code")
_CONTACT_PERSON_KEYS = (
    "Contact Person",
    "Buyer Name",
    "Buyer Contact Person",
    "Authorized Signatory",
)
_CONTACT_NUMBER_KEYS = (
    "Phone",
    "Phone Number",
    "Tel",
    "Telephone",
    "Mobile",
    "Contact Number",
    "Buyer Phone",
)
_CUSTOMER_KEYS = ("Customer", "Bill To", "Organisation Name", "Organization Name")
_WITHOUT_TAX_KEYS = (
    "Net Value",
    "Subtotal",
    "Taxable Value",
    "Basic Value",
    "Net Amount",
    "Total Without Tax",
)
_WITH_TAX_KEYS = (
    "Grand Total",
    "Total Inclusive",
    "Total Amount Including Tax",
    "Total Order Value",
    "Bid Value",
    "Total Po Value",
    "Total Purchase Order Value",
    "Document Amount (INR)",
)
_TAX_KEYS = ("Tax Total", "Tax Amount", "GST Amount", "Vat", "VAT")
_UNIT_KEYS = ("UOM", "Unit", "Uom", "Unit Of Measure")

# Useful non-amount extras kept even if rare
_OTHER_KEEP_KEYS = {
    "Address",
    "Bill To Address",
    "Ship To Address",
    "GST Number",
    "GSTN",
    "Gstin",
    "PAN Number",
    "Email",
    "Email 2",
    "Email Id",
    "Buyer Email",
    "Payment Terms",
    "Delivery Date",
    "PO Date",
    "Order Date",
    "Contract Date",
    "PO Template",
    "HSN/SAC code",
    "HSN/SAC",
    "Brand",
    "Category",
    "Product Name",
    "Material",
    "Item Code",
    "Need By / Activity End Date",
    "Partner Code",
    "Supplier Code",
    "Vendor Code",
    "PO Reference",
    "Order Number",
    "Contract No",
}

_AMOUNT_KEY_RE = re.compile(
    r"(?i)\b(value|total|amount|price|bid|tax|vat|net|cess|inclusive|subtotal|grand)\b"
)
_AMOUNT_SKIP_RE = re.compile(r"(?i)in\s*words|words\)|not\s*exceeding")
_SKIP_DYNAMIC_KEY_RE = re.compile(
    r"(?i)terms|condition|annexure|scope\s*of\s*work|warranty|specification|"
    r"corrigendum|escalation|authorization|certificate|benchmark|"
    r"performance\s+pursuant|additional\s*t&c|standard\s*t&c|"
    r"uploaded\s+to|verified\s+by|evaluated\s+by|criteria|mandatory|"
    r"availability\s+of|designation\s+of|manufacturer|imported\s+products|"
    r"non\s+return|end\s+user|mse\s+social|msme\s+registration|"
    r"transceiver|internal\s+storage|client\s+licenses|dry\s+heat|"
    r"hrs\s+at|deg\s+c|per\s+is|quadrant|catalogue\s+status"
)


def _na(value: Any) -> Any:
    """Excel cell: present values as-is, missing → NA."""
    if value is None:
        return _NA
    if isinstance(value, str):
        s = value.strip()
        if not s or s in {"-", "—", "N/A", "null", "None"} or set(s) == {"*"}:
            return _NA
        return s
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _parse_amount(value: Any) -> float | None:
    """Return a numeric amount, or None if the value is not a real number."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    if isinstance(value, str):
        s = value.strip()
        if not s or _AMOUNT_SKIP_RE.search(s):
            return None
        # Strip currency labels / Indian grouping
        cleaned = re.sub(r"(?i)\b(?:inr|rs\.?|₹)\b", "", s)
        cleaned = cleaned.replace(",", "").replace(" ", "")
        cleaned = re.sub(r"[^0-9.\-]", "", cleaned)
        if not cleaned or cleaned in {".", "-", "-."}:
            return None
        try:
            return float(cleaned)
        except ValueError:
            return None
    return None


def _extras_first(extras: dict[str, Any], keys: tuple[str, ...] | list[str]) -> Any:
    for key in keys:
        if key in extras and _has(extras.get(key)):
            return extras.get(key)
    # Case-insensitive exact key match only (avoid "Total Po Value" ≈ "… In Words")
    lower_map = {str(k).lower(): v for k, v in extras.items()}
    for key in keys:
        val = lower_map.get(key.lower())
        if _has(val):
            return val
    return None


def _is_amount_key(key: str) -> bool:
    return bool(_AMOUNT_KEY_RE.search(key or ""))


def _is_skip_dynamic_key(key: str) -> bool:
    if not key or not str(key).strip():
        return True
    if _SKIP_DYNAMIC_KEY_RE.search(key):
        return True
    # Drop huge OCR noise / fragment labels
    if len(str(key)) > 60:
        return True
    return False


def _customer_name(po: PoMaster) -> Any:
    if po.customer and po.customer.name:
        return po.customer.name
    extras = dict(po.extra_fields or {})
    return _extras_first(extras, _CUSTOMER_KEYS)


def _vendor_name(po: PoMaster) -> Any:
    if po.vendor and po.vendor.name:
        return po.vendor.name
    extras = dict(po.extra_fields or {})
    return _extras_first(extras, ("Partner Name", "Vendor", "Company Name", "Seller"))


def _vendor_code(po: PoMaster) -> Any:
    return _extras_first(dict(po.extra_fields or {}), _VENDOR_CODE_KEYS)


def _contact_person(po: PoMaster) -> Any:
    val = _extras_first(dict(po.extra_fields or {}), _CONTACT_PERSON_KEYS)
    if not _has(val):
        return None
    text = str(val).strip()
    vendor = _vendor_name(po)
    # Extraction sometimes copies vendor/partner into Contact Person
    if vendor and text.lower() == str(vendor).strip().lower():
        return None
    if re.search(r"(?i)\b(cache\s*(digitech|technologies)|pvt\.?\s*ltd)\b", text):
        return None
    return text


def _contact_number(po: PoMaster) -> Any:
    return _extras_first(dict(po.extra_fields or {}), _CONTACT_NUMBER_KEYS)


def _year_of(po: PoMaster) -> Any:
    if po.po_date:
        return po.po_date.year
    extras = dict(po.extra_fields or {})
    for key in ("PO Date", "Po Date", "Order Date", "Document Date", "Contract Date", "Date"):
        raw = extras.get(key)
        if not _has(raw):
            continue
        text = str(raw)
        m = re.search(r"(20\d{2}|19\d{2})", text)
        if m:
            return int(m.group(1))
    return None


def _amount_without_tax(po: PoMaster) -> Any:
    parsed = _parse_amount(po.subtotal)
    if parsed is not None:
        return parsed
    return _parse_amount(_extras_first(dict(po.extra_fields or {}), _WITHOUT_TAX_KEYS))


def _amount_with_tax(po: PoMaster) -> Any:
    parsed = _parse_amount(po.grand_total)
    if parsed is not None:
        return parsed
    return _parse_amount(_extras_first(dict(po.extra_fields or {}), _WITH_TAX_KEYS))


def _tax_total(po: PoMaster) -> Any:
    parsed = _parse_amount(po.tax_total)
    if parsed is not None:
        return parsed
    return _parse_amount(_extras_first(dict(po.extra_fields or {}), _TAX_KEYS))


def _line_unit(li: PoLineItem) -> Any:
    return _extras_first(dict(li.extra_fields or {}), _UNIT_KEYS)


def _line_description(li: PoLineItem) -> Any:
    desc = (li.description or "").strip()
    details = (li.product_details or "").strip()
    if desc and details and details.lower() not in desc.lower():
        return f"{desc} | {details}"
    return desc or details or None


def _collect_dynamic_keys(pos: list[PoMaster]) -> tuple[list[str], list[str]]:
    """Return (amount_headers, other_headers) from extras across all POs/lines."""
    reserved = {h.lower() for h in _COMBINED_CORE_HEADERS}
    reserved.update(k.lower() for k in _VENDOR_CODE_KEYS)
    reserved.update(k.lower() for k in _CONTACT_PERSON_KEYS)
    reserved.update(k.lower() for k in _CONTACT_NUMBER_KEYS)
    reserved.update(k.lower() for k in _CUSTOMER_KEYS)
    reserved.update(k.lower() for k in _WITHOUT_TAX_KEYS)
    reserved.update(k.lower() for k in _WITH_TAX_KEYS)
    reserved.update(k.lower() for k in _TAX_KEYS)
    reserved.update(k.lower() for k in _UNIT_KEYS)
    reserved.update(
        {
            "partner name",
            "vendor",
            "company name",
            "seller",
            "po date",
            "po number",
            "currency",
            "subtotal",
            "grand total",
            "tax total",
            "uom",
            "net value",
            "total without tax",
        }
    )

    amount_counts: dict[str, int] = {}
    other_counts: dict[str, int] = {}
    amount_labels: dict[str, str] = {}
    other_labels: dict[str, str] = {}

    def _consider(key: str, *, from_line: bool = False) -> None:
        if _is_skip_dynamic_key(key):
            return
        low = key.lower()
        if low in reserved:
            return
        keep_named = key in _OTHER_KEEP_KEYS or low in {k.lower() for k in _OTHER_KEEP_KEYS}
        if _is_amount_key(key):
            if _AMOUNT_SKIP_RE.search(key):
                return
            amount_counts[low] = amount_counts.get(low, 0) + 1
            amount_labels.setdefault(low, key)
            return
        if keep_named or from_line:
            other_counts[low] = other_counts.get(low, 0) + 1
            other_labels.setdefault(low, key)

    for po in pos:
        for key, val in (po.extra_fields or {}).items():
            if not _has(val):
                continue
            if isinstance(val, str) and len(val) > 120:
                continue
            _consider(str(key))
        for li in po.line_items or []:
            for key, val in (li.extra_fields or {}).items():
                if not _has(val):
                    continue
                if isinstance(val, str) and len(val) > 120:
                    continue
                _consider(str(key), from_line=True)

    # Amounts: keep if seen 2+ times (or clearly numeric total fields)
    amount_keys = [
        amount_labels[k]
        for k, n in sorted(amount_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        if n >= 2 or amount_labels[k] in _OTHER_KEEP_KEYS
    ]
    # Other: keep whitelist hits, or line fields seen 2+
    keep_lower = {k.lower() for k in _OTHER_KEEP_KEYS}
    other_keys = [
        other_labels[k]
        for k, n in sorted(other_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        if k in keep_lower or n >= 2
    ]
    return amount_keys, other_keys


def _join_parts(parts: list[Any], *, numbered: bool = False) -> Any:
    """Join non-empty line values into one cell; None if nothing useful."""
    cleaned: list[str] = []
    for part in parts:
        if not _has(part):
            continue
        text = str(_val(part)).strip()
        if not text or text in {_NA, "-", "—"}:
            continue
        cleaned.append(text)
    if not cleaned:
        return None
    if numbered and len(cleaned) > 1:
        return " | ".join(f"{i}) {t}" for i, t in enumerate(cleaned, start=1))
    return " | ".join(cleaned)


def export_all_pos_combined_xlsx(pos: list[PoMaster]) -> bytes:
    """One worksheet, one row per PO. Line items merged into single cells. Missing → NA.

    Columns cover customer, year, vendor, vendor code, bid values with/without tax,
    item description/qty/unit, PO number, contact person/number, plus other amount
    and info fields as separate headed columns.
    """
    amount_keys, other_keys = _collect_dynamic_keys(pos)
    headers = [*_COMBINED_CORE_HEADERS, *amount_keys, *other_keys]

    wb = Workbook()
    sheet = wb.active
    sheet.title = "All_POs"
    sheet.append(headers)

    for po in pos:
        extras = dict(po.extra_fields or {})
        cats = _categories(po)
        items = list(po.line_items or [])

        # Merge line extras into header extras (first non-empty wins for amounts;
        # join distinct values for other keys).
        merged = dict(extras)
        other_joined: dict[str, list[Any]] = {k: [] for k in other_keys}
        for li in items:
            for k, v in (li.extra_fields or {}).items():
                if not _has(v):
                    continue
                if k in amount_keys:
                    if not _has(merged.get(k)):
                        merged[k] = v
                elif k in other_joined:
                    other_joined[k].append(v)
                elif k not in merged:
                    merged[k] = v

        amount_vals = [_na(_parse_amount(merged.get(k))) for k in amount_keys]
        other_vals: list[Any] = []
        for key in other_keys:
            if other_joined.get(key):
                other_vals.append(_na(_join_parts(other_joined[key])))
            else:
                other_vals.append(_na(merged.get(key)))

        sheet.append(
            [
                _na(po.po_number),
                _na(_customer_name(po)),
                _na(_year_of(po)),
                _na(_vendor_name(po)),
                _na(_vendor_code(po)),
                _na(_contact_person(po)),
                _na(_contact_number(po)),
                _na(po.currency or extras.get("Currency")),
                _na(_amount_without_tax(po)),
                _na(_tax_total(po)),
                _na(_amount_with_tax(po)),
                len(items) if items else _NA,
                _na(_join_parts([_line_description(li) for li in items], numbered=True)),
                _na(_join_parts([li.quantity for li in items])),
                _na(_join_parts([_line_unit(li) for li in items])),
                _na(_join_parts([li.unit_price for li in items])),
                _na(_join_parts([li.line_total for li in items])),
                _na(_join_parts([li.tax for li in items])),
                _na(cats or None),
                *amount_vals,
                *other_vals,
            ]
        )

    # Freeze header + basic column widths
    sheet.freeze_panes = "A2"
    for col in range(1, min(len(headers), 20) + 1):
        sheet.column_dimensions[sheet.cell(row=1, column=col).column_letter].width = 18

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
