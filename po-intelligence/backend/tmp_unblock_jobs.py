"""Fail blocking 'All Po copies' jobs and report remaining queue."""
from datetime import datetime, timezone

from sqlalchemy import text

from app.core.db import SessionLocal

db = SessionLocal()
now = datetime.now(timezone.utc)

# Fail any All Po copies / multi-contract catalog jobs
rows = db.execute(
    text(
        """
        UPDATE job
        SET status = 'failed',
            error = 'Skipped: multi-PO catalog/experience PDF (not a single PO)',
            finished_at = :now
        WHERE status IN ('pending', 'running')
          AND (
            coalesce(payload->>'filename','') ILIKE '%All Po copies%'
            OR coalesce(payload->>'path','') ILIKE '%All Po copies%'
          )
        RETURNING id, status, coalesce(payload->>'filename','') AS filename
        """
    ),
    {"now": now},
).mappings().all()
db.commit()
print("failed_catalog_jobs", len(rows))
for r in rows:
    print(" -", r["id"][:8], r["filename"][:70])

print(
    "job counts:",
    db.execute(text("SELECT status, count(*) FROM job GROUP BY status ORDER BY 1")).fetchall(),
)
pending = db.execute(
    text(
        """
        SELECT status, coalesce(payload->>'filename','') AS filename, id
        FROM job
        WHERE status IN ('pending','running')
        ORDER BY created_at
        """
    )
).mappings().all()
print("still open:")
for r in pending:
    print(r["status"], "|", r["filename"][:70], "|", r["id"])
db.close()
