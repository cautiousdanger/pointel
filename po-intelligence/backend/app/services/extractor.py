"""Two-pass LLM extraction: header then line items per page chunk."""

from __future__ import annotations

import json
import re
from typing import Any

from app.core.logging import get_logger
from app.services.heuristic_extract import heuristic_extract_from_pdf
from app.services.llm_client import OllamaClient
from app.services.page_classifier import filter_extraction_pages
from app.services.pdf_reader import PdfDocument

logger = get_logger(__name__)

_JUNK_LINE_DESC = re.compile(
    r"(?i)liquidated\s+damages|freight\s+charges\s+and\s+air\s+freight|force\s+majeure|"
    r"po\s+terms\s*&?\s*cont|material\s+quantity\s+will\s+be\s+accepted|"
    r"security\s+gate\s+entry|delay\s+clause|total\s+amount\s+in\s+words|"
    r"prepared\s+by|purchase\s+manager|finance\s+manager"
)

HEADER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "po_number": {"type": ["string", "null"]},
        "customer_name": {"type": ["string", "null"]},
        "vendor_name": {"type": ["string", "null"]},
        "bidder_name": {"type": ["string", "null"]},
        "po_date": {"type": ["string", "null"]},
        "currency": {"type": ["string", "null"]},
        "subtotal": {"type": ["number", "null"]},
        "tax_total": {"type": ["number", "null"]},
        "grand_total": {"type": ["number", "null"]},
        "terms_text": {"type": ["string", "null"]},
        "extra_fields": {
            "type": "object",
            "description": (
                "Any other header labels present in the document "
                "(Effective From/To, GST, Partner Code, Ship To, Bill To, Contract No, etc.). "
                "Use document labels as keys. Omit empty/masked values."
            ),
        },
    },
    "required": [],
}

LINE_ITEMS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "serial_no": {"type": ["integer", "null"]},
                    "description": {"type": ["string", "null"]},
                    "product_details": {"type": ["string", "null"]},
                    "quantity": {"type": ["number", "null"]},
                    "unit_price": {"type": ["number", "null"]},
                    "line_total": {"type": ["number", "null"]},
                    "tax": {"type": ["number", "null"]},
                    "source_page": {"type": ["integer", "null"]},
                    "extra_fields": {
                        "type": "object",
                        "description": (
                            "Any other columns/labels present for this line in the document "
                            "(Need By date, UOM, HSN, SAC, tax code, etc.). "
                            "Use the document's own labels as keys. Omit empty values."
                        ),
                    },
                },
                "required": [],
            },
        }
    },
    "required": ["line_items"],
}

EXTRACTION_SYSTEM = (
    "You extract purchase-order fields from THIS document only. "
    "Do not use a fixed template — capture whatever labels/values appear. "
    "Never invent values. Use null for missing standard fields. "
    "For line items always copy Item/Item Description into description. "
    "Put every other present column (Need By / Activity End Date, UOM, HSN, SAC, etc.) "
    "into extra_fields using the document's own column names. "
    "If Unit Price or Line Total is masked (*****) use null. "
    "Do not put serial numbers into line_total. "
    "Skip tax-only rows (IGST/CGST) and 'Total Line Value' rows. "
    "Return JSON matching the schema."
)


