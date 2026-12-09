"""Cheap page classifier to skip terms-and-conditions pages."""

from __future__ import annotations

import re

from app.services.constants import TC_PAGE_HINTS
from app.services.pdf_reader import PageInfo


def is_terms_page(page: PageInfo) -> bool:
    """Return True when page text looks like T&C / legal boilerplate."""
    text = (page.text or "").lower()
    if len(text.strip()) < 80:
        return False
    hits = sum(1 for hint in TC_PAGE_HINTS if hint in text)
    if hits >= 2:
        return True
    # Multiple numbered clauses often indicate legal sections.
    numbered_clauses = len(re.findall(r"\b\d+(\.\d+)+\b", text))
    if hits >= 1 and numbered_clauses >= 8:
        return True
    if "terms and conditions" in text or "terms & conditions" in text:
        return True
    return False


def filter_extraction_pages(pages: list[PageInfo]) -> list[PageInfo]:
    """Drop pages classified as terms-only."""
    return [p for p in pages if not is_terms_page(p)]