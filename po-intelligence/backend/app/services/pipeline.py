"""End-to-end local extraction pipeline for CLI and jobs."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from app.services.classifier import classify_line_items
from app.services.excel_export import export_extractions_to_excel
from app.services.extractor import extract_po_from_pdf
from app.services.ingestion import process_pdf_to_extraction
from app.services.llm_client import OllamaClient
from app.services.ocr import ocr_scanned_pages
from app.services.pdf_reader import read_pdf
from app.services.validator import validate_extraction


def extract_single_pdf(
    pdf_path: Path,
    *,
    llm: OllamaClient | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Full extract + classify + validate for one PDF."""
    llm = llm or OllamaClient()
    started = time.perf_counter()

    pdf = read_pdf(pdf_path)
    if pdf.is_scanned:
        ocr_map = ocr_scanned_pages(pdf_path, [p.page_number for p in pdf.pages if p.is_scanned])
        pdf = read_pdf(pdf_path, ocr_text_by_page=ocr_map)

    extraction = extract_po_from_pdf(pdf, llm=llm, model=model)
    validation = validate_extraction(extraction)
    extraction["validation"] = validation

    cat_hits = classify_line_items(extraction.get("line_items") or [], db=None, llm=llm)
    extraction["categories_by_line"] = {
        idx: [{"name": h.name, "confidence": h.confidence, "method": h.method} for h in hits]
        for idx, hits in cat_hits.items()
    }
    extraction["duration_ms"] = int((time.perf_counter() - started) * 1000)
    return extraction


def run_extract_folder(
    input_dir: Path,
    output_dir: Path,
    *,
    model: str | None = None,
) -> dict[str, Any]:
    """Process all PDFs; write per-file JSON and combined Excel."""
    input_dir = input_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    llm = OllamaClient()
    records: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []

    for pdf_path in sorted(input_dir.glob("*.pdf")):
        try:
            record = extract_single_pdf(pdf_path, llm=llm, model=model)
            records.append(record)
            out_json = output_dir / f"{pdf_path.stem}.json"
            out_json.write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            failures.append({"file": pdf_path.name, "error": str(exc)})

    excel_path = output_dir / "extractions.xlsx"
    if records:
        export_extractions_to_excel(records, excel_path)

    return {
        "processed": len(records),
        "failed": len(failures),
        "failures": failures,
        "excel": str(excel_path) if records else None,
        "output_dir": str(output_dir),
    }


def compare_models_on_folder(
    input_dir: Path,
    truth_path: Path,
    output_dir: Path,
    models: list[str],
) -> dict[str, Any]:
    """Benchmark multiple Ollama models against ground-truth JSON."""
    output_dir.mkdir(parents=True, exist_ok=True)
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    llm = OllamaClient()

    report: dict[str, Any] = {"models": {}, "truth_file": str(truth_path)}
    pdfs = sorted(input_dir.glob("*.pdf"))

    for model in models:
        model_stats = {
            "field_hits": 0,
            "field_total": 0,
            "time_ms_total": 0,
            "pages_total": 0,
            "failures": [],
        }
        for pdf_path in pdfs:
            key = pdf_path.stem
            expected = truth.get(key) or truth.get(pdf_path.name)
            if not expected:
                continue
            try:
                started = time.perf_counter()
                record = extract_single_pdf(pdf_path, llm=llm, model=model)
                elapsed = int((time.perf_counter() - started) * 1000)
                model_stats["time_ms_total"] += elapsed
                model_stats["pages_total"] += int(record.get("page_count") or 0)
                _score_fields(expected.get("header") or {}, record.get("header") or {}, model_stats)
            except Exception as exc:  # noqa: BLE001
                model_stats["failures"].append({"file": pdf_path.name, "error": str(exc)})

        if model_stats["field_total"]:
            model_stats["field_accuracy"] = round(
                model_stats["field_hits"] / model_stats["field_total"], 4
            )
        else:
            model_stats["field_accuracy"] = None
        if model_stats["pages_total"]:
            model_stats["ms_per_page"] = round(
                model_stats["time_ms_total"] / model_stats["pages_total"], 2
            )
        else:
            model_stats["ms_per_page"] = None
        report["models"][model] = model_stats

    out = output_dir / "model_comparison.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    report["report_path"] = str(out)
    return report


def _score_fields(expected: dict[str, Any], actual: dict[str, Any], stats: dict[str, Any]) -> None:
    for key, exp_val in expected.items():
        stats["field_total"] += 1
        act_val = actual.get(key)
        if exp_val is None and act_val is None:
            stats["field_hits"] += 1
        elif exp_val is not None and act_val is not None and str(exp_val).strip() == str(act_val).strip():
            stats["field_hits"] += 1


def ingest_folder_cli(folder: Path, *, resume: bool) -> dict[str, Any]:
    """CLI wrapper around bulk_ingest_folder."""
    from app.core.db import SessionLocal  # noqa: PLC0415
    from app.services.ingestion import bulk_ingest_folder  # noqa: PLC0415

    llm = OllamaClient()
    with SessionLocal() as db:
        return bulk_ingest_folder(
            db,
            folder,
            lambda path: process_pdf_to_extraction(path, llm=llm),
            resume=resume,
        )