"""Translate JSON search filters into parameterized SQLAlchemy queries."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, String, and_, cast, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.customer import Customer
from app.models.po import PoLineItem, PoMaster, PoTechnologyMap
from app.models.technology import TechnologyCategory
from app.models.vendor import Vendor
from app.services.topic_vocab import (
    expand_topic_for_and,
    expand_topic_for_strict_search,
    expand_topic_token,
    implementer_evidence_phrases,
    is_strict_service_topic,
)

SearchFilters = dict[str, Any]


def _topic_match_clause(token: str, *, lines_only: bool = False):
    """PO matches token via category/lines/extras/source — or line items only when strict."""
    raw = token.strip()
    pattern = f"%{raw}%"
    # Short tokens (hci, san, nas, edr…) must be word-bounded — `%hci%` is too noisy.
    use_word = len(raw) <= 4 or raw.lower() in {
        "hci",
        "san",
        "nas",
        "edr",
        "xdr",
        "dlp",
        "waf",
        "iam",
        "msp",
        "amc",
        "gpu",
        "vms",
    }
    word = rf"(^|[^A-Za-z0-9]){re.escape(raw)}([^A-Za-z0-9]|$)"

    def _text_match(col):  # noqa: ANN001
        return col.op("~*")(word) if use_word else col.ilike(pattern)

    line_clause = PoMaster.id.in_(
        select(PoLineItem.po_id).where(
            or_(
                _text_match(PoLineItem.description),
                cast(PoLineItem.extra_fields, String).ilike(pattern),
            )
        )
    )
    category_clause = PoMaster.id.in_(
        select(PoTechnologyMap.po_id)
        .join(TechnologyCategory, PoTechnologyMap.category_id == TechnologyCategory.id)
        .where(TechnologyCategory.name.ilike(pattern))
    )
    if lines_only:
        # Service-side AND evidence: line items + category labels only (skip T&C / source dump).
        return or_(line_clause, category_clause)
    return or_(
        _text_match(PoMaster.source_text),
        _text_match(PoMaster.terms_text),
        cast(PoMaster.extra_fields, String).ilike(pattern),
        line_clause,
        category_clause,
    )


def _parse_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except Exception:  # noqa: BLE001
        return None


def build_po_query(filters: SearchFilters) -> Select[tuple[PoMaster]]:
    """Build a SELECT for PO headers from allowed filter keys only."""
    stmt = select(PoMaster).options(
        joinedload(PoMaster.customer),
        joinedload(PoMaster.line_items),
        joinedload(PoMaster.technology_maps).joinedload(PoTechnologyMap.category),
    )

    customer = filters.get("customer")
    if customer:
        token = str(customer).strip()
        pattern = f"%{token}%"
        # Word-boundary source match: "%NSE%" falsely hits "License"/"Consent"
        source_word = rf"(^|[^A-Za-z0-9]){re.escape(token)}([^A-Za-z0-9]|$)"
        stmt = stmt.outerjoin(Customer, PoMaster.customer_id == Customer.id).where(
            or_(
                Customer.name.ilike(pattern),
                Customer.normalized_name.ilike(pattern),
                PoMaster.extra_fields["Customer"].astext.ilike(pattern),
                PoMaster.extra_fields["Bill To"].astext.ilike(pattern),
                PoMaster.po_number.ilike(pattern),
                PoMaster.source_text.op("~*")(source_word),
            )
        )

    vendor = filters.get("vendor")
    if vendor:
        token = str(vendor).strip()
        vpat = f"%{token}%"
        source_word = rf"(^|[^A-Za-z0-9]){re.escape(token)}([^A-Za-z0-9]|$)"
        vendor_on_po = or_(
            Vendor.name.ilike(vpat),
            PoMaster.extra_fields["Partner Name"].astext.ilike(vpat),
            PoMaster.extra_fields["Contact Person"].astext.ilike(vpat),
        )
        party_role = str(filters.get("party_role") or "vendor").strip().lower()
        stmt = stmt.outerjoin(Vendor, PoMaster.vendor_id == Vendor.id)
        if party_role == "implementer":
            # Supplier named as vendor/partner, OR party + implementation evidence in body.
            impl_bits = [
                PoMaster.source_text.ilike(f"%{p}%")
                for p in implementer_evidence_phrases()[:12]
            ]
            named_in_body = PoMaster.source_text.op("~*")(source_word)
            if impl_bits:
                stmt = stmt.where(
                    or_(vendor_on_po, and_(named_in_body, or_(*impl_bits)))
                )
            else:
                stmt = stmt.where(or_(vendor_on_po, named_in_body))
        else:
            # Default vendor/supplier: name fields or clear body mention
            stmt = stmt.where(
                or_(
                    vendor_on_po,
                    PoMaster.source_text.op("~*")(source_word),
                )
            )

    po_number = filters.get("po_number")
    if po_number:
        stmt = stmt.where(PoMaster.po_number.ilike(f"%{str(po_number).strip()}%"))

    min_total = _parse_decimal(filters.get("min_total") or filters.get("value_min"))
    max_total = _parse_decimal(filters.get("max_total") or filters.get("value_max"))
    if min_total is not None:
        stmt = stmt.where(PoMaster.grand_total >= min_total)
    if max_total is not None:
        stmt = stmt.where(PoMaster.grand_total <= max_total)

    month_num = filters.get("_month")
    year_explicit = bool(filters.get("_year_explicit"))
    month_name = str(filters.get("_month_name") or "").lower()
    date_from = _parse_date(filters.get("date_from"))
    date_to = _parse_date(filters.get("date_to"))

    if month_num is not None and not year_explicit:
        # Any year: po_date.month == N OR source/lines mention the month as a date
        month_clause = func.extract("month", PoMaster.po_date) == int(month_num)
        name_parts = []
        if month_name:
            name = month_name.lower()
            if name == "may":
                # Avoid matching English "may" — require date-like patterns only
                patterns = [
                    "% May 20%",
                    "% May, 20%",
                    "% May-20%",
                    "%st May%",
                    "%nd May%",
                    "%rd May%",
                    "%th May%",
                    "%.05.20%",
                    "%-05-20%",
                    "%/05/20%",
                ]
            else:
                # Full month name only — "%mar%" falsely hits marks/margins/March-adjacent noise
                patterns = [f"%{name}%"]
                if name == "september":
                    patterns.append("%sept%")
                if name == "february":
                    patterns.append("%feb%")
            for pat in patterns:
                name_parts.append(PoMaster.source_text.ilike(pat))
                name_parts.append(cast(PoMaster.extra_fields, String).ilike(pat))
                name_parts.append(
                    PoMaster.id.in_(
                        select(PoLineItem.po_id).where(PoLineItem.description.ilike(pat))
                    )
                )
        stmt = stmt.where(or_(month_clause, *name_parts) if name_parts else month_clause)
    else:
        if date_from is not None:
            stmt = stmt.where(PoMaster.po_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(PoMaster.po_date <= date_to)

    technology = filters.get("technology")
    topics_any = filters.get("topics_any")
    topics_all = filters.get("topics_all")

    tech_clause = None
    if technology:
        tech_pattern = f"%{str(technology).strip()}%"
        tech_clause = PoMaster.id.in_(
            select(PoTechnologyMap.po_id)
            .join(TechnologyCategory, PoTechnologyMap.category_id == TechnologyCategory.id)
            .where(TechnologyCategory.name.ilike(tech_pattern))
        )

    if topics_any or topics_all:
        topic_bits = []
        if topics_any:
            raw_any = (
                [str(t) for t in topics_any] if isinstance(topics_any, list) else [str(topics_any)]
            )
            any_parts = []
            # When a DB technology category is set, do NOT explode aliases
            # (virtualization → vmware/hyper-v/… pulled half the catalog).
            literal_topics = bool(technology)
            for topic in raw_any:
                if is_strict_service_topic(topic):
                    # Manpower/support/etc: line items + categories only (skip T&C annexures).
                    expanded = expand_topic_for_strict_search(topic)
                    if expanded:
                        any_parts.append(
                            or_(*[_topic_match_clause(t, lines_only=True) for t in expanded])
                        )
                elif literal_topics:
                    focused = [str(topic).strip().lower()]
                    # Allow a few tight synonyms only for HCI / private cloud
                    tl = focused[0]
                    if tl in {"virtualization", "virtualisation"}:
                        focused.extend(["virtualization", "virtualisation", "virtual rack"])
                    elif tl == "hci":
                        focused.extend(["hci", "hyperconverged", "hyper-converged"])
                    elif tl == "hyperconverged":
                        focused.extend(["hyperconverged", "hyper-converged", "hci"])
                    elif tl in {"private cloud", "privatecloud"}:
                        focused.append("private cloud")
                    focused = list(dict.fromkeys(f for f in focused if f))
                    any_parts.append(or_(*[_topic_match_clause(t) for t in focused]))
                else:
                    expanded = expand_topic_token(topic)
                    if expanded:
                        any_parts.append(or_(*[_topic_match_clause(t) for t in expanded]))
            if any_parts:
                topic_bits.append(or_(*any_parts))
        if topics_all:
            raw_all = (
                [str(t) for t in topics_all] if isinstance(topics_all, list) else [str(topics_all)]
            )
            # AND across topics. Service topics use MULTI-WORD phrases on full text
            # (lines-only missed real "one-time implementation and installation" in PDF body
            # when line_items were empty). Multi-word phrases still block bare T&C "install".
            and_parts = []
            for topic in raw_all:
                if is_strict_service_topic(topic):
                    expanded = expand_topic_for_and(topic)
                    if expanded:
                        and_parts.append(or_(*[_topic_match_clause(t) for t in expanded]))
                else:
                    expanded = expand_topic_for_and(topic) or expand_topic_token(topic)
                    if expanded:
                        and_parts.append(or_(*[_topic_match_clause(t) for t in expanded]))
            if and_parts:
                topic_bits.append(and_(*and_parts))
        topic_clause = and_(*topic_bits) if topic_bits else None
        # Service topics (manpower/support/managed): NEVER admit on IT Services
        # category alone — that returned 19 POs with blank Matched-on.
        service_only = bool(topics_any) and all(
            is_strict_service_topic(str(t))
            for t in (
                topics_any if isinstance(topics_any, list) else [topics_any]
            )
        )
        if tech_clause is not None and topic_clause is not None and topics_any and not topics_all:
            if service_only:
                stmt = stmt.where(topic_clause)
            else:
                # Product categories: classified OR keyword evidence
                stmt = stmt.where(or_(tech_clause, topic_clause))
        elif topic_clause is not None:
            stmt = stmt.where(topic_clause)
        elif tech_clause is not None:
            stmt = stmt.where(tech_clause)
    elif tech_clause is not None:
        stmt = stmt.where(tech_clause)
    else:
        text = filters.get("text") or filters.get("q") or filters.get("service")
        if text:
            pattern = f"%{str(text).strip()}%"
            ts_query = func.plainto_tsquery("english", str(text))
            stmt = stmt.where(
                or_(
                    PoMaster.po_number.ilike(pattern),
                    PoMaster.terms_text.ilike(pattern),
                    PoMaster.source_text.ilike(pattern),
                    # JSONB extras as text (Need By, PO Description, etc.)
                    cast(PoMaster.extra_fields, String).ilike(pattern),
                    PoMaster.id.in_(
                        select(PoLineItem.po_id).where(
                            or_(
                                func.to_tsvector(
                                    "english", func.coalesce(PoLineItem.description, "")
                                ).op("@@")(ts_query),
                                PoLineItem.description.ilike(pattern),
                                cast(PoLineItem.extra_fields, String).ilike(pattern),
                            )
                        )
                    ),
                )
            )

    extraction_status = filters.get("extraction_status")
    if extraction_status:
        stmt = stmt.where(PoMaster.extraction_status == str(extraction_status))

    currency = filters.get("currency")
    if currency:
        stmt = stmt.where(PoMaster.currency == str(currency).upper())

    stmt = stmt.distinct().order_by(PoMaster.po_date.desc().nullslast(), PoMaster.created_at.desc())
    return stmt


def search_pos(
    db: Session,
    filters: SearchFilters,
    *,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[PoMaster], int]:
    """Execute filter query with pagination; return rows and total count."""
    limit = min(max(limit, 1), 200)
    skip = max(skip, 0)
    base = build_po_query(filters)
    count_stmt = select(func.count()).select_from(base.order_by(None).distinct().subquery())
    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(base.offset(skip).limit(limit)).unique().all()
    return list(rows), total