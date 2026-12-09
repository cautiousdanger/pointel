"""Audit each PO: labels found in source_text/PDF vs stored DB fields."""

from __future__ import annotations

import json
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.db import SessionLocal
from app.models.po import PoMaster

# Labels we care about for PO intelligence chat
_LABEL_SPECS: list[tuple[str, re.Pattern[str]]] = [
    ("Vendor Code", re.compile(r"(?i)\bvendor\s*code\s*[:|]?\s*([A-Za-z0-9\-\/]{2,40})")),
    ("Partner Code", re.compile(r"(?i)\bpartner\s*code\s*[:|]?\s*([A-Za-z0-9\-\/]{2,40})")),
    ("Supplier Code", re.compile(r"(?i)\bsupplier\s*code\s*[:|]?\s*([A-Za-z0-9\-\/]{2,40})")),
    ("GSTN", re.compile(r"(?i)\bgstn?\s*[:|]?\s*([0-9A-Z]{10,20})")),
    ("GST Number", re.compile(r"(?i)\bgst(?:in)?\s*(?:number|no\.?)?\s*[:|]?\s*([0-9A-Z]{8,20})")),
    ("PAN Number", re.compile(r"(?i)\bpan\s*(?:number|no\.?)?\s*[:|]?\s*([A-Z]{5}[0-9]{4}[A-Z])")),
    ("Order Date", re.compile(
        r"(?i)\border\s*date\s*[:|]?\s*(\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})"
    )),
    ("PO Date", re.compile(
        r"(?i)\b(?:po\s*date|issued\s*date)\s*[:|]?\s*"
        r"(\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})"
    )),
    ("Document Date", re.compile(
        r"(?i)\b(?:document|invoice|generated)\s*date\s*[:|]?\s*"
        r"(\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})"
    )),
    ("Hero Style Date", re.compile(
        r"(?i)Purchase\s+Order\s+No\.?\s*:?\s*(?:\n|\r|\s)*(\d{1,2}\.\d{1,2}\.\d{4})"
    )),
    ("Currency", re.compile(r"(?i)\bcurrency\s*[:|]?\s*([A-Z]{3}|INR|USD|Rs\.?)")),
    ("Grand Total", re.compile(
        r"(?i)\b(?:grand\s*total|total\s*price(?:\s*not\s*exceeding)?|"
        r"total\s*amount(?:\s*\([^)]*\))?|net\s*(?:value|amount)|"
        r"total\s*order\s*value)\b[^\n]{0,40}?(?:INR|Rs\.?|₹)?\s*"
        r"([0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?|[0-9]{4,}(?:\.[0-9]+)?)"
    )),
    ("INR Amount Phrase", re.compile(
        r"(?i)(?:INR|Rs\.?|₹)\s*([0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?)"
    )),
    ("Payment Terms", re.compile(r"(?i)\bpayment\s*terms?\s*[:|]?\s*([^\n]{5,120})")),
    ("Bill To", re.compile(r"(?i)\bbill\s*to\s*[:|]?\s*([^\n]{5,100})")),
    ("Ship To", re.compile(r"(?i)\bship\s*to\s*[:|]?\s*([^\n]{5,100})")),
    ("HSN", re.compile(r"(?i)\bhsn\s*(?:code|no\.?)?\s*[:|]?\s*([0-9]{4,8})")),
    ("SAC", re.compile(r"(?i)\bsac\s*(?:code|no\.?)?\s*[:|]?\s*([0-9]{4,8})")),
    ("Need By", re.compile(r"(?i)\bneed\s*by\b[^\n]{0,20}[:|]?\s*([^\n]{4,40})")),
    ("Contract No", re.compile(r"(?i)\bcontract\s*no\.?\s*[:|]?\s*([A-Za-z0-9\-\/]{3,60})")),
    ("Buyer Name", re.compile(r"(?i)\bbuyer\s*name\s*[:|]?\s*([^\n]{3,80})")),
    ("Contact Person", re.compile(r"(?i)\bcontact\s*person\s*[:|]?\s*([^\n]{3,80})")),
    ("Email", re.compile(r"(?i)\be-?mail\s*[:|]?\s*([^\s\n]{5,80})")),
    ("PO Number In Text", re.compile(
        r"(?i)(?:purchase\s+order\s+no\.?|po\s*(?:number|no\.?|#))\s*[:|]?\s*"
        r"([A-Za-z0-9][A-Za-z0-9\-\/ ]{3,60})"
    )),
]


def _norm_key(k: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (k or "").lower())


def _stored_map(po: PoMaster) -> dict[str, str]:
    out: dict[str, str] = {}
    if po.po_number:
        out["po_number"] = str(po.po_number)
    if po.po_date:
        out["po_date"] = str(po.po_date)
    if po.grand_total is not None:
        out["grand_total"] = str(po.grand_total)
    if po.subtotal is not None:
        out["subtotal"] = str(po.subtotal)
    if po.tax_total is not None:
        out["tax_total"] = str(po.tax_total)
    if po.currency:
        out["currency"] = str(po.currency)
    if po.terms_text:
        out["terms_text"] = str(po.terms_text)[:200]
    if po.customer and po.customer.name:
        out["customer"] = po.customer.name
    if po.vendor and po.vendor.name:
        out["vendor"] = po.vendor.name
    for k, v in (po.extra_fields or {}).items():
        if v not in (None, "", [], {}):
            out[str(k)] = str(v)[:200]
    return out


