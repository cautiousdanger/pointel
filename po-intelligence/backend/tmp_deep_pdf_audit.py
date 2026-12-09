"""Deep audit: every PO PDF source_text vs stored DB fields (all labels + line prices)."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.db import SessionLocal
from app.models.po import PoMaster

# Broad label finder: "Something Something: value"
_LABEL_LINE = re.compile(
    r"(?im)^[ \t]*([A-Za-z][A-Za-z0-9 /&\(\)\-]{2,50}?)\s*[:\|]\s*(.+?)\s*$"
)

# Categories of interest for PO intelligence
_INTEREST = re.compile(
    r"(?i)\b("
    r"vendor|supplier|partner|buyer|customer|bill\s*to|ship\s*to|deliver|"
    r"address|gst|pan|code|date|amount|total|price|rate|qty|quantity|"
    r"hsn|sac|uom|unit|tax|cgst|sgst|igst|payment|terms|currency|"
    r"email|phone|contact|po\s*number|order\s*no|contract|need\s*by|"
    r"subtotal|discount|freight|net|gross|description|item"
    r")\b"
)

_JUNK_LABEL = re.compile(
    r"(?i)^(page|note|chapter|header|significance|annexure|sl\.?\s*no|s\.?\s*no|"
    r"table|column|section|remarks?|continued|www\.|http)$"
)

_ADDRESS_BLOCK = re.compile(
    r"(?is)((?:vendor|supplier|partner|bill\s*to|ship\s*to|deliver\s*to|"
    r"invoice\s*(?:to|address)|registered\s*office|regd\.?\s*office)"
    r"[^\n]{0,40}\n(?:[^\n]{3,120}\n){1,6})"
)

_MONEY = re.compile(
    r"(?i)(?:INR|Rs\.?|₹)?\s*([0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?|[0-9]{5,}(?:\.[0-9]+)?)"
)

_RATE_QTY = re.compile(
    r"(?i)\b(?:rate|unit\s*price|price|qty|quantity|amount|line\s*total)\b"
)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _stored_blob(po: PoMaster) -> str:
    parts = [
        str(po.po_number or ""),
        str(po.po_date or ""),
        str(po.grand_total or ""),
        str(po.subtotal or ""),
        str(po.tax_total or ""),
        str(po.currency or ""),
        str(po.terms_text or ""),
        po.customer.name if po.customer else "",
        po.vendor.name if po.vendor else "",
        json.dumps(po.extra_fields or {}, default=str),
    ]
    for li in po.line_items or []:
        parts.extend(
            [
                str(li.description or ""),
                str(li.product_details or ""),
                str(li.quantity or ""),
                str(li.unit_price or ""),
                str(li.line_total or ""),
                str(li.tax or ""),
                json.dumps(li.extra_fields or {}, default=str),
            ]
        )
    return " ".join(parts).lower()


def _value_stored(value: str, blob: str) -> bool:
    v = re.sub(r"\s+", " ", value).strip().lower()
    if len(v) < 3:
        return True
    # numeric compare without commas
    v_num = v.replace(",", "").replace(" ", "")
    blob_c = blob.replace(",", "")
    if v_num.isdigit() or re.match(r"^\d+(\.\d+)?$", v_num):
        return v_num in blob_c
    # text fragment
    token = v[:40]
    return token in blob


def extract_labels(source: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for m in _LABEL_LINE.finditer(source or ""):
        label = re.sub(r"\s+", " ", m.group(1)).strip()
        value = re.sub(r"\s+", " ", m.group(2)).strip()
        if not label or not value or len(value) < 2:
            continue
        if _JUNK_LABEL.search(label):
            continue
        if not _INTEREST.search(label) and not _INTEREST.search(value[:40]):
            # keep strong money/date-looking values even if label weak
            if not re.search(r"(?i)\d{4}|inr|rs\.?|₹", value):
                continue
        if len(label) > 48:
            continue
        # Prefer first good value per label
        key = label.title() if label.lower() != label else label
        # normalize common titles
        key = re.sub(r"\s+", " ", key)
        if key not in found:
            # skip values that are just next labels
            if re.match(r"(?i)^(date|gstn|vendor code|bill to|ship to|address|payment)\b", value):
                continue
            found[key] = value[:180]
    return found


def address_blocks(source: str) -> list[str]:
    blocks = []
    for m in _ADDRESS_BLOCK.finditer(source or ""):
        block = re.sub(r"[ \t]+", " ", m.group(1)).strip()
        block = re.sub(r"\n{2,}", "\n", block)
        if len(block) > 40:
            blocks.append(block[:400])
    return blocks[:8]


def money_hits(source: str) -> list[str]:
    vals = []
    for m in _MONEY.finditer(source or ""):
        raw = m.group(1)
        try:
            num = float(raw.replace(",", ""))
        except ValueError:
            continue
        if 1000 <= num <= 5_000_000_000:
            vals.append(raw)
    # unique preserve order
    out, seen = [], set()
    for v in vals:
        if v not in seen:
            seen.add(v)
            out.append(v)
    return out[:30]


def main() -> None:
    db = SessionLocal()
    rows = db.scalars(
        select(PoMaster).options(
            joinedload(PoMaster.customer),
            joinedload(PoMaster.vendor),
            joinedload(PoMaster.line_items),
        )
    ).unique().all()

    report = []
    missing_label_freq = Counter()
    structural_freq = Counter()

    print("=" * 78)
    print("DEEP PDF AUDIT — each PO: present in PDF text vs stored")
    print("=" * 78)

    for po in rows:
        src = po.source_text or ""
        blob = _stored_blob(po)
        labels = extract_labels(src)
        missing = {}
        present_ok = {}
        for lab, val in labels.items():
            if _value_stored(val, blob):
                present_ok[lab] = val
            else:
                missing[lab] = val
                missing_label_freq[lab] += 1

        # Structural completeness
        structural = {
            "po_date": po.po_date is not None,
            "grand_total": po.grand_total is not None,
            "subtotal": po.subtotal is not None,
            "tax_total": po.tax_total is not None,
            "currency": bool(po.currency),
            "customer": bool(po.customer or (po.extra_fields or {}).get("Customer") or (po.extra_fields or {}).get("Bill To")),
            "vendor_name": bool(po.vendor or (po.extra_fields or {}).get("Partner Name")),
            "vendor_code": bool(
                (po.extra_fields or {}).get("Vendor Code")
                or (po.extra_fields or {}).get("Partner Code")
                or (po.extra_fields or {}).get("Supplier Code")
            ),
            "terms": bool((po.terms_text or "").strip() or (po.extra_fields or {}).get("Payment Terms")),
            "line_items": len(list(po.line_items or [])) > 0,
        }
        for k, ok in structural.items():
            if not ok:
                structural_freq[k] += 1

        lines = list(po.line_items or [])
        line_stats = {
            "count": len(lines),
            "with_qty": sum(1 for li in lines if li.quantity is not None),
            "with_unit_price": sum(1 for li in lines if li.unit_price is not None),
            "with_line_total": sum(1 for li in lines if li.line_total is not None),
            "with_description": sum(1 for li in lines if (li.description or "").strip()),
        }
        pdf_has_rates = bool(_RATE_QTY.search(src)) and bool(money_hits(src))
        line_price_gap = pdf_has_rates and (
            line_stats["count"] == 0
            or line_stats["with_unit_price"] < line_stats["count"]
            or line_stats["with_line_total"] < line_stats["count"]
        )

        addrs = address_blocks(src)
        addr_missing = []
        for b in addrs:
            # if a distinctive chunk of address not in blob
            chunk = re.sub(r"\s+", " ", b).lower()
            # take a mid fragment
            frag = chunk[20:70] if len(chunk) > 70 else chunk[:40]
            if frag and frag not in blob:
                addr_missing.append(b.split("\n")[0][:80])

        entry = {
            "po_number": po.po_number,
            "source_chars": len(src),
            "structural": structural,
            "structural_missing": [k for k, ok in structural.items() if not ok],
            "labels_found_in_pdf": len(labels),
            "labels_stored_ok": len(present_ok),
            "labels_missing": missing,
            "address_blocks_in_pdf": len(addrs),
            "address_likely_unstored": addr_missing[:5],
            "money_samples_in_pdf": money_hits(src)[:8],
            "line_stats": line_stats,
            "pdf_mentions_rate_qty_amount": pdf_has_rates,
            "line_price_gap": line_price_gap,
            "extra_field_keys": sorted((po.extra_fields or {}).keys()),
        }
        report.append(entry)

        print("\n" + "=" * 78)
        print(f"PO: {po.po_number}")
        print(f"  source_chars={len(src)}  label_hits={len(labels)}  stored_ok={len(present_ok)}  missing_labels={len(missing)}")
        print(f"  structural_missing: {entry['structural_missing'] or 'none'}")
        print(
            f"  lines: {line_stats['count']} "
            f"(qty={line_stats['with_qty']}, unit_price={line_stats['with_unit_price']}, "
            f"line_total={line_stats['with_line_total']})  "
            f"line_price_gap={line_price_gap}"
        )
        print(f"  address_blocks_in_pdf={len(addrs)}  unstored_addr_hints={addr_missing[:3] or 'none'}")
        if missing:
            print("  MISSING (in PDF text, not clearly stored):")
            # show up to 25
            for i, (k, v) in enumerate(missing.items()):
                if i >= 25:
                    print(f"    … +{len(missing)-25} more")
                    break
                print(f"    - {k}: {v[:100]}")
        if entry["money_samples_in_pdf"]:
            print(f"  money_in_pdf_sample: {entry['money_samples_in_pdf']}")

    out = Path("/app/out") if Path("/app/out").exists() else Path(".")
    path = out / "deep_pdf_audit.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\n" + "=" * 78)
    print("SUMMARY — structural blanks across all POs")
    for k, n in structural_freq.most_common():
        print(f"  {n:2d}/{len(rows)}  missing {k}")
    print("\nSUMMARY — most frequent unstored PDF labels")
    for k, n in missing_label_freq.most_common(40):
        print(f"  {n:2d}  {k}")
    gaps = sum(1 for e in report if e["line_price_gap"])
    print(f"\nPOs with line price gap (PDF has rates/amounts but lines incomplete): {gaps}/{len(rows)}")
    print("WROTE", path)
    db.close()


if __name__ == "__main__":
    main()
