"""CLI: run 5 PO extract agents over a directory of PDFs.

Usage:
  python -m app.workers.po_agents --dir /data/uploads/drive --agents 5 --batch 5
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.core.logging import get_logger, setup_logging
from app.services.po_extract_agents import run_po_extract_agents_on_dir

setup_logging()
logger = get_logger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-agent PO PDF extract → Postgres")
    parser.add_argument(
        "--dir",
        required=True,
        help="Directory containing PO PDFs (e.g. /data/uploads/drive/<folder_id>)",
    )
    parser.add_argument("--agents", type=int, default=5, help="Number of parallel agents")
    parser.add_argument(
        "--batch",
        type=int,
        default=5,
        help="PDFs each agent claims before taking the next batch",
    )
    parser.add_argument(
        "--no-replace",
        action="store_true",
        help="Skip files already in DB (default replaces / refreshes)",
    )
    parser.add_argument("--json", action="store_true", help="Print full JSON summary")
    args = parser.parse_args(argv)

    root = Path(args.dir)
    if not root.exists():
        print(f"Directory not found: {root}", file=sys.stderr)
        return 2

    summary = run_po_extract_agents_on_dir(
        root,
        agent_count=args.agents,
        batch_size=args.batch,
        force_replace=not args.no_replace,
        recursive=True,
    )
    if args.json:
        print(json.dumps(summary.to_dict(), indent=2, default=str))
    else:
        print(summary.message)
        for r in summary.results:
            mark = {"succeeded": "OK", "failed": "FAIL", "skipped": "SKIP"}.get(
                r.status, r.status
            )
            print(
                f"  [agent {r.agent_id}] {mark} {r.filename} "
                f"po={r.po_number or '-'} lines={r.line_item_count}"
                + (f" err={r.error}" if r.error else "")
            )
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
