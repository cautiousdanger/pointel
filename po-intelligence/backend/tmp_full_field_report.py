"""PDF-wise completeness report: every important field stored vs missing."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.db import SessionLocal
from app.models.po import PoMaster

# Fields we care about for "all information" completeness
HEADER_CHECKS = (
    ("po_number", lambda po, x: bool(po.po_number)),
    ("po_date", lambda po, x: po.po_date is not None or bool(x.get("PO Date"))),
    ("grand_total", lambda po, x: po.grand_total is not None or bool(x.get("Grand Total"))),
    ("subtotal", lambda po, x: po.subtotal is not None or bool(x.get("Subtotal"))),
    ("tax_total", lambda po, x: po.tax_total is not None or bool(x.get("Tax Total") or x.get("CGST") or x.get("IGST"))),
    ("currency", lambda po, x: bool(po.currency or x.get("Currency"))),
    ("customer", lambda po, x: bool(po.customer or x.get("Customer") or x.get("Bill To"))),
    ("vendor_name", lambda po, x: bool(po.vendor or x.get("Partner Name") or x.get("Vendor Name"))),
    ("vendor_code", lambda po, x: bool(x.get("Vendor Code") or x.get("Partner Code") or x.get("Supplier Code"))),
    ("gstin", lambda po, x: bool(x.get("GSTN") or x.get("GST Number") or x.get("GSTIN"))),
    ("pan", lambda po, x: bool(x.get("PAN Number") or x.get("PAN"))),
    ("payment_terms", lambda po, x: bool((po.terms_text or "").strip() or x.get("Payment Terms"))),
    ("hsn_sac", lambda po, x: bool(x.get("HSN") or x.get("SAC") or x.get("HSN Code"))),
    ("buyer_contact", lambda po, x: bool(x.get("Buyer Name") or x.get("Contact Person") or x.get("Email") or x.get("Phone"))),
    ("vendor_address", lambda po, x: bool(x.get("Vendor Address") or x.get("Supplier Address") or x.get("Partner Address") or x.get("Address"))),
    ("bill_ship_address", lambda po, x: bool(x.get("Billing Address") or x.get("Bill To Address") or x.get("Ship To Address"))),
    ("delivery_date", lambda po, x: bool(x.get("Delivery Date") or x.get("PO Release Date"))),
    ("line_items", lambda po, x: len(list(po.line_items or [])) > 0),
)

_ADDR_HINT = re.compile(
    r"(?i)\b(address|bill\s*to|ship\s*to|vendor\s*address|partner\s*name\s*&?\s*address|deliver)\b"
)
_RATE_HINT = re.compile(r"(?i)\b(rate|unit\s*price|qty|quantity|amount|line\s*total)\b")
_MONEY = re.compile(
    r"(?i)(?:INR|Rs\.?|₹)?\s*([0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?|[0-9]{5,}(?:\.[0-9]+)?)"
)


def _pdf_hints(src: str) -> dict[str, bool]:
    return {
        "has_address_words": bool(_ADDR_HINT.search(src or "")),
        "has_rate_qty_words": bool(_RATE_HINT.search(src or "")),
        "has_money_like": bool(_MONEY.search(src or "")),
        "has_gst_shape": bool(re.search(r"\b[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]", src or "")),
        "has_email": bool(re.search(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", src or "", re.I)),
        "has_date_label": bool(re.search(r"(?i)\b(po|order|invoice|delivery)\s*date\b", src or "")),
    }


def main() -> None:
    db = SessionLocal()
    rows = (
        db.scalars(
            select(PoMaster).options(
                joinedload(PoMaster.customer),
                joinedload(PoMaster.vendor),
                joinedload(PoMaster.line_items),
            )
        )
        .unique()
        .all()
    )

    report = []
    miss_freq = Counter()
    print("=" * 90)
    print("FULL FIELD REPORT — every PO: STORED vs MISSING (all field types)")
    print("=" * 90)

    for po in rows:
        extras = dict(po.extra_fields or {})
        stored = []
        missing = []
        for name, fn in HEADER_CHECKS:
            ok = bool(fn(po, extras))
            if ok:
                stored.append(name)
            else:
                missing.append(name)
                miss_freq[name] += 1

        lines = list(po.line_items or [])
        line_stats = {
            "count": len(lines),
            "with_qty": sum(1 for li in lines if li.quantity is not None),
            "with_unit_price": sum(1 for li in lines if li.unit_price is not None),
            "with_line_total": sum(1 for li in lines if li.line_total is not None),
            "with_description": sum(1 for li in lines if (li.description or "").strip()),
        }
        hints = _pdf_hints(po.source_text or "")
        pdf_likely_has_prices = hints["has_rate_qty_words"] and hints["has_money_like"]
        line_price_gap = pdf_likely_has_prices and (
            line_stats["count"] == 0
            or line_stats["with_unit_price"] < line_stats["count"]
            or line_stats["with_line_total"] < line_stats["count"]
        )
        if line_price_gap:
            miss_freq["line_prices"] += 1

        # Sample of extras actually stored
        extra_sample = {
            k: (str(v)[:80] if not isinstance(v, (int, float)) else v)
            for k, v in sorted(extras.items())
            if v not in (None, "", [])
        }

        entry = {
            "po_number": po.po_number,
            "source_chars": len(po.source_text or ""),
            "stored_fields": stored,
            "missing_fields": missing,
            "line_stats": line_stats,
            "line_price_gap": line_price_gap,
            "pdf_hints": hints,
            "extra_fields_stored": extra_sample,
            "header": {
                "po_date": str(po.po_date) if po.po_date else None,
                "grand_total": float(po.grand_total) if po.grand_total is not None else None,
                "subtotal": float(po.subtotal) if po.subtotal is not None else None,
                "tax_total": float(po.tax_total) if po.tax_total is not None else None,
                "currency": po.currency,
                "customer": po.customer.name if po.customer else extras.get("Customer") or extras.get("Bill To"),
                "vendor": po.vendor.name if po.vendor else extras.get("Partner Name") or extras.get("Vendor Name"),
            },
        }
        report.append(entry)

        print("\n" + "-" * 90)
        print(f"PO: {po.po_number}")
        print(f"  STORED ({len(stored)}): {', '.join(stored) or '—'}")
        print(f"  MISSING ({len(missing)}): {', '.join(missing) or 'none'}")
        print(
            f"  LINES: {line_stats['count']}  "
            f"qty={line_stats['with_qty']}  "
            f"unit_price={line_stats['with_unit_price']}  "
            f"line_total={line_stats['with_line_total']}  "
            f"price_gap={line_price_gap}"
        )
        print(
            f"  TOTALS: date={entry['header']['po_date']}  "
            f"grand={entry['header']['grand_total']}  "
            f"sub={entry['header']['subtotal']}  "
            f"tax={entry['header']['tax_total']}  "
            f"ccy={entry['header']['currency']}"
        )
        print(f"  PARTIES: customer={entry['header']['customer']!r}  vendor={entry['header']['vendor']!r}")
        interesting = [
            k
            for k in (
                "Vendor Code",
                "Partner Code",
                "Supplier Code",
                "GSTN",
                "GST Number",
                "PAN Number",
                "Vendor Address",
                "Billing Address",
                "Ship To Address",
                "Delivery Date",
                "Payment Terms",
                "HSN",
                "SAC",
                "Email",
                "Phone",
                "Buyer Name",
            )
            if k in extras
        ]
        if interesting:
            print("  KEY EXTRAS:")
            for k in interesting:
                print(f"    - {k}: {str(extras[k])[:120]}")

    out_dir = Path("/app/out") if Path("/app/out").exists() else Path("out")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "full_field_report.json"
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    md_lines = [
        "# Full PO field completeness (PDF text → DB/Excel)",
        "",
        f"POs audited: **{len(rows)}**",
        "",
        "## Gaps across all POs (how many missing each field)",
        "",
        "| Field | Missing count |",
        "|---|---:|",
    ]
    for k, n in miss_freq.most_common():
        md_lines.append(f"| {k} | {n}/{len(rows)} |")
    md_lines.extend(["", "## Per-PO snapshot", ""])
    for e in report:
        md_lines.append(f"### `{e['po_number']}`")
        md_lines.append("")
        md_lines.append(
            f"- **Stored:** {', '.join(e['stored_fields']) or '—'}"
        )
        md_lines.append(
            f"- **Missing:** {', '.join(e['missing_fields']) or 'none'}"
        )
        ls = e["line_stats"]
        md_lines.append(
            f"- **Lines:** {ls['count']} "
            f"(qty {ls['with_qty']}, unit_price {ls['with_unit_price']}, "
            f"line_total {ls['with_line_total']})"
            + (" — **line price gap**" if e["line_price_gap"] else "")
        )
        h = e["header"]
        md_lines.append(
            f"- **Header:** date={h['po_date']}, grand={h['grand_total']}, "
            f"sub={h['subtotal']}, tax={h['tax_total']}, {h['currency']}"
        )
        md_lines.append(f"- **Customer:** {h['customer']} | **Vendor:** {h['vendor']}")
        keys = sorted(e["extra_fields_stored"].keys())
        if keys:
            md_lines.append(f"- **Extra keys stored:** {', '.join(keys)}")
        md_lines.append("")

    md_path = out_dir / "FULL_FIELD_REPORT.md"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    print("\n" + "=" * 90)
    print("SUMMARY — missing field frequency")
    for k, n in miss_freq.most_common():
        print(f"  {n:2d}/{len(rows)}  missing {k}")
    print("WROTE", path)
    print("WROTE", md_path)
    db.close()


if __name__ == "__main__":
    main()
