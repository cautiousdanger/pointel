"""Persist extractions to Postgres with logs, review queue, and bulk resume."""

from __future__ import annotations

import json
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.document import Document
from app.models.extraction_log import ExtractionLog
from app.models.po import PoLineItem, PoMaster, PoTechnologyMap
from app.models.review import ReviewQueue
from app.models.vendor import Vendor
from app.services.classifier import CategoryHit, classify_line_items
from app.services.deduplicator import find_duplicate_document, find_duplicate_po, normalize_name
from app.services.constants import REVIEW_CONFIDENCE_THRESHOLD
from app.services.llm_client import OllamaClient
from app.services.pdf_reader import read_pdf, sha256_file
from app.services.validator import parse_po_date, validate_extraction

STATE_FILENAME = ".ingest_state.json"
DEAD_LETTER_FILENAME = "dead_letter.json"


def _get_or_create_customer(db: Session, name: str | None) -> Customer | None:
    if not name:
        return None
    norm = normalize_name(name)
    row = db.scalars(select(Customer).where(Customer.normalized_name == norm)).first()
    if row:
        return row
    row = Customer(name=name.strip(), normalized_name=norm, aliases=None)
    db.add(row)
    db.flush()
    return row


def _get_or_create_vendor(db: Session, name: str | None) -> Vendor | None:
    if not name:
        return None
    norm = normalize_name(name)
    row = db.scalars(select(Vendor).where(Vendor.normalized_name == norm)).first()
    if row:
        return row
    row = Vendor(name=name.strip(), normalized_name=norm)
    db.add(row)
    db.flush()
    return row


def _log_stage(
    db: Session,
    document_id: str,
    stage: str,
    status: str,
    *,
    model_used: str | None = None,
    error: str | None = None,
    raw_output: dict | None = None,
    duration_ms: int | None = None,
) -> None:
    db.add(
        ExtractionLog(
            document_id=document_id,
            stage=stage,
            status=status,
            model_used=model_used,
            error=error,
            raw_output=raw_output,
            duration_ms=duration_ms,
        )
    )


def _delete_document_tree(db: Session, document_id: str) -> None:
    """Remove a document and all POs / logs attached to it."""
    pos = db.scalars(select(PoMaster).where(PoMaster.document_id == document_id)).all()
    for po in pos:
        db.delete(po)
    logs = db.scalars(
        select(ExtractionLog).where(ExtractionLog.document_id == document_id)
    ).all()
    for log in logs:
        db.delete(log)
    doc = db.get(Document, document_id)
    if doc:
        db.delete(doc)
    db.flush()


def _delete_po_tree(db: Session, po_id: str) -> None:
    """Remove a PO (cascades line items / review) and its document if unused."""
    po = db.get(PoMaster, po_id)
    if not po:
        return
    doc_id = po.document_id
    db.delete(po)
    db.flush()
    if doc_id:
        remaining = db.scalars(
            select(PoMaster).where(PoMaster.document_id == doc_id).limit(1)
        ).first()
        if remaining is None:
            _delete_document_tree(db, doc_id)


