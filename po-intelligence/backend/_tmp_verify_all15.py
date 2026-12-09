"""Run all 15 standard questions through filters + search + judges (fast path).

Uses the same post-filters as chat_query without always waiting on full Ollama answer
generation for every question (still runs concept judge where chat does).
"""
from __future__ import annotations

import traceback
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.db import SessionLocal
from app.models.po import PoMaster, PoTechnologyMap
from app.services.chatbot import (
    _filter_rows_by_subject_evidence,
    _filter_rows_for_service_category_intent,
    _filter_rows_to_topic_or_category_evidence,
    _heuristic_filters,
    _judge_rows_against_requirements,
    _ollama_concept_judge,
    _apply_sort_and_top_n,
    question_to_filters,
)
from app.services.excel_search import search_pos_from_excel
from app.services.llm_client import OllamaClient
from app.services.search import search_pos

QUESTIONS = [
    "Find all POs related to the supply of servers.",
    "Find all POs related to the supply of network switch.",
    "Find all POs related to the supply of Backup.",
    "Find all POs related to the supply of IT Infrastructure.",
    "Find all POs related to the supply of SIEM, SOAR, EDR, XDR, DLP",
    "Identify POs for the supply of storage systems.",
    "Find POs for network infrastructure, including switches, routers and firewalls.",
    "Find POs related to cloud infrastructure and cloud migration services.",
    "Find POs for IT infrastructure managed services.",
    "Identify POs related to IT manpower or infrastructure support services.",
    "Find POs containing both hardware supply and implementation services.",
    "Find POs related to virtualization, hyperconverged infrastructure or private cloud.",
    "Shortlist the top five POs that meet the minimum PO value of ₹50 lakh.",
    "Find POs for IT infrastructure supply with a value greater than ₹1 crore, completed within the last five years.",
    "Shortlist POs that meet the PQ requirement for supply, installation, commissioning and support of IT infrastructure.",
]


def _pipeline(db, llm: OllamaClient, question: str) -> dict[str, Any]:
    filters = question_to_filters(question, llm=llm)
    rx, _ = search_pos_from_excel(db, filters, skip=0, limit=50)
    rp, _ = search_pos(db, filters, skip=0, limit=50)
    by_id: dict[Any, Any] = {}
    for po in list(rx) + list(rp):
        by_id[str(getattr(po, "id", None) or po.po_number)] = po
    rows = list(by_id.values())
    n_search = len(rows)

    # Mirror chat_query post-filters (without embedding pad)
    if rows and (
        filters.get("technology")
        or filters.get("topics_any")
        or filters.get("topics_all")
    ):
        rows = _filter_rows_to_topic_or_category_evidence(rows, filters)

    rows = _filter_rows_for_service_category_intent(rows, filters)

    if filters.get("technology") in {
        "Virtualization / HCI",
        "Servers",
        "Storage",
        "Networking",
        "Backup",
        "Cloud Infrastructure",
    }:
        from app.services.chatbot import _SUBJECT_EVIDENCE_RE

        if filters.get("technology") in _SUBJECT_EVIDENCE_RE:
            rows = _filter_rows_by_subject_evidence(rows, filters)

    if rows and (filters.get("topics_all") or filters.get("_requirements")):
        rows = _judge_rows_against_requirements(rows, filters)

    if (
        rows
        and not filters.get("topics_all")
        and not filters.get("_requirements")
        and (filters.get("technology") or filters.get("topics_any"))
    ):
        rows = _ollama_concept_judge(question, rows, llm, filters=filters)

    rows = _apply_sort_and_top_n(rows, filters)

    return {
        "filters": {
            k: filters.get(k)
            for k in (
                "technology",
                "topics_any",
                "topics_all",
                "min_total",
                "top_n",
                "date_from",
                "date_to",
                "_judge_dropped",
                "_concept_judge_dropped",
                "_service_intent_dropped",
                "_subject_evidence_dropped",
            )
            if filters.get(k) not in (None, "", [])
        },
        "search_n": n_search,
        "final_n": len(rows),
        "po_numbers": [str(p.po_number)[:70] for p in rows[:12]],
        "ok_intent": bool(
            filters.get("technology")
            or filters.get("topics_any")
            or filters.get("topics_all")
            or filters.get("min_total") is not None
            or filters.get("top_n")
            or filters.get("date_from")
        ),
    }


def main() -> None:
    db = SessionLocal()
    llm = OllamaClient()
    print("ollama", llm.is_available(), llm.settings.ollama_base_url)
    total_pos = len(
        db.scalars(
            select(PoMaster).options(
                joinedload(PoMaster.line_items),
                joinedload(PoMaster.technology_maps).joinedload(PoTechnologyMap.category),
            )
        )
        .unique()
        .all()
    )
    print("total_pos", total_pos)
    print("=" * 80)

    results = []
    for i, q in enumerate(QUESTIONS, 1):
        print(f"\nQ{i}. {q}")
        try:
            # Prefer heuristic-only first for intent sanity, then full pipeline
            heur = _heuristic_filters(q)
            print(
                "  heur",
                {
                    k: heur.get(k)
                    for k in (
                        "technology",
                        "topics_any",
                        "topics_all",
                        "min_total",
                        "top_n",
                        "date_from",
                    )
                    if heur.get(k) not in (None, "", [])
                },
            )
            out = _pipeline(db, llm, q)
            print("  search", out["search_n"], "final", out["final_n"])
            print("  filters", out["filters"])
            for p in out["po_numbers"]:
                print("   -", p)
            issues = []
            if not out["ok_intent"]:
                issues.append("NO_INTENT")
            # Soft expectations
            if i in {1, 2, 3, 4, 6, 7, 11, 12, 13, 14} and out["final_n"] == 0:
                issues.append("EMPTY_UNEXPECTED")
            if i == 13 and out["final_n"] > 5:
                issues.append("TOPN_NOT_APPLIED")
            if i == 13 and (out["filters"].get("top_n") != 5 or out["filters"].get("min_total") != 5_000_000):
                issues.append("TOPN_FILTER_BAD")
            if i == 14 and (
                out["filters"].get("min_total") != 10_000_000 or not out["filters"].get("date_from")
            ):
                issues.append("VALUE_DATE_FILTER_BAD")
            if i == 11 and "topics_all" not in out["filters"]:
                issues.append("AND_NOT_SET")
            if i == 15 and "topics_all" not in out["filters"]:
                issues.append("PQ_AND_NOT_SET")
            if i == 5 and not out["filters"].get("topics_any"):
                issues.append("SECURITY_OR_MISSING")
            status = "FAIL" if issues else "OK"
            print("  =>", status, issues or "")
            results.append((i, status, issues, out))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            results.append((i, "ERROR", [str(exc)], {}))
            print("  => ERROR", exc)

    print("\n" + "=" * 80)
    print("SUMMARY")
    fails = [r for r in results if r[1] != "OK"]
    for i, status, issues, _ in results:
        print(f"  Q{i}: {status} {issues or ''}")
    print("failed", len(fails), "/", len(results))
    db.close()


if __name__ == "__main__":
    main()
