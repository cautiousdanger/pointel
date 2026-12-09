"""Normalize uploaded files into a PDF path the extraction pipeline can read."""

from __future__ import annotations

from pathlib import Path

import fitz

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}


def allowed_upload(filename: str) -> bool:
    """Return True if the filename extension is supported."""
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


def normalize_to_pdf(source: Path, dest_dir: Path) -> Path:
    """Convert Word/image uploads to PDF; pass PDFs through unchanged.

    Returns the path of a PDF ready for ingest.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = source.suffix.lower()
    if suffix == ".pdf":
        return source

    out = dest_dir / f"{source.stem}.pdf"
    if suffix == ".docx":
        return _docx_to_pdf(source, out)
    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}:
        return _image_to_pdf(source, out)
    raise ValueError(f"Unsupported file type: {suffix}")


def _docx_to_pdf(source: Path, out: Path) -> Path:
    from docx import Document as WordDocument  # noqa: PLC0415

    document = WordDocument(str(source))
    paragraphs = [p.text.strip() for p in document.paragraphs if p.text and p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
            if cells:
                paragraphs.append(" | ".join(cells))
    text = "\n".join(paragraphs) or "(empty Word document)"

    pdf = fitz.open()
    page = pdf.new_page()
    # Simple text dump — enough for LLM extraction of fields present in the doc
    rect = fitz.Rect(40, 40, page.rect.width - 40, page.rect.height - 40)
    page.insert_textbox(rect, text, fontsize=10, fontname="helv")
    pdf.save(out)
    pdf.close()
    return out


def _image_to_pdf(source: Path, out: Path) -> Path:
    pdf = fitz.open()
    img = fitz.open(source)
    pdfdoc = fitz.open("pdf", img.convert_to_pdf())
    pdf.insert_pdf(pdfdoc)
    pdf.save(out)
    pdf.close()
    img.close()
    pdfdoc.close()
    return out
