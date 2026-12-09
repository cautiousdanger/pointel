"""Technology category CRUD."""

from __future__ import annotations

from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, require_role
from app.core.db import get_db
from app.models.technology import TechnologyCategory
from app.services.category_sync import (
    category_po_counts,
    reclassify_all_pos,
    upsert_category_keywords,
)

router = APIRouter(prefix="/categories", tags=["categories"])


class CategoryOut(BaseModel):
    """Technology category response."""

    id: str
    name: str
    keywords: list[str] | None
    active: bool

    model_config = {"from_attributes": True}


class CategoryCreate(BaseModel):
    """Create category."""

    name: str = Field(..., min_length=1, max_length=256)
    keywords: list[str] | None = None
    parent_id: str | None = None


class CategoryUpdate(BaseModel):
    """Update category."""

    name: str | None = None
    keywords: list[str] | None = None
    active: bool | None = None
    parent_id: str | None = None


@router.get("", response_model=list[CategoryOut])
def list_categories(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> list[TechnologyCategory]:
    """List active technology categories."""
    rows = db.scalars(
        select(TechnologyCategory).where(TechnologyCategory.active.is_(True)).order_by(TechnologyCategory.name)
    ).all()
    return list(rows)


@router.get("/stats")
def category_stats(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> dict:
    """PO counts per category for easy fetch (Servers, Storage, …)."""
    return {"categories": category_po_counts(db)}


@router.post("/sync-keywords")
def sync_keywords(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("reviewer"))],
) -> dict:
    """Upsert expanded Server/Storage/Hardware/… keywords into technology_category."""
    return upsert_category_keywords(db)


@router.post("/reclassify")
def reclassify_pos(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("reviewer"))],
) -> dict:
    """Reclassify all POs into technology_category maps (for filter/fetch)."""
    return reclassify_all_pos(db)


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(
    body: CategoryCreate,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("admin"))],
) -> TechnologyCategory:
    """Create a technology category."""
    existing = db.scalars(select(TechnologyCategory).where(TechnologyCategory.name == body.name)).first()
    if existing:
        raise HTTPException(status_code=409, detail="Category name already exists")
    row = TechnologyCategory(
        name=body.name.strip(),
        keywords=body.keywords,
        parent_id=body.parent_id,
        active=True,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: str,
    body: CategoryUpdate,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("admin"))],
) -> TechnologyCategory:
    """Update category fields."""
    row = db.get(TechnologyCategory, category_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Category not found")
    data = body.model_dump(exclude_unset=True)
    if "name" in data and data["name"]:
        row.name = data["name"].strip()
    if "keywords" in data:
        row.keywords = data["keywords"]
    if "active" in data and data["active"] is not None:
        row.active = data["active"]
    if "parent_id" in data:
        row.parent_id = data["parent_id"]
    db.commit()
    db.refresh(row)
    return row


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_category(
    category_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("admin"))],
) -> Response:
    """Soft-delete (deactivate) a category."""
    row = db.get(TechnologyCategory, category_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Category not found")
    row.active = False
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)