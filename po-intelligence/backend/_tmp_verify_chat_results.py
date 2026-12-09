"""Verify virt + hardware/implementation chat results against DB."""
from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.core.db import SessionLocal
from app.models.po import PoMaster, PoTechnologyMap
from app.services.chatbot import (
    _filter_rows_by_subject_evidence,
    _heuristic_filters,
    _match_reasons_for_po,
    _ollama_concept_judge,
    _po_satisfies_all_requirements,
)
from app.services.llm_client import OllamaClient
from app.services.search import search_pos
from app.services.topic_vocab import expand_topic_for_and


def main() -> None:
    db = SessionLocal()
    llm = OllamaClient()
    all_pos = db.scalars(
        select(PoMaster).options(
            joinedload(PoMaster.line_items),
            joinedload(PoMaster.technology_maps).joinedload(PoTechnologyMap.category),
        )
    ).unique().all()
    print("TOTAL POs", len(all_pos))

    # ---- 1) Virtualization ----
    q1 = (
        "Find POs related to virtualization, hyperconverged infrastructure "
        "or private cloud."
    )
    f1 = _heuristic_filters(q1)
    print("\n=== VIRT filters ===", {k: f1.get(k) for k in ("technology", "topics_any")})
    rows1, _ = search_pos(db, f1, skip=0, limit=50)
    print("DB search hits", len(rows1))
    for po in rows1:
        cats = [m.category.name for m in (po.technology_maps or []) if m.category]
        print(" -", (po.po_number or "")[:80])
        print("   cats", cats)
        print("   reasons", _match_reasons_for_po(po, f1))
        print(
            "   lines",
            [(li.description or "")[:100] for li in (po.line_items or [])[:5]],
        )

    subj = _filter_rows_by_subject_evidence(list(rows1), dict(f1))
    print("after subject", [(p.po_number or "")[:55] for p in subj])
    judged = _ollama_concept_judge(q1, subj, llm, filters=f1)
    print("after ollama judge", [(p.po_number or "")[:60] for p in judged])
    print(
        "meta subject_dropped",
        f1.get("_subject_evidence_dropped"),
        "judge_dropped",
        f1.get("_concept_judge_dropped"),
    )

    pat = re.compile(
        r"(?i)\b(virtuali[sz]ation|hyper[- ]?converged|\bhci\b|private\s+cloud|"
        r"virtual\s+rack|vmware|vsphere|nutanix)\b"
    )
    virt_cands = []
    for po in all_pos:
        hay = " ".join(
            [
                str(po.po_number or ""),
                " ".join((li.description or "") for li in (po.line_items or [])),
                (po.source_text or "")[:3000],
            ]
        )
        if pat.search(hay):
            virt_cands.append(po)
    print("\nALL POs with virt subject phrases:", len(virt_cands))
    for po in virt_cands:
        print(" *", (po.po_number or "")[:90])

    # ---- 2) Hardware AND implementation ----
    q2 = "Find POs containing both hardware supply and implementation services."
    f2 = _heuristic_filters(q2)
    print("\n=== HW+IMPL filters ===", {k: f2.get(k) for k in ("topics_all", "topics_any")})
    print("expand hardware", expand_topic_for_and("hardware")[:8])
    print("expand implementation", expand_topic_for_and("implementation")[:10])

    rows2, _ = search_pos(db, f2, skip=0, limit=50)
    print("DB AND search hits", len(rows2))
    for po in rows2:
        print(" AND hit", (po.po_number or "")[:70], _match_reasons_for_po(po, f2))

    # Manual scan: who has hardware evidence AND implementation evidence?
    hw_ok = []
    impl_ok = []
    both = []
    for po in all_pos:
        if _po_satisfies_all_requirements(po, ["hardware"]):
            hw_ok.append(po)
        if _po_satisfies_all_requirements(po, ["implementation"]):
            impl_ok.append(po)
        if _po_satisfies_all_requirements(po, ["hardware", "implementation"]):
            both.append(po)
    print("manual hardware-only evidence", len(hw_ok))
    print("manual implementation-only evidence", len(impl_ok))
    print("manual BOTH hardware+implementation", len(both))
    for po in both[:15]:
        reasons = _match_reasons_for_po(
            po, {"topics_all": ["hardware", "implementation"]}
        )
        lines = [(li.description or "")[:110] for li in (po.line_items or [])[:6]]
        print(" BOTH", (po.po_number or "")[:80])
        print("  matched", reasons)
        print("  lines", lines)

    # Show a few implementation-only examples for diagnosis
    print("\nSample implementation evidence POs:")
    for po in impl_ok[:8]:
        print(" -", (po.po_number or "")[:80])
        print(
            "   lines",
            [(li.description or "")[:100] for li in (po.line_items or [])[:4]],
        )

    db.close()


if __name__ == "__main__":
    main()
