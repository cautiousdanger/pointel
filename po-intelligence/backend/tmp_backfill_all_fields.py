"""Harvest + enrich all POs, then regenerate headed Excel for each."""

from __future__ import annotations

from app.core.db import SessionLocal
from app.models.po import PoMaster
from app.services.excel_per_po import generate_and_attach_excel
from app.services.extraction_enrich import enrich_po_row_from_source
from app.services.field_harvest import apply_harvest_to_po, harvest_fields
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
    vendor_codes = 0
    for po in rows:
        before_extras = dict(po.extra_fields or {})
        changed = enrich_po_row_from_source(po)
        if apply_harvest_to_po(po):
            changed = True
        if changed or dict(po.extra_fields or {}) != before_extras:
            db.add(po)
            db.commit()
            updated += 1
        extras = dict(po.extra_fields or {})
        vc = extras.get("Vendor Code") or extras.get("Partner Code") or extras.get("Supplier Code")
        if vc:
            vendor_codes += 1
            print("CODE", (po.po_number or "")[:55], "->", vc)
        print(
            "ROW",
            (po.po_number or "")[:50],
            "date=",
            po.po_date,
            "total=",
            po.grand_total,
            "extras=",
            sorted(k for k, v in extras.items() if v not in (None, ""))[:12],
        )
        try:
            generate_and_attach_excel(db, po)
            excel_ok += 1
        except Exception as exc:  # noqa: BLE001
            print("EXCEL_FAIL", po.po_number, exc)

    # Spot-check Hero
    for po in rows:
        if "2220007134" in str(po.po_number) or "Hero" in str(po.po_number):
            h = harvest_fields(po.source_text or "")
            print("HERO_HARVEST", h)

    print(
        {
            "total": len(rows),
            "updated": updated,
            "excel": excel_ok,
            "with_vendor_or_partner_code": vendor_codes,
        }
    )
    db.close()


if __name__ == "__main__":
    main()
