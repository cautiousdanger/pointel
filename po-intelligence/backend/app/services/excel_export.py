"""Excel export for extracted and ingested PO data."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet


def _cell_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _write_headers(sheet: Worksheet, headers: list[str]) -> None:
    for col, header in enumerate(headers, start=1):
        sheet.cell(row=1, column=col, value=header)


def export_extractions_to_excel(
    records: list[dict[str, Any]],
    output_path: Path,
) -> Path:
    """Write PO_Master, Line_Items, and Review_Needed sheets."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    master = wb.active
    master.title = "PO_Master"
    line_sheet = wb.create_sheet("Line_Items")
    review_sheet = wb.create_sheet("Review_Needed")

    master_headers = [
        "filename",
        "sha256",
        "po_number",
        "customer_name",
        "vendor_name",
        "po_date",
        "currency",
        "subtotal",
        "tax_total",
        "grand_total",
        "validation_status",
        "confidence",
    ]
    line_headers = [
        "filename",
        "po_number",
        "serial_no",
        "description",
        "product_details",
        "quantity",
        "unit_price",
        "line_total",
        "tax",
        "source_page",
        "categories",
    ]
    review_headers = [
        "filename",
        "po_number",
        "validation_status",
        "confidence",
        "issues",
    ]

    _write_headers(master, master_headers)
    _write_headers(line_sheet, line_headers)
    _write_headers(review_sheet, review_headers)

    master_row = 2
    line_row = 2
    review_row = 2

    for record in records:
        header = record.get("header") or {}
        validation = record.get("validation") or {}
        filename = record.get("filename")
        po_number = header.get("po_number")
        categories_by_line = record.get("categories_by_line") or {}

        master_values = [
            filename,
            record.get("sha256"),
            po_number,
            header.get("customer_name"),
            header.get("vendor_name"),
            validation.get("parsed_po_date") or header.get("po_date"),
            header.get("currency"),
            header.get("subtotal"),
            header.get("tax_total"),
            header.get("grand_total"),
            validation.get("status"),
            validation.get("confidence"),
        ]
        for col, val in enumerate(master_values, start=1):
            master.cell(row=master_row, column=col, value=_cell_value(val))
        master_row += 1

        if validation.get("status") in ("needs_review", "failed"):
            review_vals = [
                filename,
                po_number,
                validation.get("status"),
                validation.get("confidence"),
                ", ".join(validation.get("issues") or []),
            ]
            for col, val in enumerate(review_vals, start=1):
                review_sheet.cell(row=review_row, column=col, value=_cell_value(val))
            review_row += 1

        for idx, line in enumerate(record.get("line_items") or []):
            cats = categories_by_line.get(idx) or categories_by_line.get(str(idx)) or []
            cat_names = ", ".join(
                c.get("name") if isinstance(c, dict) else getattr(c, "name", str(c)) for c in cats
            )
            line_vals = [
                filename,
                po_number,
                line.get("serial_no"),
                line.get("description"),
                line.get("product_details"),
                line.get("quantity"),
                line.get("unit_price"),
                line.get("line_total"),
                line.get("tax"),
                line.get("source_page"),
                cat_names,
            ]
            for col, val in enumerate(line_vals, start=1):
                line_sheet.cell(row=line_row, column=col, value=_cell_value(val))
            line_row += 1

    wb.save(output_path)
    return output_path