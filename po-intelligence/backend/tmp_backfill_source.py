"""Backfill source_text from linked PDF files for existing POs (best effort)."""

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.db import SessionLocal
from app.models.po import PoMaster
from app.services.pdf_reader import read_pdf

db = SessionLocal()
rows = db.scalars(
    select(PoMaster).options(joinedload(PoMaster.document))
).unique().all()
updated = 0
for po in rows:
    if po.source_text:
        continue
    doc = po.document
    if not doc or not doc.file_path:
        continue
    path = Path(doc.file_path)
    if not path.exists():
        continue
    try:
        pdf = read_pdf(path)
        text = "\n".join(p.text or "" for p in pdf.pages)
        if text.strip():
            po.source_text = text[:200_000]
            db.add(po)
            updated += 1
    except Exception as exc:  # noqa: BLE001
        print("skip", po.po_number, exc)
db.commit()
print("backfilled", updated)
db.close()
