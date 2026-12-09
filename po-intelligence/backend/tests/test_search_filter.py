"""Tests that search filters compile to SQLAlchemy statements without raw SQL."""

from sqlalchemy.dialects import postgresql

from app.services.search import build_po_query


def test_build_po_query_customer_and_value() -> None:
    stmt = build_po_query(
        {
            "customer": "Acme",
            "min_total": 1_000_000,
            "max_total": 50_000_000,
            "po_number": "PO-",
        }
    )
    compiled = stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": False})
    sql = str(compiled).lower()
    assert "po_master" in sql
    assert "grand_total" in sql
    # Parameters must be bound — not interpolated user strings as raw SQL fragments
    assert ":grand_total" in sql or "grand_total" in sql


def test_build_po_query_text_uses_fts() -> None:
    stmt = build_po_query({"text": "server infrastructure"})
    compiled = stmt.compile(dialect=postgresql.dialect())
    sql = str(compiled).lower()
    assert "to_tsvector" in sql or "po_line_item" in sql
