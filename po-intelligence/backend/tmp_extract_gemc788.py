"""Extract GEMC-511687788439189 from All Po copies and ingest it."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from app.core.db import SessionLocal
from app.services.heuristic_extract import (
    _customer_from_text,
    _gem_product_lines_from_text,
    _parse_amount,
    _supplier_name_from_text,
)
from app.services.ingestion import save_extraction
from app.services.pdf_reader import read_pdf
from app.services.validator import validate_extraction

TARGET = "GEMC-511687788439189"
SRC = Path("/data/uploads/62747a70c31d4127a115fe87b3246723_All Po copies 8003641.pdf")


def main() -> None:
    pdf = read_pdf(SRC)
    full = "\n".join(f"--- Page {pg.page_number} ---\n{pg.text or ''}" for pg in pdf.pages)
    parts = re.split(r"(?i)(?=Contract\s*No\s*:\s*GEMC-)", full)
    chunk = None
    for part in parts:
        m = re.search(r"(?i)Contract\s*No\s*:\s*(GEMC-\d+)", part)
        if m and m.group(1).upper() == TARGET:
            chunk = part
            break
    if not chunk:
        print("contract chunk not found")
        return

    items = _gem_product_lines_from_text(chunk)
    tot = re.search(
        r"(?i)Total\s*Order\s*Value\s*(?:\(in\s*INR\))?\s*([\d,]+(?:\.\d+)?)",
        chunk,
    )
    date_m = re.search(
        r"(?i)Generated\s*Date\s*[:|]?\s*(\d{1,2}[-/][A-Za-z]{3}[-/]\d{2,4})",
        chunk,
    )
    header = {
        "po_number": TARGET,
        "customer_name": _customer_from_text(chunk),
        "vendor_name": _supplier_name_from_text(chunk),
        "bidder_name": None,
        "po_date": date_m.group(1) if date_m else None,
        "currency": "INR",
        "subtotal": None,
        "tax_total": None,
        "grand_total": _parse_amount(tot.group(1)) if tot else None,
        "terms_text": None,
        "extra_fields": {"Contract No": TARGET, "Source": "All Po copies excerpt"},
    }
    print(
        "PO",
        TARGET,
        "cust",
        header["customer_name"],
        "vendor",
        header["vendor_name"],
        "total",
        header["grand_total"],
        "lines",
        len(items),
    )
    for li in items:
        print(
            "-",
            li.get("serial_no"),
            (li.get("description") or "")[:60],
            li.get("quantity"),
            li.get("line_total"),
        )
    if not items:
        print("no products parsed — abort")
        return

    # Stable pseudo-hash so re-runs replace this synthetic doc
    digest = hashlib.sha256(f"excerpt:{TARGET}:{SRC.name}".encode("utf-8")).hexdigest()
    extraction: dict[str, Any] = {
        "sha256": digest,
        "filename": f"{TARGET}_from_All_Po_copies.pdf",
        "page_count": pdf.page_count,
        "is_scanned": pdf.is_scanned,
        "header": header,
        "line_items": items,
        "source_text": chunk[:200_000],
        "extraction_method": "heuristic-excerpt",
    }
    validation = validate_extraction(extraction)
    db = SessionLocal()
    try:
        po = save_extraction(
            db,
            extraction,
            file_path=SRC,
            validation=validation,
            category_hits={},
            force_replace=True,
        )
        if po is None:
            print("save returned None")
        else:
            print("saved", po.po_number, "id", po.id, "lines", len(po.line_items or []))
    finally:
        db.close()


if __name__ == "__main__":
    main()
