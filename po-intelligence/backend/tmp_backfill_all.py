"""Backfill all key fields from source_text for every PO and regenerate Excel."""

from __future__ import annotations

from app.core.db import SessionLocal
from app.models.po import PoMaster
from app.services.excel_per_po import generate_and_attach_excel
from app.services.extraction_enrich import enrich_po_row_from_source
from sqlalchemy import select
from sqlalchemy.orm import joinedload


def main() -> None:
    db = SessionLocal()
    rows = db.scalars(
        select(PoMaster).options(
            joinedload(PoMaster.customer),
            joinedload(PoMaster.vendor),
            joinedload(PoMaster.line_items),
        )
    ).unique().all()

    updated = 0
    excel_ok = 0
    still_blank_amt: list[str] = []
    still_blank_date: list[str] = []

    for po in rows:
        before = (po.po_date, po.grand_total, po.subtotal, po.tax_total, po.currency)
        changed = enrich_po_row_from_source(po)
        after = (po.po_date, po.grand_total, po.subtotal, po.tax_total, po.currency)
        if changed or before != after:
            db.add(po)
            db.commit()
            updated += 1
            print(
                "UPDATED",
                (po.po_number or "")[:70],
                "date=",
                po.po_date,
                "total=",
                po.grand_total,
            )
        try:
            generate_and_attach_excel(db, po)
            excel_ok += 1
        except Exception as exc:  # noqa: BLE001
            print("EXCEL_FAIL", po.po_number, exc)
        if po.grand_total is None:
            still_blank_amt.append(str(po.po_number))
        if po.po_date is None:
            still_blank_date.append(str(po.po_number))

    print(
        {
            "total": len(rows),
            "rows_updated": updated,
            "excel_regenerated": excel_ok,
            "still_blank_amount": len(still_blank_amt),
            "still_blank_date": len(still_blank_date),
        }
    )
    if still_blank_amt:
        print("BLANK_AMT", still_blank_amt)
    if still_blank_date:
        print("BLANK_DATE", still_blank_date)
    db.close()


if __name__ == "__main__":
    main()
