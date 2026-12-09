"""Purchase order list, search, detail, and export endpoints."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.serializers import po_to_detail, po_to_list_item
from app.core.auth import CurrentUser, require_role
from app.core.db import get_db
from app.models.document import Document
from app.models.po import PoMaster, PoTechnologyMap
from app.models.review import ReviewQueue
from app.models.technology import TechnologyCategory
from app.schemas.common import Paginated
from app.schemas.po import DashboardStats, PoDetail, PoListItem
from app.services.excel_per_po import (
    build_all_excels_zip,
    regenerate_all_excels,
    select_pos_for_export,
    write_combined_excel,
)
from app.services.po_export import export_all_pos_combined_xlsx, export_pos
from app.services.search import search_pos

router = APIRouter(tags=["purchase-orders"])

ExportFmt = Literal["xlsx", "docx", "csv"]

_PO_LOAD = (
    joinedload(PoMaster.customer),
    joinedload(PoMaster.vendor),
    joinedload(PoMaster.line_items),
    joinedload(PoMaster.technology_maps).joinedload(PoTechnologyMap.category),
)


@router.get("/dashboard/stats", response_model=DashboardStats)
def dashboard_stats(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> DashboardStats:
    """Return high-level counts for the dashboard."""
    po_count = db.scalar(select(func.count()).select_from(PoMaster)) or 0
    needs_review = (
        db.scalar(
            select(func.count()).select_from(ReviewQueue).where(ReviewQueue.status == "pending")
        )
        or 0
    )
    document_count = db.scalar(select(func.count()).select_from(Document)) or 0
    category_count = (
        db.scalar(
            select(func.count())
            .select_from(TechnologyCategory)
            .where(TechnologyCategory.active.is_(True))
        )
        or 0
    )
    success_count = (
        db.scalar(
            select(func.count())
            .select_from(PoMaster)
            .where(PoMaster.extraction_status == "success")
        )
        or 0
    )
    failed_count = (
        db.scalar(
            select(func.count())
            .select_from(PoMaster)
            .where(PoMaster.extraction_status == "failed")
        )
        or 0
    )
    return DashboardStats(
        po_count=po_count,
        needs_review=needs_review,
        needs_review_count=needs_review,
        document_count=document_count,
        category_count=category_count,
        success_count=success_count,
        failed_count=failed_count,
    )


@router.get("/pos", response_model=Paginated[PoListItem])
def list_pos(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    customer: str | None = None,
    technology: str | None = None,
    category: str | None = Query(
        None, description="Alias for technology — e.g. Storage, Servers, Networking"
    ),
    value_min: str | None = None,
    value_max: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    po_number: str | None = None,
    q: str | None = None,
    extraction_status: str | None = None,
) -> Paginated[PoListItem]:
    """Search/list POs with filters and pagination.

    Filter by classification: ``?technology=Storage`` or ``?category=Servers``.
    """
    filters = {
        "customer": customer,
        "technology": technology or category,
        "value_min": value_min,
        "value_max": value_max,
        "date_from": date_from,
        "date_to": date_to,
        "po_number": po_number,
        "text": q,
        "extraction_status": extraction_status,
    }
    rows, total = search_pos(db, filters, skip=(page - 1) * page_size, limit=page_size)
    return Paginated(
        items=[po_to_list_item(po) for po in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/pos/export")
def export_pos_search(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
    format: ExportFmt = Query("xlsx", alias="format"),
    customer: str | None = None,
    technology: str | None = None,
    value_min: str | None = None,
    value_max: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    po_number: str | None = None,
    q: str | None = None,
    extraction_status: str | None = None,
    limit: int = Query(500, ge=1, le=2000),
) -> Response:
    """Download search results as Excel, Word, or CSV."""
    filters = {
        "customer": customer,
        "technology": technology,
        "value_min": value_min,
        "value_max": value_max,
        "date_from": date_from,
        "date_to": date_to,
        "po_number": po_number,
        "text": q,
        "extraction_status": extraction_status,
    }
    rows, _ = search_pos(db, filters, skip=0, limit=limit)
    # Reload with relationships needed for export
    ids = [po.id for po in rows]
    if not ids:
        raise HTTPException(status_code=404, detail="No matching records to export")
    loaded = db.scalars(
        select(PoMaster).where(PoMaster.id.in_(ids)).options(*_PO_LOAD)
    ).unique().all()
    by_id = {po.id: po for po in loaded}
    ordered = [by_id[i] for i in ids if i in by_id]
    content, media_type, suffix = export_pos(ordered, format)
    filename = f"po_search_export.{suffix}"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/pos/exports/combined")
def download_combined_all_pos_excel(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> Response:
    """Single Excel of all Drive/DB POs: one row per PO, NA for missing values."""
    rows = db.scalars(select_pos_for_export()).unique().all()
    if not rows:
        raise HTTPException(status_code=404, detail="No POs available to export")
    content = export_all_pos_combined_xlsx(list(rows))
    try:
        write_combined_excel(db)
    except Exception:  # noqa: BLE001
        pass
    if not content or len(content) < 50:
        raise HTTPException(status_code=404, detail="Combined Excel is empty")
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="all_pos_combined.xlsx"'},
    )


@router.get("/pos/exports/zip")
def download_per_po_excel_zip(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
    regenerate: bool = Query(False, description="Rebuild every per-PO Excel before zipping"),
) -> Response:
    """ZIP with one Excel file per PO (generated from Postgres, not cache)."""
    content = build_all_excels_zip(db, regenerate=regenerate)
    if not content or len(content) < 50:
        raise HTTPException(status_code=404, detail="No POs available to export")
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="po_excels_per_po.zip"'},
    )


@router.post("/pos/exports/regenerate")
def regenerate_per_po_excels(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("reviewer"))],
) -> dict:
    """Rebuild one Excel file per PO on disk and store paths in Postgres."""
    return regenerate_all_excels(db)


@router.get("/pos/by-document/{document_id}", response_model=PoDetail)
def get_po_by_document(
    document_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> PoDetail:
    """Return the PO linked to an ingested document (for upload results)."""
    po = db.scalars(
        select(PoMaster).where(PoMaster.document_id == document_id).options(*_PO_LOAD)
    ).unique().first()
    if not po:
        raise HTTPException(status_code=404, detail="No PO linked to this document yet")
    return po_to_detail(po)


@router.get("/pos/{po_id}/export")
def export_single_po(
    po_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
    format: ExportFmt = Query("xlsx", alias="format"),
) -> Response:
    """Download one PO as Excel, Word, or CSV."""
    po = db.scalars(select(PoMaster).where(PoMaster.id == po_id).options(*_PO_LOAD)).unique().first()
    if not po:
        raise HTTPException(status_code=404, detail="PO not found")
    content, media_type, suffix = export_pos([po], format)
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in (po.po_number or po_id))
    filename = f"PO_{safe_name}.{suffix}"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/pos/{po_id}", response_model=PoDetail)
def get_po(
    po_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> PoDetail:
    """Return a single PO with line items and categories."""
    po = db.scalars(
        select(PoMaster).where(PoMaster.id == po_id).options(*_PO_LOAD)
    ).unique().first()
    if not po:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PO not found")
    return po_to_detail(po)
