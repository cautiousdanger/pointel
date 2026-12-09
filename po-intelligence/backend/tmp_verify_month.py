from app.core.db import SessionLocal
from app.services.chatbot import _heuristic_filters
from app.services.excel_search import search_pos_from_excel
from app.services.search import search_pos
from app.services.validator import parse_po_date

print("parse", parse_po_date("26 March, 2024"), parse_po_date("29.08.2025"))
db = SessionLocal()
for q in [
    "mach 2026 po list all",
    "march 2026 po list all",
    "march po list all",
    "list all po's of may",
    "list all pos of june",
]:
    f = _heuristic_filters(q)
    ex, et = search_pos_from_excel(db, f, limit=50)
    pg, pt = search_pos(db, f, limit=50)
    print(
        "Q",
        repr(q),
        "month",
        f.get("_month"),
        "year_ex",
        f.get("_year_explicit"),
        "excel",
        et,
        [getattr(p, "po_date", None) for p in ex][:5],
        "pg",
        pt,
    )
db.close()
