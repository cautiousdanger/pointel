"""Inspect Product Details text for GEMC-511687788439189."""
import re
from pathlib import Path

from app.services.pdf_reader import read_pdf

TARGET = "GEMC-511687788439189"
SRC = Path("/data/uploads/62747a70c31d4127a115fe87b3246723_All Po copies 8003641.pdf")
pdf = read_pdf(SRC)
full = "\n".join(f"--- Page {pg.page_number} ---\n{pg.text or ''}" for pg in pdf.pages)
parts = re.split(r"(?i)(?=Contract\s*No\s*:\s*GEMC-)", full)
for part in parts:
    m = re.search(r"(?i)Contract\s*No\s*:\s*(GEMC-\d+)", part)
    if not (m and m.group(1).upper() == TARGET):
        continue
    print("chunk chars", len(part))
    print("has Product Name:", "Product Name" in part)
    idx = part.lower().find("product details")
    print("product details idx", idx)
    if idx >= 0:
        print(repr(part[idx : idx + 2500]))
    # also show any Product Name hits
    for pm in re.finditer(r"(?i)Product\s*Name\s*:?[^\n]{0,80}", part):
        print("PN:", pm.group(0))
    break