def save_extraction(
    db: Session,
    extraction: dict[str, Any],
    *,
    file_path: Path,
    validation: dict[str, Any] | None = None,
    category_hits: dict[int, list[CategoryHit]] | None = None,
    force_replace: bool = False,
) -> PoMaster | None:
    """Insert document + PO + lines; enqueue review when confidence is low.

    When force_replace=True (Drive re-sync), replace existing rows with the same
    file hash and/or same PO number instead of skipping as duplicates.
    """
    validation = validation or validate_extraction(extraction)
    header = extraction.get("header") or {}
    sha = extraction.get("sha256") or sha256_file(file_path)
    po_number = str(header.get("po_number") or file_path.stem).strip()

    dup_doc = find_duplicate_document(db, sha)
    if dup_doc.is_duplicate:
        if force_replace and dup_doc.document_id:
            _delete_document_tree(db, dup_doc.document_id)
        else:
            return None

    dup_po = find_duplicate_po(db, header.get("po_number"), header.get("customer_name"))
    if dup_po.is_duplicate:
        if force_replace and dup_po.po_id:
            _delete_po_tree(db, dup_po.po_id)
        else:
            return None

    # Same PO number with empty/different customer (common after weak extraction)
    if force_replace and po_number:
        same_number = db.scalars(
            select(PoMaster).where(PoMaster.po_number == po_number)
        ).all()
        for old in same_number:
            _delete_po_tree(db, old.id)

    customer = _get_or_create_customer(db, header.get("customer_name"))
    vendor = _get_or_create_vendor(db, header.get("vendor_name"))

    document = Document(
        sha256=sha,
        filename=file_path.name,
        file_path=str(file_path.resolve()),
        page_count=extraction.get("page_count"),
        is_scanned=bool(extraction.get("is_scanned")),
        status="ingested",
    )
    db.add(document)
    db.flush()

    po_date = parse_po_date(validation.get("parsed_po_date")) or parse_po_date(header.get("po_date"))
    header_extras = header.get("extra_fields") if isinstance(header.get("extra_fields"), dict) else {}
    # Also pick any non-standard header keys the extractor may have attached
    for key, value in header.items():
        if key in {
            "po_number",
            "customer_name",
            "vendor_name",
            "bidder_name",
            "po_date",
            "currency",
            "subtotal",
            "tax_total",
            "grand_total",
            "terms_text",
            "extra_fields",
        }:
            continue
        if value not in (None, "", [], {}):
            header_extras[str(key)] = value

    source_text = extraction.get("source_text")
    if isinstance(source_text, str):
        # Cap extremely large OCR dumps but keep enough for chatbot Q&A
        # Postgres text columns reject NUL (0x00) bytes from some PDFs
        source_text = source_text.replace("\x00", "")[:200_000]
    else:
        source_text = None

    def _clean_str(val: Any) -> Any:
        if isinstance(val, str):
            return val.replace("\x00", "") or None
        return val

    po = PoMaster(
        po_number=str(po_number).replace("\x00", ""),
        customer_id=customer.id if customer else None,
        vendor_id=vendor.id if vendor else None,
        bidder_name=_clean_str(header.get("bidder_name")),
        po_date=po_date,
        currency=_clean_str(header.get("currency")),
        subtotal=_dec(header.get("subtotal")),
        tax_total=_dec(header.get("tax_total")),
        grand_total=_dec(header.get("grand_total")),
        terms_text=_clean_str(header.get("terms_text")),
        document_id=document.id,
        extraction_status=validation.get("status") or "needs_review",
        confidence=Decimal(str(validation.get("confidence") or 0)),
        extra_fields=header_extras or {},
        source_text=source_text,
    )
    db.add(po)
    db.flush()

    line_items = extraction.get("line_items") or []
    category_hits = category_hits or {}
    llm = OllamaClient()
    can_embed = llm.is_available()

    for index, line in enumerate(line_items):
        embedding = None
        desc = (line.get("description") or line.get("product_details") or "").strip()
        if desc and can_embed:
            try:
                embedding = llm.embed(desc)
            except Exception:  # noqa: BLE001 — never fail ingest on embedding
                embedding = None
                can_embed = False
        line_extras = line.get("extra_fields") if isinstance(line.get("extra_fields"), dict) else {}
        known_line = {
            "serial_no",
            "description",
            "product_details",
            "quantity",
            "unit_price",
            "line_total",
            "tax",
            "source_page",
            "confidence",
            "extra_fields",
        }
        for key, value in line.items():
            if key in known_line:
                continue
            if value not in (None, "", [], {}):
                line_extras[str(key)] = value

        item = PoLineItem(
            po_id=po.id,
            serial_no=line.get("serial_no"),
            description=_clean_str(line.get("description")),
            product_details=_clean_str(line.get("product_details")),
            quantity=_dec(line.get("quantity")),
            unit_price=_dec(line.get("unit_price")),
            line_total=_dec(line.get("line_total")),
            tax=_dec(line.get("tax")),
            source_page=line.get("source_page"),
            confidence=Decimal(str(validation.get("confidence") or 0)),
            embedding=embedding,
            extra_fields=line_extras or {},
        )
        db.add(item)
        db.flush()

    # Full document classification → po_technology_map (Servers, Storage, …)
    try:
        from app.services.category_sync import (  # noqa: PLC0415
            classify_and_attach_po,
            upsert_category_keywords,
        )

        upsert_category_keywords(db, commit=False)
        db.refresh(po, attribute_names=["line_items"])
        classify_and_attach_po(db, po, clear_existing=True)
    except Exception:  # noqa: BLE001 — never fail ingest on classification
        # Fallback: keep any precomputed line hits from caller
        for index, _line in enumerate(line_items):
            for hit in category_hits.get(index) or []:
                if hit.category_id:
                    db.add(
                        PoTechnologyMap(
                            po_id=po.id,
                            line_item_id=None,
                            category_id=hit.category_id,
                            confidence=Decimal(str(hit.confidence)),
                            method=hit.method,
                        )
                    )

    _log_stage(
        db,
        document.id,
        "ingest",
        "success",
        raw_output={"po_id": po.id, "validation": validation},
    )

    confidence = float(validation.get("confidence") or 0)
    if confidence < REVIEW_CONFIDENCE_THRESHOLD or validation.get("status") != "success":
        db.add(
            ReviewQueue(
                po_id=po.id,
                reason=", ".join(validation.get("issues") or []) or "low_confidence",
                status="pending",
            )
        )

    db.commit()
    db.refresh(po)

    # Per-PO Excel + refresh combined all-POs Excel (one row per PO)
    try:
        from app.services.excel_per_po import (  # noqa: PLC0415
            generate_and_attach_excel,
            write_combined_excel,
        )

        generate_and_attach_excel(db, po)
        write_combined_excel(db)
        db.refresh(po)
    except Exception:  # noqa: BLE001 — never fail ingest if Excel write fails
        pass

    return po


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except Exception:  # noqa: BLE001
        return None


