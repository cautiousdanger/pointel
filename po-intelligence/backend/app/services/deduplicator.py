"""Deduplication helpers for documents and PO headers."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.document import Document
from app.models.po import PoMaster


def normalize_name(name: str | None) -> str:
    """Normalize organization names for matching."""
    if not name:
        return ""
    text = name.lower().strip()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for suffix in (" ltd", " limited", " pvt", " private", " inc", " corp", " corporation"):
        if text.endswith(suffix):
            text = text[: -len(suffix)].strip()
    return text


@dataclass(frozen=True, slots=True)
class DuplicateResult:
    """Outcome of a duplicate check."""

    is_duplicate: bool
    reason: str | None = None
    document_id: str | None = None
    po_id: str | None = None


def find_duplicate_document(db: Session, sha256: str) -> DuplicateResult:
    """Return duplicate if same file hash already ingested."""
    row = db.scalars(select(Document).where(Document.sha256 == sha256)).first()
    if row:
        return DuplicateResult(is_duplicate=True, reason="sha256", document_id=row.id)
    return DuplicateResult(is_duplicate=False)


def find_duplicate_po(
    db: Session,
    po_number: str | None,
    customer_name: str | None,
) -> DuplicateResult:
    """Return duplicate if po_number + normalized customer already exists."""
    if not po_number or not customer_name:
        return DuplicateResult(is_duplicate=False)
    norm = normalize_name(customer_name)
    customer = db.scalars(select(Customer).where(Customer.normalized_name == norm)).first()
    if customer is None:
        return DuplicateResult(is_duplicate=False)
    row = db.scalars(
        select(PoMaster).where(
            PoMaster.po_number == po_number,
            PoMaster.customer_id == customer.id,
        )
    ).first()
    if row:
        return DuplicateResult(is_duplicate=True, reason="po_number_customer", po_id=row.id)
    return DuplicateResult(is_duplicate=False)