def _is_stored(label: str, value: str, stored: dict[str, str]) -> bool:
    nk = _norm_key(label)
    aliases = {
        "vendorcode": ["vendorcode", "partnercode", "suppliercode"],
        "partnercode": ["partnercode", "vendorcode", "suppliercode"],
        "suppliercode": ["suppliercode", "vendorcode", "partnercode"],
        "gstn": ["gstn", "gstnumber", "gstin"],
        "gstnumber": ["gstnumber", "gstn", "gstin"],
        "orderdate": ["orderdate", "podate", "documentdate", "herostyledate"],
        "podate": ["podate", "orderdate", "documentdate", "herostyledate"],
        "documentdate": ["documentdate", "podate", "orderdate", "herostyledate"],
        "herostyledate": ["herostyledate", "podate", "orderdate"],
        "grandtotal": ["grandtotal", "netvalue", "netamount", "totalamount", "documentamountinr", "totalprice"],
        "inramountphrase": ["grandtotal", "netvalue", "documentamountinr"],
        "paymentterms": ["paymentterms", "termstext"],
        "ponumberintext": ["ponumber"],
    }
    keys_to_check = aliases.get(nk, [nk])
    stored_norm = {_norm_key(k): v for k, v in stored.items()}

    # Direct key present
    for key in keys_to_check:
        if key in stored_norm and stored_norm[key] not in (None, "", "None"):
            # For codes/ids, value should appear; for amounts, presence of any total counts
            if nk in {"grandtotal", "inramountphrase"}:
                return True
            if nk in {"podate", "orderrdate", "documentdate", "herostyledate"}:
                return True
            if nk == "ponumberintext":
                return True
            if nk == "currency":
                return True
            if nk == "paymentterms":
                return True
            # value overlap
            val = re.sub(r"\s+", "", str(value)).lower()
            hay = re.sub(r"\s+", "", str(stored_norm[key])).lower()
            if val and (val in hay or hay in val):
                return True
            # key exists with some value for identity fields
            if nk in {"vendorcode", "partnercode", "suppliercode", "gstn", "gstnumber", "pannumber"}:
                return True
    # Soft: value appears anywhere in stored values
    val = re.sub(r"\s+", "", str(value)).lower()[:40]
    if val and any(val in re.sub(r"\s+", "", str(v)).lower() for v in stored.values()):
        return True
    return False


def main() -> None:
    db = SessionLocal()
    rows = db.scalars(
        select(PoMaster).options(
            joinedload(PoMaster.customer),
            joinedload(PoMaster.vendor),
            joinedload(PoMaster.line_items),
        )
    ).unique().all()

    report: list[dict] = []
    for po in rows:
        src = po.source_text or ""
        stored = _stored_map(po)
        found: dict[str, str] = {}
        missing: dict[str, str] = {}
        for label, pat in _LABEL_SPECS:
            m = pat.search(src)
            if not m:
                continue
            value = re.sub(r"\s+", " ", m.group(1)).strip()[:120]
            if not value or value.lower() in {"date", "no", "number", "code"}:
                continue
            # Skip Hero-style false positives where date captured GSTN
            if label == "Hero Style Date" and not re.match(r"^\d{1,2}\.\d{1,2}\.\d{4}$", value):
                continue
            found[label] = value
            if not _is_stored(label, value, stored):
                missing[label] = value

        # Structural blanks
        structural = []
        if not po.po_date:
            structural.append("po_date")
        if po.grand_total is None:
            structural.append("grand_total")
        if not po.currency:
            structural.append("currency")
        if not (po.customer or (po.extra_fields or {}).get("Customer")):
            structural.append("customer")
        if not (po.vendor or (po.extra_fields or {}).get("Partner Name")):
            structural.append("vendor_name")
        if not list(po.line_items or []):
            structural.append("line_items")

        entry = {
            "po_number": po.po_number,
            "id": str(po.id),
            "source_chars": len(src),
            "stored_keys": sorted(stored.keys()),
            "found_in_pdf": found,
            "missing_vs_stored": missing,
            "structural_blanks": structural,
            "line_count": len(list(po.line_items or [])),
        }
        report.append(entry)

    out_path = Path("/app/out") if Path("/app/out").exists() else Path(".")
    out_file = out_path / "pdf_vs_stored_audit.json"
    try:
        out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("WROTE", out_file)
    except Exception:
        Path("/tmp/pdf_vs_stored_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("WROTE /tmp/pdf_vs_stored_audit.json")

    print("\n========== PDF-WISE MISSING FIELDS ==========\n")
    for e in report:
        print("=" * 72)
        print("PO:", e["po_number"])
        print(" source_chars:", e["source_chars"], "lines:", e["line_count"])
        print(" structural_blanks:", e["structural_blanks"] or "none")
        if e["found_in_pdf"]:
            print(" found_in_pdf:")
            for k, v in e["found_in_pdf"].items():
                mark = "MISSING" if k in e["missing_vs_stored"] else "ok"
                print(f"   [{mark}] {k}: {v}")
        else:
            print(" found_in_pdf: (no matched labels — weak/empty source_text?)")
        if e["missing_vs_stored"]:
            print(" >>> TO SAVE:", e["missing_vs_stored"])
        print()

    # Summary counts
    from collections import Counter

    miss_counts = Counter()
    for e in report:
        for k in e["missing_vs_stored"]:
            miss_counts[k] += 1
        for k in e["structural_blanks"]:
            miss_counts[f"blank:{k}"] += 1
    print("========== SUMMARY (missing frequency) ==========")
    for k, n in miss_counts.most_common():
        print(f"  {n:2d}  {k}")
    print("TOTAL_POS", len(report))
    db.close()


if __name__ == "__main__":
    main()
