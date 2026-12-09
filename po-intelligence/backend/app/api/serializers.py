"""ORM → schema mapping helpers."""

from __future__ import annotations

from app.models.po import PoMaster
from app.schemas.po import PoDetail, PoLineItemOut, PoListItem


def po_to_list_item(po: PoMaster) -> PoListItem:
    """Map a PoMaster (with relationships loaded) to a list item."""
    categories = sorted(
        {
            m.category.name
            for m in (po.technology_maps or [])
            if m.category is not None and m.category.name
        }
    )
    extras = dict(po.extra_fields or {})
    vendor_name = po.vendor.name if po.vendor else None
    if not vendor_name:
        partner = extras.get("Partner Name") or extras.get("Contact Person")
        if partner:
            vendor_name = str(partner)
    customer_name = po.customer.name if po.customer else None
    if not customer_name:
        for key in ("Customer", "Bill To"):
            if extras.get(key):
                customer_name = str(extras[key])
                break
    return PoListItem(
        id=po.id,
        po_number=po.po_number,
        customer_name=customer_name,
        vendor_name=vendor_name,
        bidder_name=po.bidder_name,
        po_date=po.po_date,
        currency=po.currency,
        grand_total=po.grand_total,
        extraction_status=po.extraction_status,
        confidence=po.confidence,
        categories=categories,
        document_id=po.document_id,
    )


def po_to_detail(po: PoMaster) -> PoDetail:
    """Map a PoMaster to a detail payload including line items."""
    base = po_to_list_item(po)
    line_items: list[PoLineItemOut] = []
    for li in po.line_items or []:
        line_items.append(
            PoLineItemOut(
                id=li.id,
                serial_no=li.serial_no,
                description=li.description,
                product_details=li.product_details,
                quantity=li.quantity,
                unit_price=li.unit_price,
                line_total=li.line_total,
                tax=li.tax,
                source_page=li.source_page,
                confidence=li.confidence,
                extra_fields=dict(li.extra_fields or {}),
            )
        )
    return PoDetail(
        **base.model_dump(),
        subtotal=po.subtotal,
        tax_total=po.tax_total,
        terms_text=po.terms_text,
        reviewed_by=po.reviewed_by,
        reviewed_at=po.reviewed_at,
        created_at=po.created_at,
        extra_fields=dict(po.extra_fields or {}),
        line_items=line_items,
    )