def _load_state(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"processed_sha256": [], "dead_letter": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def bulk_ingest_folder(
    db: Session,
    folder: Path,
    process_fn,
    *,
    resume: bool = False,
    state_dir: Path | None = None,
) -> dict[str, Any]:
    """Ingest all PDFs in folder; optional resume via state file."""
    folder = folder.resolve()
    state_dir = state_dir or folder
    state_path = state_dir / STATE_FILENAME
    dead_letter_path = state_dir / DEAD_LETTER_FILENAME

    state = _load_state(state_path) if resume else {"processed_sha256": [], "dead_letter": []}
    processed = set(state.get("processed_sha256") or [])

    ingested = 0
    skipped = 0
    failed = 0

    for pdf_path in sorted(folder.glob("*.pdf")):
        sha = sha256_file(pdf_path)
        if sha in processed:
            skipped += 1
            continue
        started = time.perf_counter()
        try:
            extraction = process_fn(pdf_path)
            validation = validate_extraction(extraction)
            category_hits_raw = classify_line_items(extraction.get("line_items") or [], db=db)
            po = save_extraction(
                db,
                extraction,
                file_path=pdf_path,
                validation=validation,
                category_hits=category_hits_raw,
            )
            if po is None:
                skipped += 1
            else:
                ingested += 1
            processed.add(sha)
            duration_ms = int((time.perf_counter() - started) * 1000)
            if po and po.document_id:
                _log_stage(db, po.document_id, "bulk_ingest", "success", duration_ms=duration_ms)
                db.commit()
        except Exception as exc:  # noqa: BLE001
            failed += 1
            entry = {"file": pdf_path.name, "sha256": sha, "error": str(exc)}
            state.setdefault("dead_letter", []).append(entry)
            dead_letter_path.write_text(json.dumps(state["dead_letter"], indent=2), encoding="utf-8")

    state["processed_sha256"] = sorted(processed)
    _save_state(state_path, state)

    return {
        "ingested": ingested,
        "skipped": skipped,
        "failed": failed,
        "dead_letter_path": str(dead_letter_path),
        "state_path": str(state_path),
    }


def process_pdf_to_extraction(pdf_path: Path, llm: OllamaClient | None = None) -> dict[str, Any]:
    """Read PDF (OCR if needed), extract, validate — used by bulk ingest and worker."""
    from app.services.extractor import extract_po_from_pdf  # noqa: PLC0415
    from app.services.ocr import ocr_scanned_pages  # noqa: PLC0415

    pdf = read_pdf(pdf_path)
    if pdf.is_scanned:
        scanned_pages = [p.page_number for p in pdf.pages if p.is_scanned]
        ocr_map = ocr_scanned_pages(pdf_path, scanned_pages)
        pdf = read_pdf(pdf_path, ocr_text_by_page=ocr_map)

    extraction = extract_po_from_pdf(pdf, llm=llm)
    # Always keep full PDF text for chatbot Q&A even if header parse is thin
    if not (extraction.get("source_text") or "").strip():
        extraction["source_text"] = "\n\n".join(
            f"--- Page {p.page_number} ---\n{p.text}" for p in pdf.pages
        )
    # Empty line_items: OCR-assist + text synthesis before enrich
    if not (extraction.get("line_items") or []):
        from app.services.accuracy_boost import ocr_assist_empty_lines  # noqa: PLC0415

        extraction = ocr_assist_empty_lines(pdf, extraction)
    from app.services.extraction_enrich import enrich_extraction  # noqa: PLC0415

    extraction = enrich_extraction(extraction)
    # Local Ollama verify on fresh ingest only (fill nulls, grounded in source_text)
    try:
        from app.services.accuracy_boost import ollama_verify_fill  # noqa: PLC0415

        extraction = ollama_verify_fill(extraction, llm=llm)
    except Exception:  # noqa: BLE001
        pass
    extraction["validation"] = validate_extraction(extraction)
    return extraction


def ingest_single_file(
    db: Session,
    pdf_path: Path,
    llm: OllamaClient | None = None,
    *,
    force_replace: bool = False,
) -> PoMaster | None:
    """Extract one PDF and persist it (worker entrypoint)."""
    llm = llm or OllamaClient()
    extraction = process_pdf_to_extraction(pdf_path, llm=llm)
    validation = extraction.get("validation") or validate_extraction(extraction)
    # Prefer keyword rules; skip LLM classification when Ollama is down
    category_hits = classify_line_items(
        extraction.get("line_items") or [],
        db=db,
        llm=llm,
        use_llm_if_uncertain=llm.is_available(),
    )
    return save_extraction(
        db,
        extraction,
        file_path=pdf_path,
        validation=validation,
        category_hits=category_hits,
        force_replace=force_replace,
    )