"""Human review queue endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.serializers import po_to_list_item
from app.core.auth import CurrentUser, require_role
from app.core.db import get_db
from app.models.customer import Customer
from app.models.po import PoMaster, PoTechnologyMap
from app.models.review import ReviewQueue
from app.schemas.common import Paginated
from app.schemas.review import ReviewItemOut, ReviewPatch
from app.services.deduplicator import normalize_name

router = APIRouter(prefix="/review", tags=["review"])


def _load_queue_item(db: Session, item_id: str) -> ReviewQueue | None:
    return db.scalars(
        select(ReviewQueue)
        .where(ReviewQueue.id == item_id)
        .options(
            joinedload(ReviewQueue.purchase_order).joinedload(PoMaster.customer),
            joinedload(ReviewQueue.purchase_order).joinedload(PoMaster.vendor),
            joinedload(ReviewQueue.purchase_order)
            .joinedload(PoMaster.technology_maps)
            .joinedload(PoTechnologyMap.category),
        )
    ).unique().first()


@router.get("", response_model=Paginated[ReviewItemOut])
def list_review(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("reviewer"))],
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    status_filter: str | None = Query(None, alias="status"),
) -> Paginated[ReviewItemOut]:
    """List review queue items."""
    stmt = select(ReviewQueue).options(
        joinedload(ReviewQueue.purchase_order).joinedload(PoMaster.customer),
        joinedload(ReviewQueue.purchase_order).joinedload(PoMaster.vendor),
        joinedload(ReviewQueue.purchase_order)
        .joinedload(PoMaster.technology_maps)
        .joinedload(PoTechnologyMap.category),
    )
    if status_filter:
        stmt = stmt.where(ReviewQueue.status == status_filter)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(
        stmt.order_by(ReviewQueue.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).unique().all()
    items: list[ReviewItemOut] = []
    for row in rows:
        items.append(
            ReviewItemOut(
                id=row.id,
                po_id=row.po_id,
                reason=row.reason,
                assigned_to=row.assigned_to,
                status=row.status,
                purchase_order=po_to_list_item(row.purchase_order) if row.purchase_order else None,
            )
        )
    return Paginated(items=items, total=int(total), page=page, page_size=page_size)


@router.patch("/{item_id}", response_model=ReviewItemOut)
def patch_review(
    item_id: str,
    body: ReviewPatch,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_role("reviewer"))],
) -> ReviewItemOut:
    """Edit PO fields and/or approve a review item."""
    item = _load_queue_item(db, item_id)
    if not item or not item.purchase_order:
        raise HTTPException(status_code=404, detail="Review item not found")

    po = item.purchase_order
    data = body.model_dump(exclude_unset=True)

    if "po_number" in data and data["po_number"]:
        po.po_number = data["po_number"]
    if "po_date" in data:
        po.po_date = data["po_date"]
    if "currency" in data:
        po.currency = data["currency"]
    if "grand_total" in data:
        po.grand_total = data["grand_total"]
    if "bidder_name" in data:
        po.bidder_name = data["bidder_name"]
    if "terms_text" in data:
        po.terms_text = data["terms_text"]
    if "customer_name" in data and data["customer_name"]:
        name = data["customer_name"].strip()
        norm = normalize_name(name)
        customer = db.scalars(select(Customer).where(Customer.normalized_name == norm)).first()
        if not customer:
            customer = Customer(name=name, normalized_name=norm)
            db.add(customer)
            db.flush()
        po.customer_id = customer.id
    if "assign_to" in data:
        item.assigned_to = data["assign_to"]

    if data.get("approve") is True:
        data["status"] = "approved"

    new_status = data.get("status")
    if new_status == "approved":
        item.status = "approved"
        item.resolved_at = datetime.now(timezone.utc)
        po.extraction_status = "success"
        po.reviewed_by = user.email
        po.reviewed_at = item.resolved_at
    elif new_status:
        item.status = new_status

    db.commit()

    # Regenerate per-PO Excel + combined all-POs Excel after edits / approval
    try:
        from app.services.excel_per_po import (  # noqa: PLC0415
            generate_and_attach_excel,
            write_combined_excel,
        )

        generate_and_attach_excel(db, po)
        write_combined_excel(db)
        db.commit()
    except Exception:  # noqa: BLE001
        pass

    item = _load_queue_item(db, item_id)
    assert item is not None
    return ReviewItemOut(
        id=item.id,
        po_id=item.po_id,
        reason=item.reason,
        assigned_to=item.assigned_to,
        status=item.status,
        purchase_order=po_to_list_item(item.purchase_order) if item.purchase_order else None,
    )
