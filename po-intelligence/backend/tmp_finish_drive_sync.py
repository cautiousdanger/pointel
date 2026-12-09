"""Cancel stuck queue jobs, then heuristic re-ingest real Drive POs."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.core.db import SessionLocal
from app.services.ingestion import ingest_single_file
from app.services.llm_client import OllamaClient, OllamaError


class HeuristicOnlyLlm(OllamaClient):
    def is_available(self) -> bool:
        self._available = False
        return False

    def chat_json(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise OllamaError("heuristic-only")

    def chat_text(self, *args: Any, **kwargs: Any) -> str:
        raise OllamaError("heuristic-only")

    def embed(self, text: str, *, model: str | None = None) -> list[float]:
        raise OllamaError("heuristic-only")


db = SessionLocal()
now = datetime.now(timezone.utc)
cancelled = db.execute(
    text(
        """
        UPDATE job
        SET status = 'failed',
            error = 'Cancelled: unblocked queue; re-ingested with heuristic extractor',
            finished_at = :now
        WHERE status IN ('pending', 'running')
        RETURNING id
        """
    ),
    {"now": now},
).fetchall()
db.commit()
print("cancelled_open_jobs", len(cancelled))

drive = Path("/data/uploads/drive/1ZUBfzDn9tqKSffpzDudqyjp4rcSihHgA")
files = sorted(
    p
    for p in drive.glob("*.pdf")
    if "all po copies" not in p.name.lower()
)
print(f"reingesting {len(files)} files")
llm = HeuristicOnlyLlm()
try:
    for p in files:
        print(f"\n=== {p.name[:80]} ===")
        try:
            po = ingest_single_file(db, p, llm=llm, force_replace=True)
            if po is None:
                print("SKIP")
            else:
                print(
                    "OK",
                    po.po_number,
                    "lines=",
                    len(po.line_items or []),
                    "total=",
                    po.grand_total,
                )
        except Exception as e:
            print("FAIL", type(e).__name__, e)
            db.rollback()
finally:
    llm.close()
    db.close()
print("\nDONE")
