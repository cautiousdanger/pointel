from sqlalchemy import text

from app.core.db import SessionLocal
from app.services import chat_history as history_svc

db = SessionLocal()
print(
    "tables",
    db.execute(
        text("SELECT to_regclass('chat_session'), to_regclass('chat_message')")
    ).fetchone(),
)
session = history_svc.ensure_session_and_append(
    db,
    user_id="stub-user-001",
    session_id=None,
    question="NSE po details",
    answer="## Test answer from DB",
)
print("session", session.id, session.title)
rows = history_svc.list_sessions(db, user_id="stub-user-001")
print("list", rows)
detail = history_svc.session_detail(db, session_id=session.id, user_id="stub-user-001")
print("detail size", detail["size_label"] if detail else None, "msgs", len(detail["messages"]) if detail else 0)
ok = history_svc.delete_session(db, session_id=session.id, user_id="stub-user-001")
print("deleted", ok)
print("after", history_svc.list_sessions(db, user_id="stub-user-001"))
db.close()
