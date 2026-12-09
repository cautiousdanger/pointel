"""Unit tests for multi-agent PDF claim batches (no DB)."""

from __future__ import annotations

from pathlib import Path

from app.services.po_extract_agents import _PdfQueue, list_po_files


def test_queue_batches_of_five() -> None:
    paths = [Path(f"po_{i:02d}.pdf") for i in range(26)]
    q = _PdfQueue(paths, batch_size=5)
    batches = []
    while True:
        b = q.claim_batch()
        if not b:
            break
        batches.append(b)
    assert len(batches) == 6  # 5+5+5+5+5+1
    assert [len(b) for b in batches] == [5, 5, 5, 5, 5, 1]
    assert sum(len(b) for b in batches) == 26


def test_list_skips_catalog_pdf(tmp_path: Path) -> None:
    (tmp_path / "real.pdf").write_bytes(b"%PDF")
    (tmp_path / "All PO copies experience.pdf").write_bytes(b"%PDF")
    found = list_po_files(tmp_path, recursive=False)
    assert len(found) == 1
    assert found[0].name == "real.pdf"
