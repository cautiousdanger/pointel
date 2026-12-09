"""One-shot OCR warmup: download PaddleOCR models and verify Tesseract."""

from __future__ import annotations

import sys


def main() -> int:
    import pytesseract

    print("tesseract", pytesseract.get_tesseract_version())

    from paddleocr import PaddleOCR

    print("init_start")
    ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    print("paddle_engine ready", type(ocr).__name__)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print("warmup_failed", exc, file=sys.stderr)
        raise SystemExit(1)
