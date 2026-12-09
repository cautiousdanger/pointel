"""Multi-agent PO PDF extract pool.

5 agents share a PDF queue. Each agent claims up to ``batch_size`` (default 5)
PDFs at a time, fully extracts header + line items (description, codes, qty,
prices, vendor, customer, amounts, terms, source text), stores into Postgres,
then claims the next batch until the queue is empty.

Example for ~26 PDFs: agents 1–5 each take 5, then leftover PDFs are claimed
by whichever agents finish first.
"""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.core.db import SessionLocal
from app.core.logging import get_logger
from app.services.ingestion import ingest_single_file
from app.services.llm_client import OllamaClient, OllamaError

logger = get_logger(__name__)

SUPPORTED_SUFFIXES = {".pdf", ".PDF", ".docx", ".DOCX", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}


class _HeuristicOnlyLlm(OllamaClient):
    """Fast extract path (same as queue worker) — full structured fields via heuristics."""

    def is_available(self) -> bool:
        self._available = False
        return False

    def chat_json(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise OllamaError("heuristic-only agent")

    def chat_text(self, *args: Any, **kwargs: Any) -> str:
        raise OllamaError("heuristic-only agent")

    def embed(self, text: str, *, model: str | None = None) -> list[float]:
        raise OllamaError("heuristic-only agent")


@dataclass
class AgentFileResult:
    agent_id: int
    path: str
    filename: str
    status: str  # succeeded | failed | skipped
    po_id: str | None = None
    po_number: str | None = None
    document_id: str | None = None
    line_item_count: int = 0
    error: str | None = None
    elapsed_sec: float | None = None


@dataclass
class AgentRunSummary:
    agent_count: int
    batch_size: int
    total_files: int
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    elapsed_sec: float = 0.0
    results: list[AgentFileResult] = field(default_factory=list)
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


def list_po_files(root: Path, *, recursive: bool = True) -> list[Path]:
    """Collect supported PO files under a directory (stable sort)."""
    root = Path(root)
    if not root.exists():
        return []
    if root.is_file():
        return [root] if root.suffix.lower() in {s.lower() for s in SUPPORTED_SUFFIXES} else []
    paths: list[Path] = []
    globber = root.rglob if recursive else root.glob
    for p in globber("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() not in {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
            continue
        name = p.name.lower()
        if "all po copies" in name or "all po copy" in name:
            continue
        paths.append(p)
    return sorted(paths, key=lambda x: x.name.lower())


class _PdfQueue:
    """Thread-safe queue: agents claim batches of up to ``batch_size`` paths."""

    def __init__(self, paths: list[Path], batch_size: int = 5) -> None:
        self._lock = threading.Lock()
        self._paths = list(paths)
        self._index = 0
        self.batch_size = max(1, int(batch_size))

    def claim_batch(self) -> list[Path]:
        with self._lock:
            if self._index >= len(self._paths):
                return []
            end = min(self._index + self.batch_size, len(self._paths))
            batch = self._paths[self._index : end]
            self._index = end
            return batch

    @property
    def remaining(self) -> int:
        with self._lock:
            return max(0, len(self._paths) - self._index)


def _store_one_pdf(
    path: Path,
    *,
    agent_id: int,
    force_replace: bool,
) -> AgentFileResult:
    """Extract one PDF and persist header + line items into Postgres."""
    t0 = time.perf_counter()
    fname = path.name
    db = SessionLocal()
    llm = _HeuristicOnlyLlm()
    try:
        from app.services.upload_normalize import normalize_to_pdf  # noqa: PLC0415
        from app.core.config import get_settings  # noqa: PLC0415

        settings = get_settings()
        upload_root = Path(settings.upload_dir)
        work = path
        if path.suffix.lower() != ".pdf":
            work = normalize_to_pdf(path, upload_root / "normalized")

        po = ingest_single_file(db, work, llm=llm, force_replace=force_replace)
        if po is None:
            return AgentFileResult(
                agent_id=agent_id,
                path=str(path),
                filename=fname,
                status="skipped",
                error="duplicate or empty extract",
                elapsed_sec=round(time.perf_counter() - t0, 2),
            )
        line_count = len(list(po.line_items or []))
        return AgentFileResult(
            agent_id=agent_id,
            path=str(path),
            filename=fname,
            status="succeeded",
            po_id=str(po.id),
            po_number=po.po_number,
            document_id=str(po.document_id) if po.document_id else None,
            line_item_count=line_count,
            elapsed_sec=round(time.perf_counter() - t0, 2),
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("agent_extract_failed", agent=agent_id, file=fname, error=str(exc))
        return AgentFileResult(
            agent_id=agent_id,
            path=str(path),
            filename=fname,
            status="failed",
            error=str(exc),
            elapsed_sec=round(time.perf_counter() - t0, 2),
        )
    finally:
        try:
            llm.close()
        except Exception:  # noqa: BLE001
            pass
        db.close()


def _agent_loop(
    agent_id: int,
    queue: _PdfQueue,
    results: list[AgentFileResult],
    results_lock: threading.Lock,
    *,
    force_replace: bool,
    on_progress: Callable[[AgentFileResult], None] | None = None,
) -> None:
    logger.info("po_agent_started", agent_id=agent_id)
    while True:
        batch = queue.claim_batch()
        if not batch:
            break
        logger.info(
            "po_agent_claimed_batch",
            agent_id=agent_id,
            count=len(batch),
            files=[p.name for p in batch],
        )
        for path in batch:
            result = _store_one_pdf(path, agent_id=agent_id, force_replace=force_replace)
            with results_lock:
                results.append(result)
            if on_progress:
                on_progress(result)
            logger.info(
                "po_agent_file_done",
                agent_id=agent_id,
                file=path.name,
                status=result.status,
                po_number=result.po_number,
                lines=result.line_item_count,
            )
    logger.info("po_agent_finished", agent_id=agent_id)


def run_po_extract_agents(
    paths: list[Path],
    *,
    agent_count: int = 5,
    batch_size: int = 5,
    force_replace: bool = True,
    on_progress: Callable[[AgentFileResult], None] | None = None,
) -> AgentRunSummary:
    """Run ``agent_count`` agents over ``paths``; each claims ``batch_size`` PDFs at a time."""
    files = [Path(p) for p in paths if Path(p).exists()]
    agent_count = max(1, min(int(agent_count), 16))
    batch_size = max(1, min(int(batch_size), 20))
    summary = AgentRunSummary(
        agent_count=agent_count,
        batch_size=batch_size,
        total_files=len(files),
    )
    if not files:
        summary.message = "No PO files to process."
        return summary

    queue = _PdfQueue(files, batch_size=batch_size)
    results: list[AgentFileResult] = []
    results_lock = threading.Lock()
    threads: list[threading.Thread] = []
    t0 = time.perf_counter()

    for i in range(1, agent_count + 1):
        th = threading.Thread(
            target=_agent_loop,
            name=f"po-agent-{i}",
            args=(i, queue, results, results_lock),
            kwargs={"force_replace": force_replace, "on_progress": on_progress},
            daemon=True,
        )
        threads.append(th)
        th.start()

    for th in threads:
        th.join()

    summary.elapsed_sec = round(time.perf_counter() - t0, 2)
    summary.results = sorted(results, key=lambda r: (r.agent_id, r.filename.lower()))
    summary.succeeded = sum(1 for r in results if r.status == "succeeded")
    summary.failed = sum(1 for r in results if r.status == "failed")
    summary.skipped = sum(1 for r in results if r.status == "skipped")
    summary.message = (
        f"{agent_count} agents × batches of {batch_size}: "
        f"{summary.succeeded} stored, {summary.failed} failed, {summary.skipped} skipped "
        f"of {summary.total_files} file(s) in {summary.elapsed_sec}s. "
        "Each success writes PO header (number, customer, vendor, dates, amounts, terms) "
        "and separate line items (description, codes in extra_fields, qty, prices) to Postgres."
    )
    return summary


def run_po_extract_agents_on_dir(
    directory: Path | str,
    *,
    agent_count: int = 5,
    batch_size: int = 5,
    force_replace: bool = True,
    recursive: bool = True,
) -> AgentRunSummary:
    """List PDFs under ``directory`` then run the 5-agent extract pool."""
    paths = list_po_files(Path(directory), recursive=recursive)
    return run_po_extract_agents(
        paths,
        agent_count=agent_count,
        batch_size=batch_size,
        force_replace=force_replace,
    )
