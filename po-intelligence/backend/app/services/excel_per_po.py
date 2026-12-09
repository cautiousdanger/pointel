"""Generate one Excel file per PO and optional ZIP of all exports."""

from __future__ import annotations

import re
import zipfile
from io import BytesIO
from pathlib import Path

from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.models.po import PoMaster, PoTechnologyMap
from app.services.po_export import (
    export_all_pos_combined_xlsx,
    export_pos_to_xlsx,
    export_single_po_headed_xlsx,
)


def _safe_name(po: PoMaster) -> str:
    raw = (po.po_number or str(po.id) or "po").strip()
    cleaned = re.sub(r"[^\w.\-]+", "_", raw)[:80].strip("_") or "po"
    return f"{cleaned}_{str(po.id)[:8]}.xlsx"


def exports_dir() -> Path:
    settings = get_settings()
    root = Path(settings.upload_dir) / "excel_exports"
    root.mkdir(parents=True, exist_ok=True)
    return root


def write_po_excel(po: PoMaster, dest_dir: Path | None = None) -> Path:
    """Write a single-PO workbook with fixed Title Case headings."""
    dest_dir = dest_dir or exports_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / _safe_name(po)
    content = export_single_po_headed_xlsx(po)
    path.write_bytes(content)
    return path

def generate_and_attach_excel(db: Session, po: PoMaster) -> str | None:
    """Generate Excel for one PO, store path on the row, commit path."""
    from sqlalchemy import select  # noqa: PLC0415

    loaded = db.scalars(
        select(PoMaster)
        .where(PoMaster.id == po.id)
        .options(
            joinedload(PoMaster.customer),
            joinedload(PoMaster.vendor),
            joinedload(PoMaster.line_items),
            joinedload(PoMaster.technology_maps).joinedload(PoTechnologyMap.category),
        )
    ).unique().first()
    target = loaded or po
    path = write_po_excel(target)
    target.excel_export_path = str(path)
    db.add(target)
    db.commit()
    return str(path)


def select_pos_for_export(_db: Session | None = None):
    from sqlalchemy import select  # noqa: PLC0415

    return (
        select(PoMaster)
        .options(
            joinedload(PoMaster.customer),
            joinedload(PoMaster.vendor),
            joinedload(PoMaster.line_items),
            joinedload(PoMaster.technology_maps).joinedload(PoTechnologyMap.category),
        )
        .order_by(PoMaster.created_at.desc())
    )


def combined_excel_path() -> Path:
    return exports_dir() / "all_pos_combined.xlsx"


def write_combined_excel(db: Session) -> Path:
    """Write one flat Excel for every PO (Drive/DB) with NA for blanks."""
    rows = db.scalars(select_pos_for_export()).unique().all()
    path = combined_excel_path()
    path.write_bytes(export_all_pos_combined_xlsx(list(rows)))
    return path


def regenerate_all_excels(db: Session) -> dict:
    """Rebuild per-PO Excel for every PO in the database."""
    rows = db.scalars(select_pos_for_export()).unique().all()
    ok = 0
    failed = 0
    for po in rows:
        try:
            generate_and_attach_excel(db, po)
            ok += 1
        except Exception:  # noqa: BLE001
            failed += 1
    combined_ok = False
    try:
        write_combined_excel(db)
        combined_ok = True
    except Exception:  # noqa: BLE001
        combined_ok = False
    return {
        "generated": ok,
        "failed": failed,
        "total": len(rows),
        "combined_excel": combined_ok,
    }


def build_all_excels_zip(db: Session, *, regenerate: bool = False) -> bytes:
    """Return a ZIP containing one Excel file per PO."""
    rows = db.scalars(select_pos_for_export()).unique().all()
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for po in rows:
            try:
                if regenerate or not po.excel_export_path or not Path(po.excel_export_path).exists():
                    path = write_po_excel(po)
                    po.excel_export_path = str(path)
                    db.add(po)
                else:
                    path = Path(po.excel_export_path)
                zf.writestr(path.name, path.read_bytes())
            except Exception:  # noqa: BLE001
                # Still include a fresh export if stored file is broken
                try:
                    content = export_pos_to_xlsx([po])
                    zf.writestr(_safe_name(po), content)
                except Exception:  # noqa: BLE001
                    continue
        db.commit()
    return buf.getvalue()
