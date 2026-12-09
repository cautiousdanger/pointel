"""One-off re-ingest helper for a known upload path."""

from pathlib import Path

from app.core.db import SessionLocal
from app.services.ingestion import ingest_single_file


def main() -> None:
    path = Path(
        "/data/uploads/798634f174b14a3f99d4d217a9400c8e_15. PO001 -  Last Mile Care - DPDP Act.pdf"
    )
    print("exists", path.exists())
    db = SessionLocal()
    try:
        po = ingest_single_file(db, path)
        if po is None:
            print("result=None (duplicate?)")
            return
        print("po_id", po.id)
        print("po_number", po.po_number)
        print("status", po.extraction_status)
        print("customer", po.customer_id)
        print("total", po.grand_total)
        print("lines", len(po.line_items or []))
        for li in (po.line_items or [])[:8]:
            print(" -", li.serial_no, (li.description or "")[:80], li.line_total)
    finally:
        db.close()


if __name__ == "__main__":
    main()
