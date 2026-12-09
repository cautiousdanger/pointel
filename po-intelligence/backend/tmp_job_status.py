from sqlalchemy import text

from app.core.db import SessionLocal

db = SessionLocal()
print("job counts:", db.execute(text("SELECT status, count(*) FROM job GROUP BY status ORDER BY 1")).fetchall())
rows = db.execute(
    text(
        """
        SELECT status,
               coalesce(payload->>'filename','') AS filename,
               left(coalesce(error,''), 120) AS err
        FROM job
        WHERE status IN ('pending', 'running')
        ORDER BY created_at
        """
    )
).mappings().all()
print("open jobs:", len(rows))
for r in rows:
    print(r["status"], "|", (r["filename"] or "")[:70], "|", r["err"] or "")
print("po_count", db.execute(text("SELECT count(*) FROM po_master")).scalar())
db.close()
