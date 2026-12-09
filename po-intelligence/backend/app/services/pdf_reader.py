"""PDF text and table extraction with per-page scan detection."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import fitz
import pdfplumber

from app.core.hashing import sha256_file

MIN_TEXT_CHARS_PER_PAGE = 40

__all__ = ["PageInfo", "PdfDocument", "sha256_file", "read_pdf"]


@dataclass(slots=True)
class PageInfo:
    """Per-page PDF metadata and extracted text."""

    page_number: int
    is_scanned: bool
    text: str
    tables: list[list[list[str | None]]] = field(default_factory=list)


@dataclass(slots=True)
class PdfDocument:
    """Parsed PDF with content hash and page-level details."""

    file_path: Path
    sha256: str
    page_count: int
    is_scanned: bool
    pages: list[PageInfo]


def _page_is_scanned(text: str) -> bool:
    cleaned = (text or "").strip()
    return len(cleaned) < MIN_TEXT_CHARS_PER_PAGE


def read_pdf(path: Path, ocr_text_by_page: dict[int, str] | None = None) -> PdfDocument:
    """Load a PDF: detect scanned pages, extract text (PyMuPDF) and tables (pdfplumber)."""
    path = path.resolve()
    file_hash = sha256_file(path)
    ocr_text_by_page = ocr_text_by_page or {}

    pages: list[PageInfo] = []
    with fitz.open(path) as doc:
        page_count = doc.page_count
        for index in range(page_count):
            page_number = index + 1
            page = doc.load_page(index)
            text = page.get_text("text") or ""
            if _page_is_scanned(text) and page_number in ocr_text_by_page:
                text = ocr_text_by_page[page_number]
            pages.append(
                PageInfo(
                    page_number=page_number,
                    is_scanned=_page_is_scanned(text),
                    text=text,
                )
            )

    with pdfplumber.open(path) as plumber_doc:
        for index, plumber_page in enumerate(plumber_doc.pages):
            if index >= len(pages):
                break
            try:
                raw_tables = plumber_page.extract_tables() or []
            except Exception:  # noqa: BLE001
                raw_tables = []
            normalized: list[list[list[str | None]]] = []
            for table in raw_tables:
                rows: list[list[str | None]] = []
                for row in table or []:
                    rows.append([cell.strip() if isinstance(cell, str) and cell else None for cell in row])
                normalized.append(rows)
            pages[index].tables = normalized

    any_scanned = any(p.is_scanned for p in pages)
    return PdfDocument(
        file_path=path,
        sha256=file_hash,
        page_count=page_count,
        is_scanned=any_scanned,
        pages=pages,
    )