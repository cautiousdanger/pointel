"""One-off: verify NSE totals + PO number on stored GPU PO text."""
from __future__ import annotations

import subprocess

from app.services.field_harvest import harvest_fields
from app.services.heuristic_extract import _nse_totals_from_text, _resolve_po_number

raw = subprocess.check_output(
    [
        "docker",
        "compose",
        "exec",
        "-T",
        "postgres",
        "psql",
        "-U",
        "po_user",
        "-d",
        "po_intelligence",
        "-t",
        "-A",
        "-c",
        "SELECT source_text FROM po_master WHERE po_number ILIKE '%NSCCLIT270%'",
    ],
    cwd=r"c:\Users\Akshay\OneDrive - CACHE DIGITECH\D\po\po-intelligence",
    encoding="utf-8",
    errors="replace",
)
print("po_number", _resolve_po_number(raw))
print("nse", _nse_totals_from_text(raw))
print("harvest", harvest_fields(raw)["header_hints"])
assert _resolve_po_number(raw) == "2526NSCCLIT270"
assert abs(_nse_totals_from_text(raw)["grand_total"] - 56050000) < 1
assert abs(_nse_totals_from_text(raw)["subtotal"] - 47500000) < 1
assert abs(_nse_totals_from_text(raw)["tax_total"] - 8550000) < 1
print("OK")
