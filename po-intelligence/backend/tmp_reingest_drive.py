"""Force re-ingest all Drive PDFs using heuristic extraction (skip slow Ollama)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.db import SessionLocal
from app.services.ingestion import ingest_single_file
from app.services.llm_client import OllamaClient, OllamaError


class HeuristicOnlyLlm(OllamaClient):
    def is_available(self) -> bool:
        self._available = False
        return False

    def chat_json(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise OllamaError("heuristic-only reingest")

    def chat_text(self, *args: Any, **kwargs: Any) -> str:
        raise OllamaError("heuristic-only reingest")

    def embed(self, text: str, *, model: str | None = None) -> list[float]:
        raise OllamaError("heuristic-only reingest")


drive = Path("/data/uploads/drive/1ZUBfzDn9tqKSffpzDudqyjp4rcSihHgA")
files = sorted(drive.glob("*.pdf"))
print(f"Re-ingesting {len(files)} Drive PDFs...")
db = SessionLocal()
llm = HeuristicOnlyLlm()
try:
    for p in files:
        print(f"\n=== {p.name[:90]} ===")
        try:
            result = ingest_single_file(db, p, llm=llm, force_replace=True)
            if result is None:
                print("SKIP/None")
                continue
            lines = list(result.line_items or [])
            print(
                "OK",
                result.po_number,
                "customer=",
                result.customer.name if result.customer else None,
                "total=",
                result.grand_total,
                "lines=",
                len(lines),
            )
            for li in lines[:5]:
                print(
                    " -",
                    li.serial_no,
                    (li.description or "")[:80],
                    "qty=",
                    li.quantity,
                    "tot=",
                    li.line_total,
                )
        except Exception as e:
            print("FAIL", type(e).__name__, e)
            db.rollback()
finally:
    llm.close()
    db.close()
print("\nDONE")
