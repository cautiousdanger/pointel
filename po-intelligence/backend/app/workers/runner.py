"""Postgres-backed job worker (swap for Celery later without changing payloads)."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.logging import bind_correlation_id, clear_correlation_id, get_logger, setup_logging
from app.models.job import Job
from app.services.ingestion import ingest_single_file
from app.services.llm_client import OllamaClient, OllamaError

setup_logging()
logger = get_logger(__name__)
POLL_SECONDS = 3


class _HeuristicOnlyLlm(OllamaClient):
    """Drive/upload ingest stays fast and reliable without waiting on Ollama."""

    def is_available(self) -> bool:
        self._available = False
        return False

    def chat_json(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise OllamaError("heuristic-only worker")

    def chat_text(self, *args: Any, **kwargs: Any) -> str:
        raise OllamaError("heuristic-only worker")

    def embed(self, text: str, *, model: str | None = None) -> list[float]:
        raise OllamaError("heuristic-only worker")


def _process_pending_once() -> bool:
    """Claim and process one pending job. Returns True if work was done."""
    db = SessionLocal()
    try:
        # SKIP LOCKED so 5 parallel workers never claim the same job.
        job = db.scalars(
            select(Job)
            .where(Job.status == "pending")
            .order_by(Job.created_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()
        if not job:
            return False

        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.attempts = (job.attempts or 0) + 1
        db.commit()

        bind_correlation_id(job.id)
        payload = job.payload or {}
        path = Path(str(payload.get("path") or ""))

        try:
            if job.job_type != "ingest_document":
                raise ValueError(f"Unknown job_type: {job.job_type}")
            if not path.exists():
                raise FileNotFoundError(f"Missing file: {path}")
            fname = str(payload.get("filename") or path.name).lower()
            if "all po copies" in fname or "all po copy" in fname:
                raise ValueError(
                    "Skipped multi-PO catalog/experience PDF (not a single PO)"
                )
            force_replace = bool(payload.get("force_replace"))
            # Prefer heuristic extract for queue jobs — avoids Ollama timeouts
            # that left Drive sync stuck on pending for long periods.
            llm = _HeuristicOnlyLlm()
            try:
                po = ingest_single_file(
                    db, path, llm=llm, force_replace=force_replace
                )
            finally:
                llm.close()
            job.result = {
                "po_id": po.id if po else None,
                "document_id": po.document_id if po else None,
                "skipped_duplicate": po is None and not force_replace,
                "updated": bool(force_replace and po is not None),
            }
            job.status = "succeeded"
            job.error = None
            job.finished_at = datetime.now(timezone.utc)
            db.commit()
            logger.info("job_succeeded", job_id=job.id, job_type=job.job_type)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            job = db.get(Job, job.id)
            if job:
                job.error = str(exc)
                max_attempts = job.max_attempts or 3
                if (job.attempts or 0) >= max_attempts:
                    job.status = "failed"
                    job.finished_at = datetime.now(timezone.utc)
                else:
                    job.status = "pending"
                db.commit()
            logger.error("job_failed", job_id=getattr(job, "id", None), error=str(exc))
        finally:
            clear_correlation_id()
        return True
    finally:
        db.close()


def _reclaim_stuck_running_jobs() -> int:
    """After restart, mark abandoned 'running' jobs as pending again."""
    db = SessionLocal()
    try:
        stuck = db.scalars(select(Job).where(Job.status == "running")).all()
        for job in stuck:
            job.status = "pending"
            job.started_at = None
            job.error = "reclaimed after worker restart"
        if stuck:
            db.commit()
            logger.warning("reclaimed_stuck_jobs", count=len(stuck))
        return len(stuck)
    finally:
        db.close()


def run_forever() -> None:
    """Poll the job table indefinitely."""
    logger.info("worker_started")
    _reclaim_stuck_running_jobs()
    while True:
        worked = _process_pending_once()
        if not worked:
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    run_forever()
