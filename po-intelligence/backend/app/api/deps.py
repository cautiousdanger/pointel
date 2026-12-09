"""Shared API helpers (compat wrappers)."""

from __future__ import annotations

from app.api.serializers import po_to_detail, po_to_list_item
from app.models.po import PoMaster
from app.schemas.po import PoDetail, PoListItem

# Public aliases expected by search router
po_to_summary = po_to_list_item


def po_to_detail_compat(po: PoMaster) -> PoDetail:
    """Detail mapper alias."""
    return po_to_detail(po)


__all__ = ["po_to_summary", "po_to_list_item", "po_to_detail", "po_to_detail_compat", "PoListItem"]
