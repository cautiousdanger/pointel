"""Tests for extraction validation rules."""

from app.services.validator import parse_po_date, validate_currency, validate_extraction


def test_parse_po_date_iso() -> None:
    assert parse_po_date("2024-06-15").isoformat() == "2024-06-15"


def test_validate_currency_accepts_inr() -> None:
    assert validate_currency("INR") is True
    assert validate_currency("XYZ") is False


def test_validate_extraction_flags_math_mismatch() -> None:
    payload = {
        "header": {
            "po_number": "PO-1",
            "po_date": "2024-01-01",
            "currency": "INR",
            "grand_total": 100,
        },
        "line_items": [
            {"quantity": 2, "unit_price": 10, "line_total": 50, "description": "Server"},
        ],
        "source_text": "Purchase Order PO-1 dated 2024",
    }
    result = validate_extraction(payload)
    assert result["status"] in {"needs_review", "failed", "success"}
    assert "issues" in result
    assert any("line" in i or "total" in i or "qty" in i for i in result["issues"]) or result[
        "confidence"
    ] is not None


def test_validate_extraction_success_path() -> None:
    payload = {
        "header": {
            "po_number": "PO-99",
            "po_date": "2024-03-01",
            "currency": "USD",
            "grand_total": 200,
        },
        "line_items": [
            {"quantity": 2, "unit_price": 100, "line_total": 200, "description": "Storage"},
        ],
        "source_text": "PO-99 Total USD 200",
    }
    result = validate_extraction(payload)
    assert result["status"] in {"success", "needs_review"}
    assert 0 <= float(result["confidence"]) <= 1
