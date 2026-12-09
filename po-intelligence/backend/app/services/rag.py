"""RAG helpers for PO chat: embed question → rank/retrieve PO evidence → grounded answer."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.logging import get_logger
from app.models.po import PoLineItem, PoMaster, PoTechnologyMap
from app.services.llm_client import OllamaClient, OllamaError

logger = get_logger(__name__)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na == 0 or nb == 0:
        return 0.0
    return float(dot / (na * nb))


def _po_load_options():
    return (
        joinedload(PoMaster.customer),
        joinedload(PoMaster.vendor),
        joinedload(PoMaster.line_items),
        joinedload(PoMaster.technology_maps).joinedload(PoTechnologyMap.category),
    )


def rank_rows_by_question_embedding(
    rows: list[Any],
    question: str,
    llm: OllamaClient,
    *,
    top_k: int | None = None,
) -> list[Any]:
    """Re-rank already-retrieved POs by embedding similarity to the question."""
    if not rows or not (question or "").strip():
        return rows
    try:
        if not llm.is_available():
            return rows
        q_vec = llm.embed(question.strip()[:2000])
    except (OllamaError, Exception) as exc:  # noqa: BLE001
        logger.warning("rag_embed_question_failed", error=str(exc))
        return rows

    scored: list[tuple[float, Any]] = []
    for po in rows:
        best = 0.0
        for li in list(po.line_items or [])[:40]:
            vec = getattr(li, "embedding", None)
            if vec is None:
                continue
            try:
                score = _cosine_similarity(q_vec, list(vec))
            except Exception:  # noqa: BLE001
                continue
            if score > best:
                best = score
        # Light text fallback when no line embeddings
        if best <= 0.0:
            blob = " ".join(
                [
                    str(po.po_number or ""),
                    str(getattr(po.customer, "name", "") or ""),
                    str(getattr(po.vendor, "name", "") or ""),
                    " ".join((li.description or "") for li in (po.line_items or [])[:10]),
                ]
            ).lower()
            q_tokens = [t for t in question.lower().split() if len(t) > 3][:12]
            if q_tokens:
                hits = sum(1 for t in q_tokens if t in blob)
                best = hits / max(len(q_tokens), 1) * 0.35
        scored.append((best, po))

    scored.sort(key=lambda x: x[0], reverse=True)
    ordered = [po for _, po in scored]
    if top_k and top_k > 0:
        return ordered[:top_k]
    return ordered


def retrieve_pos_by_embedding(
    db: Session,
    question: str,
    llm: OllamaClient,
    *,
    limit: int = 25,
    min_score: float = 0.35,
) -> list[PoMaster]:
    """Pure embedding retrieve over line-item vectors (fallback / broaden RAG)."""
    if not (question or "").strip():
        return []
    try:
        if not llm.is_available():
            return []
        q_vec = llm.embed(question.strip()[:2000])
    except (OllamaError, Exception) as exc:  # noqa: BLE001
        logger.warning("rag_retrieve_embed_failed", error=str(exc))
        return []

    lines = list(
        db.scalars(
            select(PoLineItem)
            .where(PoLineItem.embedding.isnot(None))
            .limit(800)
        ).all()
    )
    if not lines:
        return []

    best_by_po: dict[str, float] = {}
    for li in lines:
        vec = li.embedding
        if vec is None:
            continue
        try:
            score = _cosine_similarity(q_vec, list(vec))
        except Exception:  # noqa: BLE001
            continue
        if score < min_score:
            continue
        prev = best_by_po.get(li.po_id, 0.0)
        if score > prev:
            best_by_po[li.po_id] = score

    if not best_by_po:
        return []

    ranked_ids = sorted(best_by_po.keys(), key=lambda i: best_by_po[i], reverse=True)[
        :limit
    ]
    rows = list(
        db.scalars(
            select(PoMaster)
            .where(PoMaster.id.in_(ranked_ids))
            .options(*_po_load_options())
        )
        .unique()
        .all()
    )
    # Preserve embedding rank order
    by_id = {str(po.id): po for po in rows}
    return [by_id[i] for i in ranked_ids if i in by_id]


def merge_rag_rows(
    primary: list[Any],
    secondary: list[Any],
    *,
    limit: int = 50,
) -> list[Any]:
    """Union rows preserving primary order, then secondary."""
    out: list[Any] = []
    seen: set[str] = set()
    for po in list(primary) + list(secondary):
        pid = str(getattr(po, "id", "") or "")
        if not pid or pid in seen:
            continue
        seen.add(pid)
        out.append(po)
        if len(out) >= limit:
            break
    return out
