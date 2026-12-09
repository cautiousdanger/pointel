"""Tests for name normalization and duplicate helpers (pure logic)."""

from app.services.deduplicator import normalize_name


def test_normalize_name_lower_strips_and_collapses() -> None:
    assert normalize_name("  Acme   Industries Pvt. Ltd. ") == normalize_name(
        "acme industries pvt. ltd."
    )


def test_normalize_name_none() -> None:
    assert normalize_name(None) == ""
    assert normalize_name("   ") == ""
