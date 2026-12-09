from app.core.db import SessionLocal
from app.services.chatbot import _heuristic_filters, format_answer_from_rows
from app.services.excel_per_po import regenerate_all_excels
from app.services.excel_search import search_pos_from_excel
from app.services.search import search_pos

q = "tell me po's price which is greater than 30 lakh."
db = SessionLocal()
print(regenerate_all_excels(db))
f = _heuristic_filters(q)
ex, _ = search_pos_from_excel(db, f, limit=200)
pg, _ = search_pos(db, f, limit=200)
by = {}
for p in list(ex) + list(pg):
    by[str(p.id)] = p
rows = list(by.values())
print("union", len(rows))
for p in sorted(rows, key=lambda x: float(x.grand_total or 0), reverse=True):
    print(f"  {float(p.grand_total or 0):,.2f}  {(p.po_number or '')[:55]}")
ans = format_answer_from_rows(rows, question=q, use_llm=False, filters=f)
print(ans.splitlines()[0])
print("has_redhat", "Red Hat" in ans)
print("has_hp", "HP Media" in ans)
print("match_count_in_note", "14 match" in ans or f"{len(rows)} match" in ans)
db.close()
