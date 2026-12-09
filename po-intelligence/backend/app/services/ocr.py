"""OCR helpers: PaddleOCR primary, Tesseract fallback."""

from __future__ import annotations

from pathlib import Path

from app.core.logging import get_logger

logger = get_logger(__name__)

_paddle_engine = None
_tesseract_available: bool | None = None


def _get_paddle():
    """Lazy-init PaddleOCR; return None if unavailable."""
    global _paddle_engine  # noqa: PLW0603
    if _paddle_engine is False:
        return None
    if _paddle_engine is not None:
        return _paddle_engine
    try:
        from paddleocr import PaddleOCR  # noqa: PLC0415

        _paddle_engine = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
        return _paddle_engine
    except Exception as exc:  # noqa: BLE001
        logger.warning("paddleocr_unavailable", error=str(exc))
        _paddle_engine = False
        return None


def _tesseract_ready() -> bool:
    """Check whether pytesseract can run."""
    global _tesseract_available  # noqa: PLW0603
    if _tesseract_available is not None:
        return _tesseract_available
    try:
        import pytesseract  # noqa: PLC0415

        pytesseract.get_tesseract_version()
        _tesseract_available = True
    except Exception as exc:  # noqa: BLE001
        logger.warning("tesseract_unavailable", error=str(exc))
        _tesseract_available = False
    return _tesseract_available


def ocr_image_bytes(image_bytes: bytes) -> str:
    """OCR a single page image; returns empty string on failure."""
    text = _ocr_with_paddle_bytes(image_bytes)
    if text.strip():
        return text
    return _ocr_with_tesseract_bytes(image_bytes)


def ocr_pdf_page(pdf_path: Path, page_number: int) -> str:
    """Render one PDF page to an image and OCR it."""
    try:
        import fitz  # noqa: PLC0415
        from PIL import Image  # noqa: PLC0415

        with fitz.open(pdf_path) as doc:
            if page_number < 1 or page_number > doc.page_count:
                return ""
            page = doc.load_page(page_number - 1)
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            return ocr_image_pil(image)
    except Exception as exc:  # noqa: BLE001
        logger.warning("ocr_pdf_page_failed", page=page_number, error=str(exc))
        return ""


def ocr_image_pil(image) -> str:
    """OCR a PIL image."""
    engine = _get_paddle()
    if engine is not None:
        try:
            import numpy as np  # noqa: PLC0415

            arr = np.array(image)
            result = engine.ocr(arr, cls=True)
            lines: list[str] = []
            for block in result or []:
                for line in block or []:
                    if line and len(line) > 1 and line[1]:
                        lines.append(str(line[1][0]))
            joined = "\n".join(lines).strip()
            if joined:
                return joined
        except Exception as exc:  # noqa: BLE001
            logger.warning("paddle_ocr_failed", error=str(exc))

    if _tesseract_ready():
        try:
            import pytesseract  # noqa: PLC0415

            return (pytesseract.image_to_string(image) or "").strip()
        except Exception as exc:  # noqa: BLE001
            logger.warning("tesseract_ocr_failed", error=str(exc))
    return ""


def _ocr_with_paddle_bytes(image_bytes: bytes) -> str:
    try:
        from PIL import Image  # noqa: PLC0415
        from io import BytesIO  # noqa: PLC0415

        image = Image.open(BytesIO(image_bytes))
        return ocr_image_pil(image)
    except Exception:  # noqa: BLE001
        return ""


def _ocr_with_tesseract_bytes(image_bytes: bytes) -> str:
    if not _tesseract_ready():
        return ""
    try:
        from PIL import Image  # noqa: PLC0415
        from io import BytesIO  # noqa: PLC0415
        import pytesseract  # noqa: PLC0415

        image = Image.open(BytesIO(image_bytes))
        return (pytesseract.image_to_string(image) or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def ocr_scanned_pages(pdf_path: Path, page_numbers: list[int]) -> dict[int, str]:
    """OCR selected 1-based page numbers."""
    result: dict[int, str] = {}
    for num in page_numbers:
        text = ocr_pdf_page(pdf_path, num)
        if text:
            result[num] = text
    return result