def extract_po_from_pdf(
    pdf: PdfDocument,
    llm: OllamaClient | None = None,
    *,
    model: str | None = None,
) -> dict[str, Any]:
    """Run Pass-1 header + Pass-2 line items; include full source text for validation."""
    llm = llm or OllamaClient()
    pages = filter_extraction_pages(pdf.pages)
    full_text = "\n\n".join(f"--- Page {p.page_number} ---\n{p.text}" for p in pdf.pages)
    header_text = "\n\n".join(f"--- Page {p.page_number} ---\n{p.text}" for p in pages[:5])
    if not header_text.strip():
        header_text = full_text[:12000]

    llm_ok = True
    try:
        header = llm.chat_json(
            [
                {"role": "system", "content": EXTRACTION_SYSTEM},
                {
                    "role": "user",
                    "content": f"Extract PO header fields from:\n\n{header_text}",
                },
            ],
            HEADER_SCHEMA,
            model=model,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("header_extraction_failed", error=str(exc))
        header = {key: None for key in HEADER_SCHEMA["properties"]}
        header["extra_fields"] = {}
        llm_ok = False

    line_items: list[dict[str, Any]] = []
    if llm_ok:
        for page in pages:
            chunk = page.text or ""
            if not chunk.strip() and not page.tables:
                continue
            tables_blob = ""
            if page.tables:
                tables_blob = "\nTables:\n" + json.dumps(page.tables, ensure_ascii=False)
            try:
                chunk_out = llm.chat_json(
                    [
                        {"role": "system", "content": EXTRACTION_SYSTEM},
                        {
                            "role": "user",
                            "content": (
                                f"Extract line items from page {page.page_number}. "
                                f"Set source_page to {page.page_number} when known.\n\n"
                                f"{chunk}{tables_blob}"
                            ),
                        },
                    ],
                    LINE_ITEMS_SCHEMA,
                    model=model,
                )
                for item in chunk_out.get("line_items") or []:
                    if not isinstance(item, dict):
                        continue
                    if item.get("source_page") is None:
                        item["source_page"] = page.page_number
                    line_items.append(_null_missing_line_fields(item))
            except Exception as exc:  # noqa: BLE001
                logger.warning("line_extraction_failed", page=page.page_number, error=str(exc))
                llm_ok = False

    header = _null_missing_header_fields(header)
    method = "llm"

    def _usable(item: dict[str, Any]) -> bool:
        desc = str(item.get("description") or "").strip()
        if not desc:
            return False
        if _JUNK_LINE_DESC.search(desc):
            return False
        return True

    usable_llm_items = [
        item for item in line_items if isinstance(item, dict) and _usable(item)
    ]

    fallback = heuristic_extract_from_pdf(pdf)
    fb_header = fallback.get("header") or {}
    fb_items = [item for item in (fallback.get("line_items") or []) if _usable(item)]

    _JUNK_HEADER = re.compile(
        r"(?i)^(details?|n/?a|null|none|unknown|—|-|buyer|seller|customer|vendor)$"
    )

    def _is_junk_header(val: Any) -> bool:
        if val is None:
            return True
        if isinstance(val, str) and (not val.strip() or _JUNK_HEADER.match(val.strip())):
            return True
        return False

    for key, value in fb_header.items():
        if key == "extra_fields":
            continue
        if value in (None, ""):
            continue
        cur = header.get(key)
        # Prefer heuristic when LLM left empty/junk, or for GeM totals/PO when heuristic is richer
        if _is_junk_header(cur):
            header[key] = value
        elif key == "grand_total" and isinstance(value, (int, float)) and isinstance(cur, (int, float)):
            # GeM LLM often picks a tiny row total (e.g. 2.00) — keep larger Total Order Value
            if float(value) > float(cur) * 10:
                header[key] = value
        elif key == "po_number" and isinstance(value, str) and re.search(r"(?i)GEMC-\d+", value):
            if not (isinstance(cur, str) and re.search(r"(?i)GEMC-\d+", cur)):
                header[key] = value
    if not header.get("terms_text") and fb_header.get("terms_text"):
        header["terms_text"] = fb_header.get("terms_text")
    merged_extras = dict(fb_header.get("extra_fields") or {})
    merged_extras.update(header.get("extra_fields") or {})
    header["extra_fields"] = merged_extras

    # Prefer heuristic when it found real product/service lines and LLM mostly captured terms
    # or when GeM Product Name lines were parsed (much more reliable than LLM on GeM PDFs)
    prefer_heuristic = False
    fb_has_products = any(
        re.search(
            r"(?i)product\s*name|mangaed|managed\s+services|it\s+infra|amc|poweredge|"
            r"\bsiem\b|\bsoar\b|manpower|warranty|\beps\b|\bips\b|training|ext\s*warranty",
            str(x.get("description") or ""),
        )
        or (x.get("extra_fields") or {}).get("Product Name")
        for x in fb_items
    )
    llm_has_emptyish = (
        usable_llm_items
        and sum(1 for x in usable_llm_items if not str(x.get("description") or "").strip()) 
        + sum(
            1
            for x in usable_llm_items
            if str(x.get("description") or "").strip() in {"—", "-", "Details"}
        )
        >= max(1, len(usable_llm_items) // 2)
    )
    if fb_items and (
        not usable_llm_items
        or fb_has_products
        or llm_has_emptyish
        or (
            len(fb_items) >= 1
            and len(usable_llm_items) <= len(fb_items)
            and any(
                re.search(
                    r"(?i)mangaed|managed\s+services|it\s+infra|amc|poweredge|server",
                    str(x.get("description") or ""),
                )
                for x in fb_items
            )
            and not any(
                re.search(
                    r"(?i)mangaed|managed\s+services|it\s+infra",
                    str(x.get("description") or ""),
                )
                for x in usable_llm_items
            )
        )
    ):
        prefer_heuristic = True

    if prefer_heuristic:
        logger.warning(
            "preferring_heuristic_line_items",
            llm_count=len(usable_llm_items),
            heuristic_count=len(fb_items),
        )
        line_items = fb_items
        method = "heuristic" if not llm_ok else "llm+heuristic"
    elif not usable_llm_items and fb_items:
        logger.warning(
            "replacing_empty_llm_line_items",
            llm_count=len(line_items),
            heuristic_count=len(fb_items),
        )
        line_items = fb_items
        method = "heuristic" if not llm_ok else "llm+heuristic"
    elif not llm_ok and not usable_llm_items:
        logger.warning("using_heuristic_fallback", llm_ok=llm_ok)
        line_items = fb_items
        method = "heuristic"
    else:
        line_items = usable_llm_items or line_items

    result = {
        "sha256": pdf.sha256,
        "filename": pdf.file_path.name,
        "page_count": pdf.page_count,
        "is_scanned": pdf.is_scanned,
        "header": header,
        "line_items": line_items,
        "source_text": full_text,
        "extraction_method": method,
    }
    # Last-chance synthesis when both LLM and heuristic returned no usable lines
    if not line_items:
        from app.services.accuracy_boost import (  # noqa: PLC0415
            detect_po_template,
            synthesize_lines_from_text,
        )

        template = detect_po_template(full_text, pdf.file_path.name if pdf.file_path else None)
        synth = synthesize_lines_from_text(full_text, template=template)
        if synth:
            result["line_items"] = synth
            result["extraction_method"] = f"{method}+text_synth"
            result["po_template"] = template
    return result


def _null_missing_header_fields(header: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in HEADER_SCHEMA["properties"]:
        val = header.get(key) if isinstance(header, dict) else None
        if key == "extra_fields":
            out[key] = val if isinstance(val, dict) else {}
        else:
            out[key] = val if val not in ("", [], {}) else None
    return out


def _null_missing_line_fields(item: dict[str, Any]) -> dict[str, Any]:
    keys = LINE_ITEMS_SCHEMA["properties"]["line_items"]["items"]["properties"]
    out: dict[str, Any] = {}
    for key in keys:
        val = item.get(key)
        if key == "extra_fields":
            out[key] = val if isinstance(val, dict) else {}
        else:
            out[key] = val if val not in ("", [], {}) else None
    extras = dict(out.get("extra_fields") or {})
    known = set(keys)
    for key, val in item.items():
        if key in known:
            continue
        if val not in (None, "", [], {}):
            extras[str(key)] = val
    out["extra_fields"] = extras
    return out
