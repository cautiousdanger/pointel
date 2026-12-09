"""Sync technology category keywords into DB and reclassify existing POs."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, joinedload

from app.core.logging import get_logger
from app.models.po import PoMaster, PoTechnologyMap
from app.models.technology import TechnologyCategory
from app.services.classifier import CategoryHit, classify_line_items, classify_text
from app.services.constants import DEFAULT_TECH_CATEGORY_KEYWORDS

logger = get_logger(__name__)


def upsert_category_keywords(db: Session, *, commit: bool = True) -> dict[str, Any]:
    """Insert/update technology_category rows from DEFAULT_TECH_CATEGORY_KEYWORDS."""
    created = 0
    updated = 0
    for name, keywords in DEFAULT_TECH_CATEGORY_KEYWORDS.items():
        row = db.scalars(
            select(TechnologyCategory).where(TechnologyCategory.name == name)
        ).first()
        if row is None:
            db.add(
                TechnologyCategory(
                    name=name,
                    keywords=list(keywords),
                    active=True,
                )
            )
            created += 1
        else:
            row.keywords = list(keywords)
            row.active = True
            updated += 1
    if commit:
        db.commit()
    else:
        db.flush()
    logger.info("categories_upserted", created=created, updated=updated)
    return {
        "created": created,
        "updated": updated,
        "total": created + updated,
        "names": list(DEFAULT_TECH_CATEGORY_KEYWORDS.keys()),
    }


def _id_map(db: Session) -> dict[str, str]:
    return {
        row.name: row.id
        for row in db.scalars(select(TechnologyCategory)).all()
    }


def classify_and_attach_po(
    db: Session,
    po: PoMaster,
    *,
    clear_existing: bool = True,
) -> list[str]:
    """Classify one PO from lines + source/header text; write po_technology_map rows."""
    id_map = _id_map(db)
    if clear_existing:
        db.execute(delete(PoTechnologyMap).where(PoTechnologyMap.po_id == po.id))
        db.flush()

    attached: set[str] = set()

    # Line-level classification
    line_payloads: list[dict[str, Any]] = []
    lines = list(po.line_items or [])
    for li in lines:
        line_payloads.append(
            {
                "description": li.description,
                "product_details": li.product_details,
            }
        )
    line_hits = classify_line_items(
        line_payloads, db=db, llm=None, use_llm_if_uncertain=False
    )
    for index, li in enumerate(lines):
        for hit in line_hits.get(index) or []:
            cat_id = hit.category_id or id_map.get(hit.name)
            if not cat_id or hit.name == "Other Technologies":
                continue
            db.add(
                PoTechnologyMap(
                    po_id=po.id,
                    line_item_id=li.id,
                    category_id=cat_id,
                    confidence=Decimal(str(hit.confidence)),
                    method=hit.method,
                )
            )
            attached.add(hit.name)

    # Document-level rollup (filename cues + source/terms/extras)
    extras = dict(po.extra_fields or {})
    blob = " ".join(
        filter(
            None,
            [
                str(po.po_number or ""),
                str(po.source_text or "")[:80000],
                str(po.terms_text or ""),
                " ".join(str(v) for v in extras.values()),
                " ".join(
                    (li.description or "") + " " + (li.product_details or "")
                    for li in lines
                ),
            ],
        )
    )
    doc_hits = classify_text(blob, db=db, llm=None, use_llm_if_uncertain=False)
    for hit in doc_hits:
        if hit.name in attached or hit.name == "Other Technologies":
            continue
        cat_id = hit.category_id or id_map.get(hit.name)
        if not cat_id:
            continue
        db.add(
            PoTechnologyMap(
                po_id=po.id,
                line_item_id=None,
                category_id=cat_id,
                confidence=Decimal(str(hit.confidence)),
                method=hit.method,
            )
        )
        attached.add(hit.name)

    if not attached:
        other_id = id_map.get("Other Technologies")
        if other_id:
            db.add(
                PoTechnologyMap(
                    po_id=po.id,
                    line_item_id=None,
                    category_id=other_id,
                    confidence=Decimal("0.40"),
                    method="rule",
                )
            )
            attached.add("Other Technologies")

    return sorted(attached)


def reclassify_all_pos(db: Session) -> dict[str, Any]:
    """Re-run classification for every PO in the database."""
    upsert_category_keywords(db)
    rows = db.scalars(
        select(PoMaster)
        .options(joinedload(PoMaster.line_items))
        .order_by(PoMaster.created_at.asc())
    ).unique().all()

    by_category: dict[str, int] = {}
    details: list[dict[str, Any]] = []
    for po in rows:
        cats = classify_and_attach_po(db, po, clear_existing=True)
        for c in cats:
            by_category[c] = by_category.get(c, 0) + 1
        details.append({"po_number": po.po_number, "categories": cats})

    db.commit()
    logger.info("reclassify_all_done", pos=len(rows), categories=by_category)
    return {
        "po_count": len(rows),
        "category_counts": dict(sorted(by_category.items())),
        "details": details,
        "message": (
            f"Reclassified {len(rows)} PO(s). "
            "Fetch with GET /api/pos?technology=Storage (or Servers, Networking, …)."
        ),
    }


def category_po_counts(db: Session) -> list[dict[str, Any]]:
    """Return [{name, po_count, keywords}] for active categories."""
    rows = db.execute(
        select(
            TechnologyCategory.name,
            TechnologyCategory.keywords,
            func.count(func.distinct(PoTechnologyMap.po_id)).label("po_count"),
        )
        .outerjoin(PoTechnologyMap, PoTechnologyMap.category_id == TechnologyCategory.id)
        .where(TechnologyCategory.active.is_(True))
        .group_by(TechnologyCategory.id)
        .order_by(TechnologyCategory.name)
    ).all()
    return [
        {
            "name": r.name,
            "po_count": int(r.po_count or 0),
            "keywords": list(r.keywords or [])[:12],
        }
        for r in rows
    ]
