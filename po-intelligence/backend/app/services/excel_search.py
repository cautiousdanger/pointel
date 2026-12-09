"""Search matching POs from per-PO Excel files (headed exports)."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.logging import get_logger
from app.models.po import PoMaster, PoTechnologyMap
from app.services.excel_per_po import generate_and_attach_excel, select_pos_for_export
from app.services.topic_vocab import (
    expand_topic_for_and,
    expand_topic_for_strict_search,
    expand_topic_token,
    expand_topics,
    implementer_evidence_phrases,
    is_strict_service_topic,
)

logger = get_logger(__name__)

SearchFilters = dict[str, Any]


def _norm_header(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = text.replace("-", " ").replace("_", " ")
    text = re.sub(r"\s+", " ", text)
    aliases = {
        "po id": "po_id",
        "po number": "po_number",
        "customer": "customer",
        "vendor": "vendor",
        "bidder": "bidder",
        "po date": "po_date",
        "currency": "currency",
        "subtotal": "subtotal",
        "tax total": "tax_total",
        "grand total": "grand_total",
        "extraction status": "extraction_status",
        "confidence": "confidence",
        "categories": "categories",
        "document id": "document_id",
        "terms": "terms",
    }
    return aliases.get(text, text.replace(" ", "_"))


def _parse_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip().replace(",", "").replace("₹", "").replace("Rs.", "").replace("INR", "")
    if not text:
        return None
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def _cell_blob(row: dict[str, Any], line_blobs: list[str]) -> str:
    parts = [str(v) for v in row.values() if v not in (None, "")]
    parts.extend(line_blobs)
    return " ".join(parts).lower()


def _read_excel_record(path: Path) -> dict[str, Any] | None:
    """Read PO_Master (+ Line_Items text) from a headed per-PO workbook."""
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("excel_search_open_failed", path=str(path), error=str(exc))
        return None

    try:
        master = wb[wb.sheetnames[0]]
        rows_iter = master.iter_rows(values_only=True)
        headers_raw = next(rows_iter, None)
        if not headers_raw:
            return None
        headers = [_norm_header(h) for h in headers_raw]
        values = next(rows_iter, None)
        if values is None:
            return None
        record = {headers[i]: values[i] if i < len(values) else None for i in range(len(headers))}
        line_blobs: list[str] = []
        if "Line_Items" in wb.sheetnames:
            lines = wb["Line_Items"]
            line_iter = lines.iter_rows(values_only=True)
            next(line_iter, None)  # headers
            for line in line_iter:
                if not line:
                    continue
                line_blobs.append(" ".join(str(c) for c in line if c not in (None, "")))
        record["_line_blob"] = " ".join(line_blobs).lower()
        record["_blob"] = _cell_blob(record, line_blobs)
        return record
    except Exception as exc:  # noqa: BLE001
        logger.warning("excel_search_read_failed", path=str(path), error=str(exc))
        return None
    finally:
        wb.close()


def _blob_mentions_month(blob: str, month_name: str) -> bool:
    """True if blob has a real calendar month mention (not English 'may')."""
    name = (month_name or "").lower().strip()
    if not name:
        return False
    # "may" alone matches prose; require date-like context
    if name == "may":
        return bool(
            re.search(
                r"(?i)(?:\b\d{1,2}(?:st|nd|rd|th)?\s+may\b|\bmay[,\s\-]+\d{2,4}\b|"
                r"\bmay\s+\d{1,2}\b|\b0?5[-/]\d{1,2}[-/]\d{2,4}\b|"
                r"\b\d{4}[-/]0?5[-/]\d{1,2}\b)",
                blob,
            )
        )
    # Prefer full month name. Short abbrevs like "mar" cause false hits.
    alts = {name}
    if name == "september":
        alts.update({"sept", "sep"})
    elif name == "february":
        alts.add("feb")
    elif name not in {"march", "may", "june", "july"} and len(name) > 4:
        alts.add(name[:3])
    return any(re.search(rf"(?i)\b{re.escape(n)}\b", blob) for n in alts if n)


def _excel_matches(record: dict[str, Any], filters: SearchFilters) -> bool:
    if not filters:
        return True

    po_number = filters.get("po_number")
    if po_number:
        needle = str(po_number).strip().lower().replace(" ", "")
        hay = str(record.get("po_number") or "").lower().replace(" ", "")
        if needle not in hay:
            return False

    customer = filters.get("customer")
    if customer:
        token = str(customer).strip().lower()
        blob = " ".join(
            str(record.get(k) or "").lower()
            for k in ("customer", "po_number", "_blob")
        )
        if token not in blob:
            return False

    vendor = filters.get("vendor")
    if vendor:
        token = str(vendor).strip().lower()
        vendor_field = str(record.get("vendor") or "").lower()
        blob = str(record.get("_blob") or "").lower()
        party_role = str(filters.get("party_role") or "vendor").strip().lower()
        vendor_on_po = token in vendor_field
        if party_role == "implementer":
            named = token in blob or vendor_on_po
            has_impl = any(p in blob for p in implementer_evidence_phrases()[:12])
            if not (vendor_on_po or (named and has_impl)):
                return False
        else:
            if token not in vendor_field and token not in blob:
                return False

    min_total = _parse_decimal(filters.get("min_total") or filters.get("value_min"))
    max_total = _parse_decimal(filters.get("max_total") or filters.get("value_max"))
    grand = _parse_decimal(record.get("grand_total"))
    if min_total is not None:
        if grand is None or grand < min_total:
            return False
    if max_total is not None:
        if grand is None or grand > max_total:
            return False

    month_num = filters.get("_month")
    year_explicit = bool(filters.get("_year_explicit"))
    month_name = str(filters.get("_month_name") or "").lower()
    date_from = _parse_date(filters.get("date_from"))
    date_to = _parse_date(filters.get("date_to"))
    po_date = _parse_date(record.get("po_date"))
    blob = str(record.get("_blob") or "").lower()

    if month_num is not None and not year_explicit:
        # Any year: header month match OR month name in Excel/line text
        month_ok = bool(po_date and po_date.month == int(month_num))
        if not month_ok and month_name:
            month_ok = _blob_mentions_month(blob, month_name)
        if not month_ok:
            return False
    else:
        if date_from is not None:
            if po_date is None or po_date < date_from:
                return False
        if date_to is not None:
            if po_date is None or po_date > date_to:
                return False

    def _blob_has(token: str, *, lines_only: bool = False) -> bool:
        t = token.strip().lower()
        if not t:
            return True
        if lines_only:
            line_l = str(record.get("_line_blob") or "").lower()
            cats = str(record.get("categories") or "").lower()
            return t in line_l or t in cats
        blob_l = str(record.get("_blob") or "").lower()
        if t in blob_l:
            return True
        hay = " ".join(
            str(record.get(k) or "").lower()
            for k in ("po_number", "customer", "vendor", "categories", "terms")
        )
        return t in hay

    technology = filters.get("technology")
    tech_ok = False
    if technology:
        token = str(technology).strip().lower()
        cats = str(record.get("categories") or "").lower()
        tech_ok = token in cats or token in str(record.get("_blob") or "")

    topics_any = filters.get("topics_any")
    topics_all = filters.get("topics_all")
    if topics_any or topics_all:
        topics_ok = True
        if topics_any:
            raw_any = (
                [str(t) for t in topics_any] if isinstance(topics_any, list) else [str(topics_any)]
            )
            any_hit = False
            any_checked = False
            literal_topics = bool(technology)
            for topic in raw_any:
                if is_strict_service_topic(topic):
                    expanded = expand_topic_for_strict_search(topic)
                    any_checked = True
                    if expanded and any(_blob_has(t, lines_only=True) for t in expanded):
                        any_hit = True
                        break
                elif literal_topics:
                    tl = str(topic).strip().lower()
                    focused = [tl]
                    if tl in {"virtualization", "virtualisation"}:
                        focused = ["virtualization", "virtualisation", "virtual rack"]
                    elif tl == "hci":
                        focused = ["hci", "hyperconverged", "hyper-converged"]
                    elif tl == "hyperconverged":
                        focused = ["hyperconverged", "hyper-converged", "hci"]
                    any_checked = True
                    if any(_blob_has(t) for t in focused):
                        any_hit = True
                        break
                else:
                    expanded = expand_topic_token(topic)
                    any_checked = True
                    if expanded and any(_blob_has(t) for t in expanded):
                        any_hit = True
                        break
            if any_checked and not any_hit:
                topics_ok = False
        if topics_all and topics_ok:
            raw_all = (
                [str(t) for t in topics_all] if isinstance(topics_all, list) else [str(topics_all)]
            )
            for topic in raw_all:
                if is_strict_service_topic(topic):
                    # Multi-word phrases against full blob (PDF body), not lines-only.
                    expanded = expand_topic_for_and(topic)
                    if expanded and not any(_blob_has(t) for t in expanded):
                        topics_ok = False
                        break
                else:
                    expanded = expand_topic_for_and(topic) or expand_topic_token(topic)
                    if expanded and not any(_blob_has(t) for t in expanded):
                        topics_ok = False
                        break
        # Service topics: require topic evidence (never IT Services category alone).
        service_only = bool(topics_any) and all(
            is_strict_service_topic(str(t))
            for t in (
                topics_any if isinstance(topics_any, list) else [topics_any]
            )
        )
        if technology and topics_any and not topics_all:
            if service_only:
                if not topics_ok:
                    return False
            elif not (tech_ok or topics_ok):
                return False
        elif not topics_ok:
            return False
    elif technology and not tech_ok:
        return False
    else:
        text = filters.get("text") or filters.get("q") or filters.get("service")
        if text:
            token = str(text).strip().lower()
            if token and not _blob_has(token):
                return False

    currency = filters.get("currency")
    if currency:
        if str(record.get("currency") or "").upper() != str(currency).upper():
            return False

    extraction_status = filters.get("extraction_status")
    if extraction_status:
        if str(record.get("extraction_status") or "") != str(extraction_status):
            return False

    return True


def search_pos_from_excel(
    db: Session,
    filters: SearchFilters,
    *,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[PoMaster], int]:
    """Match filters against headed per-PO Excel files; return linked PoMaster rows."""
    limit = min(max(limit, 1), 200)
    skip = max(skip, 0)

    # Keep month meta + ranking meta for matching / chat (ranking applied in chatbot).
    clean = {
        k: v
        for k, v in (filters or {}).items()
        if (not str(k).startswith("_"))
        or k in {"_month", "_month_name", "_year_explicit", "top_n", "sort_by", "sort_dir"}
    }
    rows = list(db.scalars(select_pos_for_export()).unique().all())
    matched: list[PoMaster] = []

    for po in rows:
        path_str = po.excel_export_path
        path = Path(path_str) if path_str else None
        if path is None or not path.is_file():
            try:
                generate_and_attach_excel(db, po)
                path_str = po.excel_export_path
                path = Path(path_str) if path_str else None
            except Exception as exc:  # noqa: BLE001
                logger.warning("excel_search_generate_failed", po_id=po.id, error=str(exc))
                continue
        if path is None or not path.is_file():
            continue

        record = _read_excel_record(path)
        if record is None:
            continue
        # Enrich blob with DB source_text so "Order date: 26 March, 2024" matches
        # even when Excel PO Date cell is still blank.
        if po.source_text:
            record["_blob"] = f"{record.get('_blob') or ''} {po.source_text}".lower()
        if _excel_matches(record, clean):
            matched.append(po)

    def _sort_key(po: PoMaster) -> tuple:
        d = po.po_date.toordinal() if po.po_date else 0
        return (-d, -(po.created_at.timestamp() if po.created_at else 0))

    matched.sort(key=_sort_key)
    total = len(matched)
    return matched[skip : skip + limit], total


def load_po_by_ids(db: Session, po_ids: list[str]) -> list[PoMaster]:
    if not po_ids:
        return []
    stmt = (
        select(PoMaster)
        .where(PoMaster.id.in_(po_ids))
        .options(
            joinedload(PoMaster.customer),
            joinedload(PoMaster.vendor),
            joinedload(PoMaster.line_items),
            joinedload(PoMaster.technology_maps).joinedload(PoTechnologyMap.category),
        )
    )
    by_id = {po.id: po for po in db.scalars(stmt).unique().all()}
    return [by_id[i] for i in po_ids if i in by_id]
