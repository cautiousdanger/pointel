"""Backfill blank po_date from source_text (Order date / PO date) and refresh Excel."""

from __future__ import annotations

import re
from datetime import date

from app.core.db import SessionLocal
from app.models.po import PoMaster
from app.services.excel_per_po import generate_and_attach_excel
from app.services.extraction_enrich import enrich_po_row_from_source
from app.services.validator import parse_po_date
from sqlalchemy import select
from sqlalchemy.orm import joinedload

_ORDER_DATE_RE = re.compile(
    r"(?i)(?:order|po|document|invoice|generated|issued)?\s*date\s*[:|]?\s*"
    r"(\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}"
    r"|\d{1,2}[-/\.][A-Za-z]{3}[-/\.]\d{2,4}"
    r"|\d{1,2}[-/\.]\d{1,2}[-/\.]\d{2,4}"
    r"|\d{4}[-/\.]\d{1,2}[-/\.]\d{1,2})"
)

# Hero-style PDF text order: "Purchase Order No :\n29.08.2025\nDate :"
_PO_NO_THEN_DATE_RE = re.compile(
    r"(?i)Purchase\s+Order\s+No\.?\s*:?\s*"
    r"(?:\n|\r|\s)*"
    r"(\d{1,2}\.\d{1,2}\.\d{4})"
)


def main() -> None:
    db = SessionLocal()
    rows = db.scalars(
        select(PoMaster).options(
            joinedload(PoMaster.customer),
            joinedload(PoMaster.vendor),
            joinedload(PoMaster.line_items),
        )
    ).unique().all()
    filled = 0
    refreshed = 0
    for po in rows:
        before = po.po_date
        changed = enrich_po_row_from_source(po)
        if not po.po_date and po.source_text:
            raw_date = None
            m = _ORDER_DATE_RE.search(po.source_text)
            if m:
                raw_date = m.group(1)
            if not raw_date:
                m2 = _PO_NO_THEN_DATE_RE.search(po.source_text)
                if m2:
                    raw_date = m2.group(1)
            if raw_date:
                parsed = parse_po_date(raw_date)
                # Reject absurd future years from Need-By / warranty lines
                if parsed and parsed.year <= date.today().year + 1:
                    po.po_date = parsed
                    changed = True
        # Fix previously backfilled absurd future dates
        if po.po_date and po.po_date.year > date.today().year + 1 and po.source_text:
            m = _ORDER_DATE_RE.search(po.source_text)
            if m:
                parsed = parse_po_date(m.group(1))
                if parsed and parsed.year <= date.today().year + 1:
                    po.po_date = parsed
                    changed = True
                else:
                    po.po_date = None
                    changed = True
            else:
                po.po_date = None
                changed = True
        if po.po_date and po.po_date != before:
            filled += 1
            print("FILLED", po.po_number, "->", po.po_date)
        elif before and po.po_date != before:
            print("FIXED", po.po_number, before, "->", po.po_date)
            filled += 1
        if changed:
            db.add(po)
            db.commit()
            try:
                generate_and_attach_excel(db, po)
                refreshed += 1
            except Exception as exc:  # noqa: BLE001
                print("excel fail", po.po_number, exc)
    print({"filled_dates": filled, "excel_refreshed": refreshed, "total": len(rows)})
    db.close()


if __name__ == "__main__":
    main()
