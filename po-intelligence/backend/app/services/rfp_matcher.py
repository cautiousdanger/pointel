"""Match RFP requirements against historical PO line items."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.models.po import PoLineItem, PoMaster
from app.services.constants import (
    RFP_DISCLAIMER,
    RFP_SIMILARITY_EXACT,
    RFP_SIMILARITY_PARTIAL,
    RFP_SIMILARITY_RELATED,
)
from app.services.llm_client import OllamaClient

RequirementTier = Literal["Exact", "Partial", "Related"]

REQUIREMENTS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "requirements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "text": {"type": "string"},
                    "category": {"type": ["string", "null"]},
                },
                "required": ["id", "text"],
            },
        }
    },
    "required": ["requirements"],
}


@dataclass(frozen=True, slots=True)
class RequirementMatch:
    """One requirement matched to a PO line."""

    requirement_id: str
    requirement_text: str
    tier: RequirementTier
    similarity: float
    po_id: str
    po_number: str | None
    line_description: str | None
    customer_name: str | None
    currency: str | None
    line_total: float | None


def extract_requirements(rfp_text: str, llm: OllamaClient | None = None) -> list[dict[str, Any]]:
    """Parse RFP body into requirement objects via structured LLM output."""
    llm = llm or OllamaClient()
    data = llm.chat_json(
        [
            {
                "role": "system",
                "content": "Extract explicit requirements from the RFP text. Do not invent requirements.",
            },
            {"role": "user", "content": rfp_text[:24000]},
        ],
        REQUIREMENTS_SCHEMA,
    )
    return list(data.get("requirements") or [])


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _tier(similarity: float) -> RequirementTier | None:
    if similarity >= RFP_SIMILARITY_EXACT:
        return "Exact"
    if similarity >= RFP_SIMILARITY_PARTIAL:
        return "Partial"
    if similarity >= RFP_SIMILARITY_RELATED:
        return "Related"
    return None


def match_requirements(
    db: Session,
    requirements: list[dict[str, Any]],
    llm: OllamaClient | None = None,
    *,
    max_lines: int = 500,
) -> list[RequirementMatch]:
    """Compare each requirement to PO line embeddings/text similarity."""
    llm = llm or OllamaClient()
    lines = db.scalars(select(PoLineItem).limit(max_lines)).all()
    po_cache: dict[str, PoMaster] = {}

    req_vectors: dict[str, list[float]] = {}
    for req in requirements:
        rid = str(req.get("id") or "")
        text = str(req.get("text") or "").strip()
        if not rid or not text:
            continue
        req_vectors[rid] = llm.embed(text)

    matches: list[RequirementMatch] = []
    for req in requirements:
        rid = str(req.get("id") or "")
        text = str(req.get("text") or "").strip()
        if not rid or not text or rid not in req_vectors:
            continue
        req_vec = req_vectors[rid]
        best: RequirementMatch | None = None
        best_score = 0.0

        for line in lines:
            line_vec = line.embedding
            if line_vec is not None:
                score = _cosine_similarity(req_vec, list(line_vec))
            else:
                line_emb = llm.embed(line.description or "")
                score = _cosine_similarity(req_vec, line_emb)
            tier = _tier(score)
            if tier is None or score <= best_score:
                continue
            po = po_cache.get(line.po_id)
            if po is None:
                po = db.scalars(
                    select(PoMaster)
                    .where(PoMaster.id == line.po_id)
                    .options(joinedload(PoMaster.customer))
                ).first()
                if po:
                    po_cache[line.po_id] = po
            best_score = score
            best = RequirementMatch(
                requirement_id=rid,
                requirement_text=text,
                tier=tier,
                similarity=round(score, 4),
                po_id=line.po_id,
                po_number=po.po_number if po else None,
                line_description=line.description,
                customer_name=po.customer.name if po and po.customer else None,
                currency=po.currency if po else None,
                line_total=float(line.line_total) if line.line_total is not None else None,
            )
        if best:
            matches.append(best)
    return matches


def match_rfp_text(db: Session, rfp_text: str, llm: OllamaClient | None = None) -> dict[str, Any]:
    """End-to-end RFP match with disclaimer and currency note."""
    settings = get_settings()
    requirements = extract_requirements(rfp_text, llm=llm)
    matches = match_requirements(db, requirements, llm=llm)
    return {
        "requirements": requirements,
        "matches": [m.__dict__ for m in matches],
        "disclaimer": RFP_DISCLAIMER,
        "currency_note": settings.currency_conversion_note,
    }