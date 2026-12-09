"""Month-name and Ollama-first filter helpers."""

from datetime import date

from app.services.chatbot import (
    _date_filters_from_question,
    _heuristic_filters,
    _merge_filters,
)


def test_june_becomes_date_range() -> None:
    today = date(2026, 11, 26)
    out = _date_filters_from_question("show pos in june", today=today)
    assert out["_month"] == 6
    assert out.get("_year_explicit") is False
    assert out["date_from"].endswith("-06-01")
    assert out["date_to"].endswith("-06-30")


def test_june_with_year() -> None:
    out = _date_filters_from_question("POs for June 2025", today=date(2026, 11, 26))
    assert out["date_from"] == "2025-06-01"
    assert out["date_to"] == "2025-06-30"
    assert out.get("_year_explicit") is True
    assert out.get("_month") == 6


def test_bare_future_month_uses_previous_year() -> None:
    # Soft primary window still prefers previous year when month is ahead of today
    out = _date_filters_from_question("november", today=date(2026, 3, 10))
    assert out["_month"] == 11
    assert out.get("_year_explicit") is False
    assert out["date_from"] == "2025-11-01"
    assert out["date_to"] == "2025-11-30"


def test_may_alone_not_a_month() -> None:
    out = _date_filters_from_question("may I see the list", today=date(2026, 11, 26))
    assert "date_from" not in out


def test_in_may_is_a_month() -> None:
    out = _date_filters_from_question("in may 2024", today=date(2026, 11, 26))
    assert out["date_from"] == "2024-05-01"
    assert out["date_to"] == "2024-05-31"


def test_heuristic_includes_june() -> None:
    filters = _heuristic_filters("list all pos in june")
    assert filters.get("date_from") == "2026-06-01" or filters.get("date_from", "").endswith("-06-01")
    assert filters.get("date_to", "").endswith("-06-30")


def test_merge_prefers_heuristic_dates() -> None:
    merged = _merge_filters(
        {"customer": "Airtel", "date_from": "2020-01-01"},
        {"date_from": "2026-06-01", "date_to": "2026-06-30"},
    )
    assert merged["customer"] == "Airtel"
    assert merged["date_from"] == "2026-06-01"
    assert merged["date_to"] == "2026-06-30"


def test_mach_typo_becomes_march_2026() -> None:
    out = _date_filters_from_question("mach 2026 po list all", today=date(2026, 11, 26))
    assert out.get("_month") == 3
    assert out.get("_year_explicit") is True
    assert out["date_from"] == "2026-03-01"
    assert out["date_to"] == "2026-03-31"


def test_of_may_is_month() -> None:
    out = _date_filters_from_question("list all po's of may", today=date(2026, 11, 26))
    assert out.get("_month") == 5
    assert out.get("_year_explicit") is False
